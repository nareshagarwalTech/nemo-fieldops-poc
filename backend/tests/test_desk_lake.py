"""The lakehouse mirror and its named queries. The main test solves all sixty cases from the queries alone."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pytest

from packs.supplychain.documents import passages
from packs.supplychain.lake.catalogue import CATALOGUE, QueryRefusedError, bind
from packs.supplychain.policy import CREDIT_LIMIT, PRICE_TOLERANCE, Claim, allocate, rescue_options
from tests.desk import Desk

Answer = tuple[str, dict[str, Any], set[str]]


def test_repeated_events_are_kept_once_and_every_expectation_holds(desk: Desk) -> None:
    count = desk.mirror.db.execute("SELECT count(*), count(DISTINCT event_id) FROM silver_events").fetchone()
    assert count == (len(desk.events), len(desk.events))
    assert len(desk.expectations) == 10 and not any(desk.expectations.values())


def solve(desk: Desk, c: dict[str, Any]) -> Answer:
    """What a careful person would do with the named queries, the playbooks and nothing else."""
    if c["type"] == "allocation_shortfall":
        dc, sku, week = c["key"].split("|")
        where = {"dc_id": dc, "sku": sku, "week_start": week}
        (stock,), lines = desk.ask(c, "stock_position", **where), desk.ask(c, "open_demand", **where)
        claims = [Claim(x["customer_id"], x["priority"], x["fill_rate_min"], x["qty"]) for x in lines]
        seen = {stock["evidence_id"], *(x["evidence_id"] for x in lines)}
        return "draft_allocation_plan", {"allocation": allocate(stock["on_hand"], claims)}, seen
    if c["type"] == "price_mismatch":
        order_id, number = c["key"].split("#")
        line = next(x for x in desk.ask(c, "order_lines", order_id=order_id) if x["line_no"] == int(number))
        same = {k: line[k] for k in ("contract_id", "sku", "order_date", "ship_date")}
        (price,) = desk.ask(c, "contract_price", **same)
        seen = {line["evidence_id"], price["evidence_id"]}
        for p in passages(desk.data / "documents"):
            if p.doc_id.startswith("AMD") and line["contract_id"] == p.contract_id and line["sku"] in p.text:
                assert f"{line['unit_price']:.2f}" in p.text
                return "close_no_action", {}, seen
        assert abs(line["unit_price"] - price["price_to_use"]) > PRICE_TOLERANCE * price["price_to_use"]
        return "draft_order_hold", {"correct_price": price["price_to_use"]}, seen
    if c["type"] == "late_shipment":
        return _solve_late(desk, c)
    return _solve_short_pay(desk, c)


def _order_of(desk: Desk, c: dict[str, Any], field: str) -> str:
    return next(e.payload["order_id"] for e in desk.events if e.payload.get(field) == c["key"])


def _solve_late(desk: Desk, c: dict[str, Any]) -> Answer:
    order_id = _order_of(desk, c, "shipment_id")
    lines, updates = desk.ask(c, "order_lines", order_id=order_id), desk.ask(c, "carrier_updates", order_id=order_id)
    (terms,) = desk.ask(c, "contract_terms", customer_id=lines[0]["customer_id"])
    seen = {updates[0]["evidence_id"]}
    due = date.fromisoformat(lines[0]["delivery_date"])
    window_end = date.fromordinal(due.toordinal() + terms["grace_days"])
    eta = date.fromisoformat(updates[0]["eta"])
    if eta <= window_end:
        return "close_no_action", {}, seen
    (rate,) = desk.ask(c, "expedite_rate", order_id=order_id)
    sources: dict[str, float] = {}
    offers = desk.ask(c, "rescue_sources", order_id=order_id)
    for dc in {x["from_dc"] for x in offers}:
        mine = [x for x in offers if x["from_dc"] == dc]
        if all(x["spare"] >= x["qty_needed"] for x in mine):
            sources[dc] = mine[0]["transfer_per_case"]
    best = rescue_options(
        cases=sum(x["qty"] for x in lines),
        order_value=sum(x["line_value"] for x in lines),
        decided=date.fromisoformat(c["as_of"][:10]),
        eta=eta,
        window_end=window_end,
        pct_per_day=terms["late_pct_per_day"],
        cap_pct=terms["late_cap_pct"],
        expedite_per_case=rate["expedite_per_case"],
        transfer_per_case=sources,
    )[0]
    numbers = {"mode": best.action, "source_dc": best.source_dc, "freight_cost": best.freight_cost}
    return "draft_expedite_request", numbers, seen


def _solve_short_pay(desk: Desk, c: dict[str, Any]) -> Answer:
    order_id = _order_of(desk, c, "payment_id")
    lines, sent = desk.ask(c, "order_lines", order_id=order_id), desk.ask(c, "shipment_lines", order_id=order_id)
    signed, bills = (
        desk.ask(c, "proof_of_delivery", order_id=order_id),
        desk.ask(c, "invoices_and_credits", order_id=order_id),
    )
    (pay,) = desk.ask(c, "payments", order_id=order_id)
    (terms,) = desk.ask(c, "contract_terms", customer_id=lines[0]["customer_id"])
    seen = {x["evidence_id"] for x in [*sent, *signed, *bills, pay]}
    if any(b["kind"] == "credit" for b in bills):
        return "close_no_action", {}, seen
    sku = pay["claimed_sku"]
    got = {x["qty_received"] for x in signed if x["sku"] == sku}
    left = {x["qty_shipped"] for x in sent if x["sku"] == sku}
    if len(got) != 1 or got != left:
        return "escalate", {}, seen
    line = next(x for x in lines if x["sku"] == sku)
    missing = line["qty"] - got.pop()
    waited = datetime.fromisoformat(pay["event_ts"]).date() - datetime.fromisoformat(signed[0]["event_ts"]).date()
    credit = 0.0 if waited.days > terms["claim_window_days"] else round(missing * line["unit_price"], 2)
    if credit > CREDIT_LIMIT:
        return "escalate", {}, seen
    disputed = round(pay["claimed_qty"] * line["unit_price"] - credit, 2)
    action = "draft_credit_memo" if credit else "draft_dispute_response"
    return action, {"credit_amount": credit, "disputed_amount": disputed}, seen


def test_every_answer_can_be_reached_from_the_named_queries(desk: Desk) -> None:
    for c in desk.cases:
        action, numbers, seen = solve(desk, c)
        label = (c["case_id"], c["type"], c["edge"] or c["true_cause"])
        assert [action] == c["actions"], label
        for key, value in numbers.items():
            want = c["expected"][key]
            assert value == (pytest.approx(want, abs=0.01) if isinstance(want, float) else want), (*label, key)
        # Evidence for a whole order may be named by its lines, so compare those by prefix.
        listed = {e for e in c["evidence"] if not (e.startswith(("orders:", "shipments:")) and "#" not in e)}
        assert listed <= seen, label


def test_nothing_after_the_case_time_is_visible(desk: Desk) -> None:
    for c in desk.cases:
        if c["type"] == "late_shipment":
            order_id = _order_of(desk, c, "shipment_id")
            for name in ("carrier_updates", "proof_of_delivery", "payments"):
                for row in desk.ask(c, name, order_id=order_id):
                    assert row["event_ts"] <= c["as_of"][:19]


def test_a_tenant_cannot_read_the_other_tenants_rows(desk: Desk) -> None:
    mine = next(e for e in desk.events if e.tenant_id == "harrowfen" and "order_id" in e.payload)
    late = datetime(2027, 1, 1)
    asked = {"order_id": mine.payload["order_id"]}
    assert desk.mirror.query("order_lines", asked, "harrowfen", late).rows
    for name, q in CATALOGUE.items():
        if set(q.params) == {"order_id"}:
            assert desk.mirror.query(name, asked, "pellbrook", late).rows == []
        assert ":tenant_id" in q.sql, name


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("drop_everything", {}),
        ("order_lines", {}),
        ("order_lines", {"order_id": "SO-1", "tenant_id": "harrowfen"}),
        ("order_lines", {"order_id": "SO-1' OR '1'='1"}),
        ("stock_position", {"dc_id": "HF-DC1", "sku": "SKU-001", "week_start": "next week"}),
    ],
)
def test_anything_outside_the_catalogue_is_refused(name: str, params: dict[str, str]) -> None:
    with pytest.raises(QueryRefusedError):
        bind(name, params, "harrowfen", datetime(2026, 12, 1))


def test_long_answers_are_cut_and_say_so(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    from packs.supplychain.lake import planes

    order = next(e for e in desk.events if e.topic == "desk.orders" and len(e.payload["lines"]) >= 3)
    monkeypatch.setattr(planes, "LIMIT", 2)
    got = desk.mirror.query(
        "order_lines", {"order_id": order.payload["order_id"]}, order.tenant_id, datetime(2027, 1, 1)
    )
    assert len(got.rows) == 2 and got.truncated
