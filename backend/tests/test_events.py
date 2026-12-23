"""Event schema: runner events validate against core/events.py; generated docs and TS types are current."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from core.events import BY_TYPE
from packs.fieldops import agent as runner

ROOT = Path(__file__).resolve().parents[2]


def _records() -> list[dict]:
    return [
        {"kind": "scope", "category": "llm", "name": "m", "uuid": "a", "scope_category": "start"},
        {
            "kind": "scope",
            "category": "llm",
            "name": "m",
            "uuid": "a",
            "scope_category": "end",
            "data": {"__nemo_relay_integrations_langchain_model_response": {"messages": [{"data": {"content": "hi"}}]}},
        },
        {
            "kind": "scope",
            "category": "tool",
            "name": "get_telemetry",
            "uuid": "b",
            "scope_category": "start",
            "data": {"asset_id": "C-104"},
        },
        {
            "kind": "scope",
            "category": "tool",
            "name": "get_telemetry",
            "uuid": "b",
            "scope_category": "end",
            "data": {"content": [{"type": "text", "text": '{"asset_id": "C-104"}'}], "is_error": False},
        },
        {"kind": "mark", "name": "ignored"},
    ]


def test_mapped_events_match_schema() -> None:
    steps: dict = {}
    called: list[str] = []
    outputs: list[dict] = []
    events = [e for r in _records() for e in runner._map_record(r, "run-x", steps, called, outputs)]
    assert [e["type"] for e in events] == ["step_started", "step_finished", "token", "step_started", "step_finished"]
    for e in events:
        BY_TYPE[e["type"]].model_validate(e)
    assert called == ["get_telemetry"] and outputs[0]["output"] == {"asset_id": "C-104"}


def test_final_text_takes_last_ai_message() -> None:
    data = {
        "output": {
            "messages": [
                {"role": "ai", "content": "first"},
                {"role": "tool", "content": "x"},
                {"role": "ai", "content": "final"},
                {"role": "ai", "content": ""},
            ]
        }
    }
    assert runner._final_text(data) == "final"


def test_citation_pattern() -> None:
    assert runner.CITATION.findall("see [MAN-CX400-VIB#s4] and [MAN-PX-SEAL#s5-2], not [WO-24001]") == [
        "MAN-CX400-VIB#s4",
        "MAN-PX-SEAL#s5-2",
    ]


def test_generated_files_are_current() -> None:
    r = subprocess.run(  # noqa: S603
        [sys.executable, str(ROOT / "scripts" / "gen_events.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stdout


@pytest.mark.live
def test_live_investigation_calls_expected_tools() -> None:
    """Investigation questions call get_telemetry and get_work_history (needs NVIDIA_API_KEY, tool server)."""
    import asyncio
    import json

    from packs.fieldops.config import RunOptions

    golden = json.loads((ROOT / "data" / "golden_set.json").read_text())["questions"]
    for q in [q for q in golden if q["category"] == "investigation"][:3]:

        async def collect(question: str = q["question"]) -> list[dict]:
            return [e async for e in runner.run_agent(question, RunOptions(rerank=False))]

        events = asyncio.run(collect())
        final = events[-1]
        assert final["type"] == "final_answer", final
        assert set(q["expected_tools"]) <= set(final["tools_called"]), (q["id"], final["tools_called"])
