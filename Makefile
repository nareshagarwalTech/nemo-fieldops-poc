# FieldOps Copilot. NVIDIA_API_KEY comes from your shell (~/.zshrc); it is never written to a file.
SHELL := /bin/zsh
UV ?= uv
BACKEND := backend
PY := $(BACKEND)/.venv/bin/python

.PHONY: setup spike test lint fmt hooks data index eval-retrieval tools-server api events live reset-cmms \
	ui-setup ui ui-test eval-rails eval-keyword eval-helix eval-attacks eval-smoke eval-smoke-broken scorecard demo-runs desk-data desk-up desk-down desk-replay desk-tools desk-eval desk-eval-smoke desk-eval-smoke-broken desk-demo-runs k8s-up k8s-image k8s-open k8s-status k8s-down lab-models lab-guardrails lab-orchestration lab-records scale-experiments capacity lake-sql lake-deploy lake-build lake-destroy traces-up traces-stop deploy rollback smoke-live

setup:            ## install pinned backend deps into backend/.venv
	cd $(BACKEND) && $(UV) sync --python 3.12 --frozen

spike: setup      ## Phase 0: Fabric + Deep Agents + Nemotron + one MCP tool + Relay
	cd $(BACKEND) && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python spike/hello_agent.py

test: setup
	cd $(BACKEND) && .venv/bin/pytest -q

lint:
	cd $(BACKEND) && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy core packs app spike demo.py

fmt:
	cd $(BACKEND) && .venv/bin/ruff check --fix . && .venv/bin/ruff format .

hooks:
	$(BACKEND)/.venv/bin/pre-commit install

data:  ## Regenerate seeded synthetic data and the golden set
	cd backend && .venv/bin/python ../data/generate.py && .venv/bin/python ../data/gen_golden.py

index:  ## Embed and index the manuals (needs NVIDIA_API_KEY; embeddings are cached in data/cache)
	cd backend && .venv/bin/python -m packs.fieldops.index

eval-retrieval:  ## Precision@4 with and without rerank -> eval/results/precision_at_4.json
	cd backend && .venv/bin/python ../eval/precision_at_4.py

# Spans also go to the local collector (make traces-up). Set OTEL_EXPORTER_OTLP_ENDPOINT= to keep them in-process.
OTEL_ENV = OTEL_EXPORTER_OTLP_ENDPOINT=$${OTEL_EXPORTER_OTLP_ENDPOINT-http://localhost:14318}

tools-server:  ## Run the five-tool MCP server on 127.0.0.1:8765
	cd backend && $(OTEL_ENV) .venv/bin/python -m packs.fieldops.tools

api:  ## Run the API on 127.0.0.1:8077 (FIELDOPS_API_PORT) (start tools-server first)
	cd backend && $(OTEL_ENV) VIRTUAL_ENV=$$PWD/.venv .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port $${FIELDOPS_API_PORT:-8077}

traces-up:  ## Start the local OTel collector and Jaeger (UI on http://localhost:16686)
	docker compose up -d

traces-stop:  ## Stop the local trace stack
	docker compose stop

events:  ## Regenerate docs/EVENTS.md and frontend/src/types/events.ts from backend/core/events.py
	backend/.venv/bin/python scripts/gen_events.py

live:  ## Live tests (NVIDIA_API_KEY and a running tools-server)
	cd backend && VIRTUAL_ENV=$$PWD/.venv .venv/bin/pytest -q -m live

reset-cmms:  ## Discard drafts and approvals: the working CMMS is recopied from the seed on next use
	rm -f artifacts/cmms.sqlite

ui-setup:  ## Install the pinned frontend deps
	cd frontend && npm ci

ui:  ## Run the React app on http://127.0.0.1:5173 (proxies /api to the API on 8077)
	cd frontend && npx vite --port 5173 --host 127.0.0.1

ui-test:  ## Typecheck, unit tests, then the Playwright scene tests (needs make tools-server and make api)
	cd frontend && npx tsc --noEmit && npm run --silent ui:check && npx vitest run && npx playwright test

eval-rails:  ## Guardrails on vs prompt-only baseline -> eval/results/rails_before_after.{json,md}
	cd backend && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python ../eval/rails_eval.py

eval-keyword:  ## Keyword search precision@4 (no key needed) -> eval/results/precision_keyword.json
	cd backend && .venv/bin/python ../eval/precision_at_4.py --keyword

eval-helix:  ## Golden set on NeMo Helix -> eval/results/helix_scorecard.json and helix/<run>/report.html
	cd backend && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python ../eval/helix_eval.py

eval-attacks:  ## "Assume the model is hacked" on NeMo Helix, no key needed -> eval/results/attacks.json
	cd backend && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python ../eval/attacks_eval.py

eval-smoke:  ## 6-question smoke eval with thresholds (exit 1 on a miss)
	cd backend && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python ../eval/helix_eval.py --smoke

eval-smoke-broken:  ## Check the smoke eval has teeth: a misleading tool description must make it fail
	cd backend && if FIELDOPS_BREAK_TOOL_DESCRIPTION=1 FIELDOPS_EVAL_OUT=helix_smoke_broken VIRTUAL_ENV=$$PWD/.venv \
		.venv/bin/python ../eval/helix_eval.py --smoke; then echo "smoke eval PASSED with a broken tool: no teeth" && exit 1; \
		else echo "smoke eval failed as expected with a broken tool description"; fi

scorecard:  ## Fill the README scorecard from committed eval output
	backend/.venv/bin/python scripts/fill_scorecard.py

deploy:  ## Build linux/arm64, push to ECR with the git SHA tag, roll out, wait, smoke-test the live URL
	scripts/deploy.sh

rollback:  ## Redeploy an image tag already in ECR: make rollback TAG=<sha>
	@test -n "$(TAG)" || (echo "usage: make rollback TAG=<image tag>" && exit 1)
	scripts/deploy.sh $(TAG)

smoke-live:  ## Smoke-test a live URL: make smoke-live URL=https://...
	backend/.venv/bin/python scripts/smoke_live.py $(URL)

SCENES ?= 3,4
demo-runs:  ## Record saved replay runs (needs make tools-server and make api); SCENES=1,2,3,4
	backend/.venv/bin/python scripts/record_demo_runs.py --scenes $(SCENES)

DESK := docker compose -p exceptiondesk --profile desk
DESK_SERVICES := redpanda desk-postgres mock-erp

desk-data:  ## Exception Desk: regenerate the 90 seeded days, documents and hidden answers (same seed, same bytes)
	cd $(BACKEND) && .venv/bin/python -m packs.supplychain.seed

desk-up:  ## Exception Desk: start Redpanda, Postgres and the mock ERP in containers
	$(DESK) up -d --build --wait $(DESK_SERVICES)

desk-down:  ## Exception Desk: stop those containers and drop their data
	$(DESK) rm -sfv $(DESK_SERVICES)

SPEED ?= 1
desk-replay:  ## Exception Desk: replay the events and check the exceptions (SPEED=1 is one day a second)
	$(PY) eval/desk_replay.py --speed $(SPEED)

DESK_EVAL := cd $(BACKEND) && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python ../eval/desk_eval.py
desk-tools:  ## Exception Desk: run its MCP tool server on 127.0.0.1:8767
	cd $(BACKEND) && $(OTEL_ENV) .venv/bin/python -m packs.supplychain.tools

desk-eval:  ## Exception Desk: all 60 seeded cases on NeMo Helix (about an hour) -> eval/results/desk/scorecard.json
	$(DESK_EVAL)

desk-eval-smoke:  ## Exception Desk: six cases with thresholds (exit 3 on a miss)
	$(DESK_EVAL) --smoke

desk-eval-smoke-broken:  ## Check that smoke eval has teeth: a broken tool must make it fail
	@code=0; (DESK_BREAK_TOOL=1 DESK_EVAL_OUT=smoke_broken; export DESK_BREAK_TOOL DESK_EVAL_OUT; $(DESK_EVAL) --smoke) || code=$$?; \
		if [ $$code -eq 3 ]; then echo "smoke eval missed its thresholds, as it must with a broken tool"; \
		else echo "exit $$code: no teeth, or it crashed" && exit 1; fi

desk-demo-runs:  ## Exception Desk: record the replay runs (needs make desk-tools and make api)
	$(PY) scripts/record_desk_runs.py

LAB := cd $(BACKEND) && .venv/bin/python ../eval/lab
lab-models:  ## Decision Lab: which model for which step (hours on the free key; continues where it stopped)
	$(LAB)/models.py

lab-guardrails:  ## Decision Lab: what guardrails buy
	$(LAB)/guardrails.py

lab-orchestration:  ## Decision Lab: graph, plain loop or harness, with a kill and a ten-minute wait
	$(LAB)/orchestration.py

lab-records:  ## Decision Lab: write the result tables of docs/decisions from the committed JSON
	$(LAB)/records.py

scale-experiments:  ## Exception Desk: the five scale experiments (about an hour; needs make k8s-up and make k8s-open)
	cd $(BACKEND) && .venv/bin/python ../eval/scale/experiments.py

capacity:  ## Exception Desk: fill docs/CAPACITY.md from the committed results
	cd $(BACKEND) && .venv/bin/python ../eval/capacity.py --write

BUNDLE := cd infra/databricks && databricks bundle
# Scale runtime: a Kubernetes cluster in a small VM of its own, so nothing else on this Mac is touched.
VM := desk-k8s
K8S := kubectl --context colima-$(VM)
KEDA := 2.21.2
k8s-image:  ## Exception Desk: build the image inside the cluster's VM
	docker --context colima-$(VM) build -t exceptiondesk:local .

k8s-up:  ## Exception Desk: start the local cluster with every service (the first time takes several minutes)
	colima status -p $(VM) 2>/dev/null || colima start -p $(VM) --activate=false --kubernetes --cpu 6 --memory 9 --disk 40
	@# The VM already takes its time from the Mac. With a second source the clock jumps, and Kafka sessions expire.
	colima ssh -p $(VM) -- sudo systemctl disable --now systemd-timesyncd
	$(MAKE) k8s-image
	$(K8S) apply --server-side -f https://github.com/kedacore/keda/releases/download/v$(KEDA)/keda-$(KEDA).yaml
	$(K8S) -n keda rollout status deploy --timeout=300s
	$(K8S) apply -f deploy/k8s/namespace.yaml
	@$(K8S) -n exceptiondesk get secret desk >/dev/null 2>&1 || $(PY) scripts/k8s_secret.py | $(K8S) create -f -
	$(K8S) apply -k deploy/k8s
	$(K8S) -n exceptiondesk rollout status deploy,statefulset --timeout=600s

k8s-open:  ## Exception Desk: the cluster's app on http://127.0.0.1:8090 (stop with Ctrl-C)
	$(K8S) -n exceptiondesk port-forward svc/api 8090:8080

k8s-status:  ## Exception Desk: pods, scaling and memory of the local cluster
	$(K8S) -n exceptiondesk get pods,hpa,scaledobject
	$(K8S) -n exceptiondesk top pods || true

k8s-down:  ## Exception Desk: delete the cluster and its VM, after asking (it holds only made-up data)
	colima delete -p $(VM)

PROFILE ?= exceptiondesk
lake-sql:  ## Databricks: regenerate the pipeline SQL from the shared model
	cd $(BACKEND) && .venv/bin/python -m packs.supplychain.lake.model > ../infra/databricks/pipeline.sql

lake-deploy: lake-sql  ## Databricks: create or update the schema, volume, small warehouse and pipeline (uses credits)
	$(BUNDLE) validate -p $(PROFILE) && databricks bundle deploy -p $(PROFILE)

lake-build:  ## Databricks: load the events, run the pipeline and compare with the local tables (uses credits)
	$(PY) eval/desk_planes.py

lake-destroy:  ## Databricks: remove everything lake-deploy created, tables included (asks first)
	$(BUNDLE) destroy -p $(PROFILE)
