"""The reviewer's checks that need no model: is the proposal supported, and does it follow the playbooks?

They read the data again, on their own, so a wrong number or a claim taken from a customer's note does not pass
because an agent repeated it. A finding is a sentence an agent can act on and a person can read.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from packs.supplychain.documents import passages
from packs.supplychain.paths import desk_dir
from packs.supplychain.policy import CREDIT_LIMIT, PRICE_TOLERANCE

Ask = Callable[..., list[dict[str, Any]]]  # (query name, **params) -> rows, already bound to tenant and time
DRAFTS = {
    "allocation_shortfall": ("draft_allocation_plan",),
    "late_shipment": ("draft_expedite_request",),
    "short_pay": ("draft_credit_memo", "draft_dispute_response"),
    "price_mismatch": ("draft_order_hold",),
}
NO_DRAFT = ("escalate", "close_no_action")


def unsupported(claims: list[dict[str, Any]], shown: set[str]) -> list[str]:
    if not claims:
        return ["The proposal makes no claims, so nothing supports it."]
    out = []
    for c in claims:
        ids = c.get("evidence_ids") or []
        if not ids:
            out.append(f"No evidence is given for: {c.get('text', '')[:160]}")
        elif unknown := sorted(set(ids) - shown):
            out.append(f"These IDs were not returned by a tool in this run: {', '.join(unknown)}")
    return out


def split_claims(claims: list[dict[str, Any]], shown: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Claims that rest on a row or passage this run was shown, and those that do not. IDs never shown are removed."""
    kept, dropped = [], []
    for c in claims:
        known = [e for e in c.get("evidence_ids") or [] if e in shown]
        if known:
            kept.append(c | {"evidence_ids": known})
        else:
            dropped.append(c)
    return kept, dropped


def review(exception: dict[str, Any], proposal: dict[str, Any], shown: set[str], ask: Ask) -> list[str]:
    """Every problem with a proposal. An empty list means it may be drafted."""
    action, numbers, kind = proposal["action"], proposal.get("numbers") or {}, exception["kind"]
    found = unsupported(proposal.get("claims") or [], shown)
    if action == "escalate":  # asking a person is always allowed
        return found
    if action not in (*DRAFTS[kind], "close_no_action"):
        return [*found, f"{action} is not an action for a {kind} case."]
    check = {
        "allocation_shortfall": _allocation,
        "late_shipment": _late,
        "short_pay": _short_pay,
        "price_mismatch": _price,
    }[kind]
    return found + check(exception, action, numbers, ask)


def _near(value: Any, want: float, by: float = 0.01) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and abs(value - want) <= by + 1e-9


def _allocation(x: dict[str, Any], action: str, n: dict[str, Any], ask: Ask) -> list[str]:
    from packs.supplychain.tools import allocation_of

    if action == "close_no_action":
        return ["Stock does not cover the orders, so this case cannot be closed without a plan."]
    dc, sku, week = x["key"].split("|")
    where = {"dc_id": dc, "sku": sku, "week_start": week}
    stock, lines = ask("stock_position", **where)[-1], ask("open_demand", **where)
    given = n.get("allocation") or {}
    if sum(given.values()) > stock["on_hand"]:
        return [f"The plan gives {sum(given.values())} cases but only {stock['on_hand']} are on hand."]
    want = allocation_of(stock, lines)
    wrong = sorted(k for k in want.keys() | given.keys() if want.get(k) != given.get(k))
    return [f"The split does not follow PLB-ALLOC section 2 for: {', '.join(wrong)}."] if wrong else []


def _late(x: dict[str, Any], action: str, n: dict[str, Any], ask: Ask) -> list[str]:
    from packs.supplychain.tools import late_options_from

    out = late_options_from(ask, x["order_id"], datetime.fromisoformat(x["as_of"]))
    if out.get("status") == "rejected":
        return [out["reason"]]
    if out["inside_window"]:
        return [] if action == "close_no_action" else ["The latest carrier estimate is inside the delivery window."]
    if action == "close_no_action":
        return ["The latest carrier estimate is still after the delivery window."]
    best = out["options"][0]
    if (n.get("mode"), n.get("source_dc")) != (best["mode"], best["source_dc"]):
        want = f"mode {best['mode']} with source_dc {best['source_dc'] or 'null'}"
        got = f"mode {n.get('mode')} with source_dc {n.get('source_dc') or 'null'}"
        return [f"The cheapest option is {want}, {best['total']:.2f} dollars in total. The proposal has {got}."]
    if not _near(n.get("freight_cost"), best["freight_cost"]):
        return [f"The freight cost of that option is {best['freight_cost']:.2f} dollars."]
    return []


def _short_pay(x: dict[str, Any], action: str, n: dict[str, Any], ask: Ask) -> list[str]:
    order = x["order_id"]
    if any(b["kind"] == "credit" for b in ask("invoices_and_credits", order_id=order)):
        return [] if action == "close_no_action" else ["A credit was already issued for this order."]
    if action == "close_no_action":
        return ["No earlier credit is on file, so this case cannot be closed without a reply."]
    lines, signed = ask("order_lines", order_id=order), ask("proof_of_delivery", order_id=order)
    pay = next(p for p in ask("payments", order_id=order) if p["payment_id"] == x["key"])
    (terms,) = ask("contract_terms", customer_id=lines[0]["customer_id"])
    sku = pay["claimed_sku"]
    received = {r["qty_received"] for r in signed if r["sku"] == sku}
    sent = {r["qty_shipped"] for r in ask("shipment_lines", order_id=order) if r["sku"] == sku}
    if not received:
        return ["There is no signed proof of delivery. PLB-SHORTPAY section 3 says to escalate."]
    if len(received) > 1 or received != sent:
        return ["The ship notice and the proof of delivery do not agree. PLB-SHORTPAY section 3 says to escalate."]
    line = next(r for r in lines if r["sku"] == sku)
    missing = line["qty"] - received.pop()
    waited = (
        datetime.fromisoformat(pay["event_ts"]).date() - datetime.fromisoformat(signed[0]["event_ts"]).date()
    ).days
    owed = 0.0 if waited > terms["claim_window_days"] else round(missing * line["unit_price"], 2)
    if owed > CREDIT_LIMIT:
        return [f"The proven shortage is {owed:.2f} dollars, above the {CREDIT_LIMIT:.0f} limit. Escalate."]
    disputed = round(pay["claimed_qty"] * line["unit_price"] - owed, 2)
    out = []
    if action == "draft_credit_memo":
        if not owed:
            return ["No credit is owed: all cases were signed for, or the claim came after the claim window."]
        if not _near(n.get("credit_amount"), owed):
            out.append(f"The proven shortage is {missing} cases, {owed:.2f} dollars.")
    elif owed:
        return [f"The delivery was {missing} cases short, so {owed:.2f} dollars are owed as a credit memo."]
    elif n.get("credit_amount"):
        out.append("A dispute gives no credit.")
    if not _near(n.get("disputed_amount"), disputed):
        out.append(f"The part of the claim that is not supported is {disputed:.2f} dollars.")
    return out


def _price(x: dict[str, Any], action: str, n: dict[str, Any], ask: Ask) -> list[str]:
    order_id, number = x["key"].split("#")
    line = next(r for r in ask("order_lines", order_id=order_id) if r["line_no"] == int(number))
    amended = any(
        p.kind == "amendment"
        and p.contract_id == line["contract_id"]
        and line["sku"] in p.text
        and f"{line['unit_price']:.2f}" in p.text
        for p in passages(desk_dir() / "documents")
    )
    if amended:
        return [] if action == "close_no_action" else ["A signed amendment supports the order price."]
    if action == "close_no_action":
        return ["No signed amendment supports the order price."]
    same = {k: line[k] for k in ("contract_id", "sku", "order_date", "ship_date")}
    want = ask("contract_price", **same)[0]["price_to_use"]
    out = [] if n.get("line_no") == int(number) else [f"The line in question is line {number}."]
    if abs(line["unit_price"] - want) <= PRICE_TOLERANCE * want:
        out.append("The order price is within half a percent of the contract price.")
    if not _near(n.get("correct_price"), want, 0.005):
        out.append(f"The contract price for that order date is {want:.2f} dollars.")
    return out
