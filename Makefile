# FieldOps Copilot. NVIDIA_API_KEY comes from your shell (~/.zshrc); it is never written to a file.
SHELL := /bin/zsh
UV ?= uv
BACKEND := backend
PY := $(BACKEND)/.venv/bin/python

.PHONY: setup spike test lint fmt hooks data index eval-retrieval tools-server api events live reset-cmms

setup:            ## install pinned backend deps into backend/.venv
	cd $(BACKEND) && $(UV) sync --python 3.12 --frozen

spike: setup      ## Phase 0: Fabric + Deep Agents + Nemotron + one MCP tool + Relay
	cd $(BACKEND) && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python spike/hello_agent.py

test: setup
	cd $(BACKEND) && .venv/bin/pytest -q

lint:
	cd $(BACKEND) && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy app agent tools spike demo.py

fmt:
	cd $(BACKEND) && .venv/bin/ruff check --fix . && .venv/bin/ruff format .

hooks:
	$(BACKEND)/.venv/bin/pre-commit install

data:  ## Regenerate seeded synthetic data and the golden set
	cd backend && .venv/bin/python ../data/generate.py && .venv/bin/python ../data/gen_golden.py

index:  ## Embed and index the manuals (needs NVIDIA_API_KEY; embeddings are cached in data/cache)
	cd backend && .venv/bin/python -m tools.index

eval-retrieval:  ## Precision@4 with and without rerank -> eval/results/precision_at_4.json
	cd backend && .venv/bin/python ../eval/precision_at_4.py

# Spans also go to the local collector (make traces-up). Set OTEL_EXPORTER_OTLP_ENDPOINT= to keep them in-process.
OTEL_ENV = OTEL_EXPORTER_OTLP_ENDPOINT=$${OTEL_EXPORTER_OTLP_ENDPOINT-http://localhost:14318}

tools-server:  ## Run the five-tool MCP server on 127.0.0.1:8765
	cd backend && $(OTEL_ENV) .venv/bin/python -m tools.server

api:  ## Run the API on 127.0.0.1:8077 (FIELDOPS_API_PORT) (start tools-server first)
	cd backend && $(OTEL_ENV) VIRTUAL_ENV=$$PWD/.venv .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port $${FIELDOPS_API_PORT:-8077}

traces-up:  ## Start the local OTel collector and Jaeger (UI on http://localhost:16686)
	docker compose up -d

traces-stop:  ## Stop the local trace stack
	docker compose stop

events:  ## Regenerate docs/EVENTS.md and frontend/src/types/events.ts from backend/app/events.py
	backend/.venv/bin/python scripts/gen_events.py

live:  ## Live tests (NVIDIA_API_KEY and a running tools-server)
	cd backend && VIRTUAL_ENV=$$PWD/.venv .venv/bin/pytest -q -m live

reset-cmms:  ## Discard drafts and approvals: the working CMMS is recopied from the seed on next use
	rm -f artifacts/cmms.sqlite
