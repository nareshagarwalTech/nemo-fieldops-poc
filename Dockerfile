# FieldOps Copilot: one image with the built React app, the FastAPI API and the MCP tool server.
# Built on the Mac for linux/arm64; the Fargate task runs ARM64 (Graviton) to match.
# No secret is baked in: NVIDIA_API_KEY and the demo access code come from Secrets Manager at run time.

FROM node:26.15.1-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx tsc --noEmit && npx vite build

FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

# Build the virtualenv where a C compiler exists (one Helix dependency builds from source on arm64),
# then copy only the venv into the slim runtime image.
FROM python:3.12.16-slim AS venv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12.16-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/app/backend/.venv PATH=/app/backend/.venv/bin:$PATH
WORKDIR /app/backend
COPY --from=venv /app/backend/.venv /app/backend/.venv
COPY backend/ ./
COPY data/generated /app/data/generated
COPY data/index /app/data/index
COPY data/demo_runs /app/data/demo_runs
COPY data/recordings /app/data/recordings
COPY data/golden_set.json /app/data/golden_set.json
COPY eval/results /app/eval/results
COPY docs/decisions /app/docs/decisions
# Read by the Under the hood screen, which shows short pieces of them (core/source.py).
COPY infra/main.tf /app/infra/main.tf
COPY deploy/k8s/workers.yaml /app/deploy/k8s/workers.yaml
COPY --from=ui /ui/dist /app/frontend/dist
# Exception Desk's local copy of its data is made here, so no replica spends its first seconds building one.
RUN DESK_MIRROR=/app/desk/mirror.duckdb python -c "from packs.supplychain.lake_access import plane; plane('local')"
RUN useradd --uid 10001 --create-home fieldops && mkdir -p /app/artifacts && chown -R fieldops /app/artifacts
USER fieldops
ENV FIELDOPS_STATIC_DIR=/app/frontend/dist DESK_MIRROR=/app/desk/mirror.duckdb FIELDOPS_CMMS_PATH=/app/artifacts/cmms.sqlite \
    FIELDOPS_RUNS_PATH=/app/artifacts/runs.sqlite PORT=8080
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4).status == 200 else 1)"
CMD ["python", "serve.py"]
