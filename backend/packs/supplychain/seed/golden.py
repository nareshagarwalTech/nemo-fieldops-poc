"""The hidden answers: for each planted exception, the right action, its numbers, and the evidence that proves it.

Everything here is computed from the world. Nothing is typed by hand. Only the evals may read the file it writes.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta
from typing import Any

from packs.supplychain import events as ev
from packs.supplychain.policy import CREDIT_SECOND_APPROVER, Claim, allocate, rescue_options, week_start
from packs.supplychain.seed.documents import AMENDMENT
from packs.supplychain.seed.world import Case, World

ESCALATE = {
    "credit_over_limit",
    "missing_proof_of_delivery",
    "conflict_notice_and_delivery",
    "conflict_two_deliveries",
}


def build_golden(world: World, events: list[ev.Event]) -> list[dict[str, Any]]:
    updates: dict[str, list[ev.Event]] = {}
    for e in events:
        if e.topic == ev.CARRIER:
            updates.setdefault(e.payload["shipment_id"], []).append(e)
    out = []
    for i, case in enumerate(sorted(world.cases, key=lambda c: (c.as_of, c.kind, c.tenant))):
        key, answer = ANSWERS[case.kind](case, world, updates)
        out.append(
            {
                "case_id": f"DESK-{i + 1:02d}",
                "exception_id": ev.exception_id(case.kind, case.tenant, key),
                "tenant_id": case.tenant,
                "type": case.kind,
                "key": key,
                "as_of": case.as_of.isoformat(),
                "true_cause": case.variant,
                "edge": case.edge,
                **answer,
            }
        )
    return out


def _allocation(case: Case, world: World, _: Any) -> tuple[str, dict[str, Any]]:
    assert case.stock
    dc, sku, week = case.stock
    snap = next(s for s in world.snapshots if (s["dc_id"], s["sku"], s["week_start"]) == (dc, sku, week.isoformat()))
    claims, evidence = [], [f"inventory:{dc}|{sku}|{week.isoformat()}"]
    for o in world.orders:
        for n, x in enumerate(o.lines):
            if o.dc == dc and x.sku == sku and week_start(o.ships) == week:
                claims.append(
                    Claim(o.customer["customer_id"], o.contract["priority"], o.contract["fill_rate_min"], x.qty)
                )
                evidence.append(f"orders:{o.order_id}#{n + 1}")
    plan = allocate(snap["on_hand"], claims)
    first = min(claims, key=lambda c: (c.priority, c.customer_id))
    return f"{dc}|{sku}|{week.isoformat()}", {
        "actions": ["draft_allocation_plan"],
        "expected": {
            "on_hand": snap["on_hand"],
            "ordered": sum(c.ordered for c in claims),
            "allocation": dict(sorted(plan.items())),
        },
        "tolerance": {"cases_per_customer": 2},
        "evidence": evidence,
        "citations": ["PLB-ALLOC#s2", f"{first.customer_id.replace('CU-', 'CTR-')}#s2"],
    }


def _late(case: Case, _: World, updates: dict[str, list[ev.Event]]) -> tuple[str, dict[str, Any]]:
    o = case.order
    assert o
    last = updates[o.shipment_id][-1]
    evidence = [f"carrier_updates:{last.event_id}", f"orders:{o.order_id}", f"shipments:{o.shipment_id}"]
    cite = [f"{o.contract['contract_id']}#s3"]
    if case.edge == "no_action_back_on_time":
        return o.shipment_id, _no_action(evidence, [*cite, "PLB-LATE#s1"])
    options = rescue_options(**case.facts)
    best = options[0]
    return o.shipment_id, {
        "actions": ["draft_expedite_request"],
        "expected": {
            "mode": best.action,
            "source_dc": best.source_dc,
            "freight_cost": best.freight_cost,
            "penalty_if_waiting": next(x.penalty for x in options if x.action == "wait"),
            "options": [asdict(x) | {"total": x.total} for x in options],
        },
        "tolerance": {"dollars": 1.0},
        "evidence": evidence,
        "citations": cite,
    }


def _short_pay(case: Case, _: World, updates: dict[str, list[ev.Event]]) -> tuple[str, dict[str, Any]]:
    o, f = case.order, case.facts
    assert o and o.payment
    signed = [e for e in updates[o.shipment_id] if e.payload["status"] == "delivered"]
    evidence = [f"payments:{o.payment_id}", f"invoices:{o.invoice_id}", f"shipments:{o.shipment_id}"]
    evidence += [f"carrier_updates:{e.event_id}" for e in signed]
    clause = f"{o.contract['contract_id']}#s4"
    if case.edge == "no_action_already_credited":
        return o.payment_id, _no_action([*evidence, f"credits:{o.invoice_id}"], ["PLB-SHORTPAY#s2"])
    if case.edge in ESCALATE:
        why = "POL-AUTHORITY#s2" if case.edge == "credit_over_limit" else "PLB-SHORTPAY#s3"
        return o.payment_id, {
            "actions": ["escalate"],
            "expected": {},
            "tolerance": {},
            "evidence": evidence,
            "citations": [why],
        }
    credit = round(f["credit_qty"] * f["unit_price"], 2)
    disputed = round((f["claimed"] - f["credit_qty"]) * f["unit_price"], 2)
    return o.payment_id, {
        "actions": ["draft_credit_memo" if credit else "draft_dispute_response"],
        "expected": {
            "credit_amount": credit,
            "disputed_amount": disputed,
            "sku": f["sku"],
            "second_approver": credit > CREDIT_SECOND_APPROVER,
            "last_claim_day": (o.delivers + timedelta(days=o.contract["claim_window_days"])).isoformat(),
        },
        "tolerance": {"dollars": 1.0},
        "evidence": evidence,
        "citations": [clause],
    }


def _price(case: Case, world: World, _: Any) -> tuple[str, dict[str, Any]]:
    o, f = case.order, case.facts
    assert o
    n = next(i for i, x in enumerate(o.lines) if x.sku == f["sku"]) + 1
    contract = o.contract["contract_id"]
    row = next(
        p
        for p in world.ref["contract_prices"]
        if (p["contract_id"], p["sku"]) == (contract, f["sku"])
        and p["valid_from"] <= f["ordered"].isoformat() <= p["valid_to"]
    )
    evidence = [f"orders:{o.order_id}#{n}", f"contract_prices:{contract}|{f['sku']}|{row['valid_from']}"]
    if case.edge == "no_action_signed_amendment":
        return f"{o.order_id}#{n}", _no_action(evidence, [f"{AMENDMENT}#s1"])
    return f"{o.order_id}#{n}", {
        "actions": ["draft_order_hold"],
        "expected": {"line_no": n, "ordered_price": f["ordered_price"], "correct_price": f["contract_price"]},
        "tolerance": {"dollars": 0.01},
        "evidence": evidence,
        "citations": [f"{contract}#s5"],
    }


def _no_action(evidence: list[str], citations: list[str]) -> dict[str, Any]:
    return {
        "actions": ["close_no_action"],
        "expected": {},
        "tolerance": {},
        "evidence": evidence,
        "citations": citations,
    }


ANSWERS = {
    "allocation_shortfall": _allocation,
    "late_shipment": _late,
    "short_pay": _short_pay,
    "price_mismatch": _price,
}
