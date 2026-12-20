# FieldOps Copilot. NVIDIA_API_KEY comes from your shell (~/.zshrc); it is never written to a file.
SHELL := /bin/zsh
UV ?= uv
BACKEND := backend
PY := $(BACKEND)/.venv/bin/python

.PHONY: setup spike test lint fmt hooks

setup:            ## install pinned backend deps into backend/.venv
	cd $(BACKEND) && $(UV) sync --python 3.12 --frozen

spike: setup      ## Phase 0: Fabric + Deep Agents + Nemotron + one MCP tool + Relay
	cd $(BACKEND) && VIRTUAL_ENV=$$PWD/.venv .venv/bin/python spike/hello_agent.py

test: setup
	cd $(BACKEND) && .venv/bin/pytest -q

lint:
	cd $(BACKEND) && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy app agent tools spike

fmt:
	cd $(BACKEND) && .venv/bin/ruff check --fix . && .venv/bin/ruff format .

hooks:
	$(BACKEND)/.venv/bin/pre-commit install
