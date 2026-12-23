# The mock ERP of Exception Desk: one small service with its own database. Build from the repository root.
FROM python:3.12-slim
RUN pip install --no-cache-dir fastapi==0.168.3 uvicorn==0.58.0 pydantic==2.14.4 confluent-kafka==2.16.2 \
    opentelemetry-api==1.45.3 opentelemetry-sdk==1.45.3 opentelemetry-exporter-otlp-proto-http==1.45.3 \
    prometheus-client==0.27.0
WORKDIR /srv
COPY backend/core/__init__.py backend/core/bus.py backend/core/tracing.py backend/core/metrics.py \
    backend/core/pack.py backend/core/paths.py core/
COPY backend/packs/__init__.py packs/
COPY backend/packs/supplychain/__init__.py backend/packs/supplychain/events.py backend/packs/supplychain/erp.py packs/supplychain/
RUN useradd --system erp && mkdir /data && chown erp /data
USER erp
ENV DESK_ERP_DB=/data/erp.sqlite
CMD ["uvicorn", "--factory", "packs.supplychain.erp:from_env", "--host", "0.0.0.0", "--port", "8790"]
