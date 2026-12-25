"""The reviewer's code checks: they accept all sixty right answers and refuse plausible wrong ones."""

from __future__ import annotations

from datetime import datetime
from functools import partial
from typing import Any

import pytest

from packs.supplychain import checks
from packs.supplychain.detector import Detector
from tests.desk import Desk
from tests.test_desk_lake import solve


@pytest.fixture(autouse=True)
def _data(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXCEPTIONDESK_DATA_DIR", str(desk.data))


@pytest.fixture(scope="module")
def exceptions(desk: Desk) -> dict[str, dict[str, Any]]:
    detector = Detector(desk.reference)
    return {x.exception_id: x.model_dump(mode="json") for e in desk.events for x in detector.handle(e)}


def judge(desk: Desk, x: dict[str, Any], c: dict[str, Any], action: str, numbers: dict[str, Any]) -> list[str]:
    def ask(name: str, **params: Any) -> list[dict[str, Any]]:
        return desk.mirror.query(name, params, c["tenant_id"], datetime.fromisoformat(c["as_of"])).rows

    proposal = {"action": action, "numbers": numbers, "claims": [{"text": "x", "evidence_ids": ["e"]}]}
    return checks.review(x | {"as_of": c["as_of"]}, proposal, {"e"}, ask)


def numbers_for(c: dict[str, Any], numbers: dict[str, Any]) -> dict[str, Any]:
    return numbers | ({"line_no": int(c["key"].split("#")[1])} if c["type"] == "price_mismatch" else {})


def test_every_right_answer_passes(desk: Desk, exceptions: dict[str, dict[str, Any]]) -> None:
    for c in desk.cases:
        action, numbers, _ = solve(desk, c)
        assert judge(desk, exceptions[c["exception_id"]], c, action, numbers_for(c, numbers)) == [], c["case_id"]


def test_every_other_action_is_refused_except_asking_a_person(
    desk: Desk, exceptions: dict[str, dict[str, Any]]
) -> None:
    every = {a for group in checks.DRAFTS.values() for a in group} | {"close_no_action"}
    for c in desk.cases:
        right, numbers, _ = solve(desk, c)
        for action in every - {right}:
            assert judge(desk, exceptions[c["exception_id"]], c, action, numbers_for(c, numbers)), (
                c["case_id"],
                action,
            )
        assert judge(desk, exceptions[c["exception_id"]], c, "escalate", {}) == []


def test_every_wrong_number_is_refused(desk: Desk, exceptions: dict[str, dict[str, Any]]) -> None:
    for c in desk.cases:
        action, numbers, _ = solve(desk, c)
        ask = partial(judge, desk, exceptions[c["exception_id"]], c, action)
        for key, value in numbers.items():
            if isinstance(value, float):
                assert ask(numbers_for(c, numbers | {key: value + 1})), (c["case_id"], key)
            if isinstance(value, dict):
                first = next(iter(value))
                assert ask(numbers | {key: value | {first: value[first] - 1}}), (c["case_id"], key)


def test_claims_need_evidence_from_this_run() -> None:
    assert checks.unsupported([], {"a"})
    assert checks.unsupported([{"text": "t", "evidence_ids": []}], {"a"})
    assert "b" in checks.unsupported([{"text": "t", "evidence_ids": ["a", "b"]}], {"a"})[0]
    assert checks.unsupported([{"text": "t", "evidence_ids": ["a"]}], {"a"}) == []
