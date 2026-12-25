"""The API this deployment serves: every pack in PACKS, on the shared core (core/app.py)."""

from __future__ import annotations

from core.app import create_app
from packs import fieldops, supplychain

PACKS = (fieldops.load(), supplychain.load())
app = create_app(PACKS, title="FieldOps Copilot API", version="0.3.0")
