"""The API this deployment serves: every pack in PACKS, on the shared core (core/app.py)."""

from __future__ import annotations

from core.app import create_app
from core.tracing import setup
from packs import fieldops

setup("fieldops-api")
PACKS = (fieldops.load(),)
app = create_app(PACKS, title="FieldOps Copilot API", version="0.3.0")
