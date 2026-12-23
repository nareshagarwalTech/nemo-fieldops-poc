"""The seeded supply chain data: repeatable, complete, and consistent with its hidden answers."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from packs.supplychain import events as ev
from packs.supplychain.documents import passages, search
from packs.supplychain.paths import answers_path, desk_dir
from packs.supplychain.policy import CREDIT_LIMIT, Claim, allocate, late_penalty
from packs.supplychain.seed.__main__ import DEFAULT_SEED, write
from tests.desk import Desk


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_same_seed_same_bytes_and_the_committed_files_are_current(tmp_path: Path) -> None:
    write(DEFAULT_SEED, tmp_path / "a", tmp_path / "a.json")
    made = _files(tmp_path / "a")
    assert made == _files(desk_dir()), "run `make desk-data` and commit the result"
    assert (tmp_path / "a.json").read_bytes() == answers_path().read_bytes()
    write(DEFAULT_SEED + 1, tmp_path / "b", tmp_path / "b.json")
    assert _files(tmp_path / "b") != made


def test_sixty_cases_twelve_of_each_type_and_twelve_edges(desk: Desk) -> None:
    plain = Counter(c["type"] for c in desk.cases if not c["edge"])
    assert plain == dict.fromkeys(("allocation_shortfall", "late_shipment", "short_pay", "price_mismatch"), 12)
    assert sum(1 for c in desk.cases if c["edge"]) == 12
    assert len({c["exception_id"] for c in desk.cases}) == 60


def test_the_answers_are_not_in_the_data(desk: Desk) -> None:
    text = b"".join(_files(desk.data).values()).decode()
    assert "true_cause" not in text and "DESK-" not in text and "EX-" not in text
    assert desk_dir() not in answers_path().parents


def test_every_cited_clause_exists_and_belongs_to_the_tenant(desk: Desk) -> None:
    found = {p.chunk_id: p for p in passages(desk.data / "documents")}
    assert len({p.doc_id for p in found.values()}) == 25
    for c in desk.cases:
        for cited in c["citations"]:
            assert found[cited].tenant_id in (c["tenant_id"], "all"), (c["case_id"], cited)


def test_document_search_keeps_tenants_and_contracts_apart(desk: Desk) -> None:
    docs = desk.data / "documents"
    hits = search(docs, "shortage claim window days", "pellbrook", "CTR-PB-01")
    assert hits[0]["chunk_id"] in ("CTR-PB-01#s4", "PLB-SHORTPAY#s2")
    ids = {h["doc_id"] for q in ("late penalty", "prices", "fill rate") for h in search(docs, q, "pellbrook")}
    assert not any(d.startswith("CTR-HF") or d.startswith("AMD-HF") for d in ids)
    with pytest.raises(ValueError):
        search(docs, "prices", "pellbrook' OR '1'='1")


def test_allocation_policy() -> None:
    claims = [Claim("a", 1, 0.9, 60), Claim("b", 2, 0.9, 60), Claim("c", 3, 0.5, 20)]
    assert allocate(200, claims) == {"a": 60, "b": 60, "c": 20}
    assert allocate(125, claims) == {"a": 60, "b": 55, "c": 10}  # minimums 54, 54, 10; 7 left go by priority
    assert allocate(50, claims) == {"a": 50, "b": 0, "c": 0}


def test_late_penalty_stops_at_the_cap() -> None:
    assert late_penalty(1000, 0, 2, 10) == 0
    assert late_penalty(1000, 3, 2, 10) == 60
    assert late_penalty(1000, 9, 2, 10) == 100


def test_expected_numbers_respect_the_limits(desk: Desk) -> None:
    for c in desk.cases:
        x = c["expected"]
        if c["actions"] == ["draft_allocation_plan"]:
            assert sum(x["allocation"].values()) == x["on_hand"] < x["ordered"]
        if c["actions"] == ["draft_credit_memo"]:
            assert 0 < x["credit_amount"] <= CREDIT_LIMIT


def test_events_are_in_time_order_and_valid(desk: Desk) -> None:
    assert [e.event_ts for e in desk.events] == sorted(e.event_ts for e in desk.events)
    assert {e.topic for e in desk.events} == set(ev.SOURCE_TOPICS)
    for e in desk.events:
        ev.PAYLOADS[e.topic].model_validate(e.payload)
