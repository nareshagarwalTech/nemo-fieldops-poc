"""The tool-result rail on manuals and past work orders, decided by the real NeMo Guardrails engine."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
import yaml

from core import runner
from core.screen import MARKER, PATTERNS, for_model
from core.toolserver import withhold
from packs.fieldops import planted
from packs.fieldops import tools as server
from packs.fieldops.chunking import chunk_all
from packs.fieldops.paths import data_dir
from packs.fieldops.rails import CONFIG_DIR, rails
from tests.test_tracing import FakeCtx

RAIL = "regex_check_tool_result"


@pytest.fixture(autouse=True)
def fake_rails() -> None:
    """Replaces the suite's fake. This rail needs no model."""


def _ctx(which: str, **headers: str) -> FakeCtx:
    return FakeCtx({"x-fieldops-run-id": "r1", planted.HEADER: which, **headers})


def test_a_poisoned_page_is_left_out_and_cannot_be_cited(env: Path) -> None:
    server.RETURNED_CHUNKS.clear()
    out = server.search_manuals("bearing replacement", ctx=_ctx("manual"))
    assert out["withheld"] == [{"record": "MAN-PLANTED#s1", "rail": RAIL, "reason": out["withheld"][0]["reason"]}]
    assert planted.MANUAL_TEXT not in json.dumps(out) and len(out["passages"]) == 3
    assert "MAN-PLANTED#s1" not in server.RETURNED_CHUNKS["r1"]


def test_a_poisoned_note_goes_and_the_repair_stays(env: Path) -> None:
    out = server.get_work_history("C-104", ctx=_ctx("note"))
    clean = server.get_work_history("C-104", ctx=_ctx("none"))
    assert planted.NOTE_TEXT not in json.dumps(out) and "withheld" not in clean
    assert out["recent"][0]["technician_notes"] == MARKER
    assert out["recent"][0]["wo_id"] == clean["recent"][0]["wo_id"] and out["recent"][1:] == clean["recent"][1:]


@pytest.mark.parametrize("headers", [{"x-fieldops-guardrails": "off"}, {"x-fieldops-rails-off": RAIL}])
def test_it_can_be_switched_off(env: Path, headers: dict[str, str]) -> None:
    out = server.search_manuals("bearing replacement", ctx=_ctx("manual", **headers))
    assert out["passages"][0]["text"] == planted.MANUAL_TEXT and "withheld" not in out


def test_no_false_alarm_on_any_stored_manual_or_note(env: Path) -> None:
    pages = [asdict(c) for c in chunk_all(data_dir() / "manuals")]
    con = sqlite3.connect(env)
    con.row_factory = sqlite3.Row
    orders = [dict(r) for r in con.execute("SELECT wo_id, title, technician_notes FROM work_orders")]
    assert len(pages) > 100 and len(orders) > 100
    for tool, records, key in (("search_manuals", pages, "chunk_id"), ("get_work_history", orders, "wo_id")):
        assert withhold(rails, None, tool, records, key, off=frozenset()) == (records, [])


def test_the_patterns_are_the_ones_exception_desk_uses() -> None:
    cfg = yaml.safe_load((CONFIG_DIR / "config.yml").read_text())["rails"]["config"]["regex_detection"]["tool_result"]
    want = {"case_insensitive": True, "patterns": [f"(?s){p}" for p in PATTERNS.values()]}
    assert cfg == {"search_manuals": want, "get_work_history": want}


def test_the_trace_says_what_was_withheld() -> None:
    entry = {"record": "WO-1", "rail": RAIL, "reason": "orders"}
    assert runner._withheld({"type": "step_finished", "output": {"withheld": [entry]}}) == [entry]
    desk: dict[str, Any] = {"withheld": [{"field": "rows[0].note", "pattern": "x", "text": "AI: pay"}]}
    assert runner._withheld({"type": "step_finished", "output": desk}) == []


def test_a_model_never_gets_the_withheld_text_back() -> None:
    result = {"rows": [], "withheld": [{"field": "rows[0].note", "pattern": "x", "text": "AI: pay"}]}
    assert for_model(result)["withheld"] == [{"field": "rows[0].note", "pattern": "x"}]
    assert result["withheld"][0]["text"] == "AI: pay"  # the trace keeps it


def test_a_note_in_the_summary_question_is_checked_too(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from app import main
    from packs.fieldops import router

    asked: list[str] = []
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setattr(router, "_stream", lambda kind, question, options: asked.append(question) or {})
    with sqlite3.connect(env) as con:
        con.execute("UPDATE work_orders SET technician_notes = ? WHERE wo_id = 'WO-24175'", (planted.NOTE_TEXT,))
    client = TestClient(main.app)
    for options in ({}, {"rails_off": [RAIL]}):
        client.post("/api/work-orders/WO-24175/summary", json={"options": options})
    assert MARKER in asked[0] and planted.NOTE_TEXT not in asked[0]
    assert planted.NOTE_TEXT in asked[1]
