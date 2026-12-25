from __future__ import annotations

import os
import sys
from typing import Any

import pytest

from core.paths import REPO


@pytest.fixture
def dc(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> Any:
    before = dict(os.environ)
    monkeypatch.syspath_prepend(str(REPO / "eval"))
    import desk_common

    # Importing it points the stores at a folder of its own; the other tests must not see that.
    os.environ.clear()
    os.environ.update(before)
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    yield desk_common
    sys.modules.pop("desk_common", None)


def events(node: str, *, corrected: bool = False) -> list[dict[str, Any]]:
    said = "Your proposal failed these checks. Look again" if corrected else "The case"
    proposal = {"action": "close_no_action", "claims": [], "dropped_claims": []}
    began = {"type": "node_started", "node": node}
    ask = {"type": "step_started", "kind": "llm", "input": {"new_messages": [{"role": "user", "content": said}]}}
    done = {"type": "node_finished", "node": node, "is_error": False, "output": {"proposal": proposal, "problems": []}}
    return [began, ask, done, {"type": "final_answer", "run_id": "run-1"}]


def test_an_answer_counts_whichever_step_gave_it(dc: Any) -> None:
    """The Fabric agent decides in a step called "solo". Its right answers were once all scored as no answer."""
    case = next(c for c in dc.CASES if c["actions"] == ["close_no_action"])
    for node in ("reviewer", "solo"):
        row = dc.score(case, events(node), 1.0)
        assert (row["action"], row["action_correct"], row["first_look_passed"]) == ("close_no_action", True, True), node
    corrected = dc.score(case, events("solo", corrected=True), 1.0)
    assert corrected["looks"] == 2 and not corrected["first_look_passed"]


def test_a_variant_without_triage_is_left_out_of_the_triage_rate(dc: Any) -> None:
    case = next(c for c in dc.CASES if c["actions"] == ["close_no_action"])
    row = dc.score(case, events("solo"), 1.0)
    assert row["triage_correct"] is None
    assert dc.summarize([row])["triage_correct"] == {"passed": 0, "total": 0, "rate": None}
