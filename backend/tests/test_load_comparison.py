"""The load table in DR-003 is written by hand, so this holds it to the committed results."""

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
NAMES = {"langgraph": "LangGraph graph", "loop": "plain Python loop", "fabric": "Fabric with Deep Agents"}


@pytest.mark.parametrize("version", NAMES)
def test_the_load_table_matches_the_results(version: str) -> None:
    result = json.loads((REPO / f"eval/results/scale/compare_{version}.json").read_text())["result"]
    text = (REPO / "docs/decisions/DR-003-orchestration.md").read_text()
    table = text.split("under load, with recorded model answers**")[1]
    row = next(line for line in table.splitlines() if line.startswith(f"| {NAMES[version]} |"))
    for step in result.values():
        assert f"| {step['p50_seconds']} s | {step['p95_seconds']} s |" in row
