"""Approval roles, the two-person rule, and what may reach the ERP."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from core import store
from packs.supplychain import approvals as ap


@pytest.fixture(autouse=True)
def _store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    yield


def park(action_id: str = "ACT-1", action: str = "draft_credit_memo", **payload: Any) -> None:
    payload = {"credit_amount": 100.0} | payload
    db = store.for_domain("supplychain")
    db.request_approval(action_id, "run-1", action, payload, ("operations_manager",), "supplychain", "harrowfen")


def test_only_the_right_role_decides() -> None:
    park()
    for role in ("analyst", "finance_lead"):
        with pytest.raises(PermissionError):
            ap.decide("ACT-1", "approved", "sam", role)
    assert ap.decide("ACT-1", "approved", "sam", "operations_manager")["status"] == "approved"
    with pytest.raises(store.AlreadyDecidedError):
        ap.decide("ACT-1", "rejected", "sam", "operations_manager")


def test_a_large_credit_needs_two_different_people() -> None:
    park(credit_amount=2000.01)
    assert ap.decide("ACT-1", "approved", "Sam", "operations_manager")["status"] == "awaiting_second"
    with pytest.raises(ap.NotApprovedError):
        ap.approved_action("ACT-1")
    with pytest.raises(PermissionError):
        ap.decide("ACT-1", "approved", "ana", "operations_manager")
    with pytest.raises(PermissionError, match="another person"):
        ap.decide("ACT-1", "approved", " sam", "finance_lead")
    assert ap.decide("ACT-1", "approved", "ana", "finance_lead")["status"] == "approved"
    assert [a.role for a in ap.approved_action("ACT-1").approved_by] == ["operations_manager", "finance_lead"]


def test_the_limit_itself_needs_one_person_and_a_second_rejection_counts() -> None:
    park(credit_amount=2000.0)
    assert ap.decide("ACT-1", "approved", "sam", "operations_manager")["status"] == "approved"
    park("ACT-2", credit_amount=3000.0)
    ap.decide("ACT-2", "approved", "sam", "operations_manager")
    assert ap.decide("ACT-2", "rejected", "ana", "finance_lead")["status"] == "rejected"


async def test_nothing_reaches_the_erp_without_an_approval() -> None:
    link = ap.embedded_link()
    park()
    row = ap.standing("ACT-1")
    assert row is not None
    for forged in (row, row | {"status": "approved"}, {"approval_id": "ACT-none"}):
        with pytest.raises(ap.NotApprovedError):
            await link.apply(forged)
    assert (await link.http.get("/actions")).json() == []
    bare = {"action_id": "ACT-1", "tenant_id": "harrowfen", "action": "credit_memo", "payload": {}, "approved_by": []}
    assert (await link.http.post("/actions", json=bare)).status_code == 422


async def test_the_credit_limit_is_checked_again_at_apply() -> None:
    park(credit_amount=5000.01)
    ap.decide("ACT-1", "approved", "sam", "operations_manager")
    ap.decide("ACT-1", "approved", "ana", "finance_lead")
    with pytest.raises(ap.NotApprovedError, match="limit"):
        await ap.embedded_link().apply({"approval_id": "ACT-1"})


async def test_a_second_apply_changes_nothing_and_one_confirmation_arrives() -> None:
    link = ap.embedded_link()
    park()
    ap.decide("ACT-1", "approved", "sam", "operations_manager")
    first = await link.apply({"approval_id": "ACT-1"})
    again = await link.apply({"approval_id": "ACT-1"})
    assert (first["repeat"], again["repeat"]) == (False, True) and first["document_id"] == again["document_id"]
    assert len((await link.http.get("/actions")).json()) == 1
    got = await link.confirmation("ACT-1")
    assert got is not None and got["payload"]["action_id"] == "ACT-1"
    assert len(link.publisher.topics["desk.confirmations"]) == 1  # type: ignore[attr-defined]


async def test_a_missing_confirmation_is_reported_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ap, "CONFIRM_SECONDS", 0.1)
    assert await ap.embedded_link().confirmation("ACT-9") is None
