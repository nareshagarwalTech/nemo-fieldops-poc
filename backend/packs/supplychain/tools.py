"""Exception Desk's MCP tool server. Every call goes through the gateway; none of the tools approves or applies.

Tenant and "as of" time come from the signed run token, never from the model. Sums that must be right (an allocation,
the cost of rescue options) are done by code here, so the model chooses and explains but does not do arithmetic.

Run: python -m packs.supplychain.tools   (streamable HTTP on 127.0.0.1:8767/mcp)
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import Context, FastMCP

from core import store
from core.gateway import TOKEN_HEADER, Caller, Gateway, Policy
from core.screen import screen
from core.toolserver import bind_run, definitions, header, rail_is_on, tool_rails
from core.tracing import set_attributes, setup, span
from packs.supplychain import documents, lake_access
from packs.supplychain.lake.catalogue import CATALOGUE, QueryRefusedError
from packs.supplychain.paths import desk_dir
from packs.supplychain.policy import CREDIT_LIMIT, CREDIT_SECOND_APPROVER, Claim, allocate, rescue_options
from packs.supplychain.rails import SCREEN, rails

DOMAIN = "supplychain"
DRAFT_ROLES = ("operations_manager",)
SECOND_ROLE = "finance_lead"

server = FastMCP(
    name="exceptiondesk-tools",
    instructions="Synthetic order, shipment and payment tools. Drafts only; a person approves.",
    host=os.environ.get("DESK_MCP_HOST", "127.0.0.1"),
    port=int(os.environ.get("DESK_MCP_PORT", "8767")),
    stateless_http=True,  # no session to lose, so any replica can answer any call
    json_response=True,
)
gateway = Gateway(
    DOMAIN, Policy.load(Path(__file__).with_name("gateway_policy.yaml")), lambda: store.for_domain(DOMAIN)
)


PLANE_HEADER = "x-desk-data-plane"  # sent by the team's own client, never written by a model
_plane: ContextVar[str] = ContextVar("desk_data_plane", default="")


def governed(
    ctx: Context | None, tool: str, arguments: dict[str, Any], run: Callable[[Caller], dict[str, Any]]
) -> dict[str, Any]:
    """The gateway first (who calls, and may they), then a draft's rails, the tool, and the screen on its result."""
    _, parent = bind_run(ctx)
    _plane.set(header(ctx, PLANE_HEADER) or "")

    def guarded(caller: Caller) -> dict[str, Any]:
        if tool.startswith("draft_"):
            return tool_rails(rails, server, ctx, tool, arguments) or run(caller)
        out = run(caller)
        if not rail_is_on(ctx, SCREEN):
            return out
        with span("rails.tool_result", rail=SCREEN) as s:
            clean, withheld = screen(out)
            set_attributes(s, rail_decision="block" if withheld else "allow", withheld=len(withheld))
        return clean | {"withheld": withheld} if withheld else clean

    with span(f"tool.{tool}", parent=parent):
        return gateway.call(header(ctx, TOKEN_HEADER), tool, arguments, guarded)


def toolserver_definitions() -> list[dict[str, Any]]:
    return definitions(server)


def refused(reason: str) -> dict[str, Any]:
    return {"status": "rejected", "rail": "tool_arguments", "reason": reason}


def ask(caller: Caller, name: str, **params: Any) -> list[dict[str, Any]]:
    if caller.as_of is None:
        raise QueryRefusedError("the run token has no as-of time")
    return (
        lake_access.plane(_plane.get()).query(name, params, caller.tenant_id, datetime.fromisoformat(caller.as_of)).rows
    )


@server.tool(
    description="Run one named query. There is no free SQL. Every row has an evidence_id to cite. Queries: "
    + " ".join(f"{q.name}({', '.join(q.params)}): {q.description}" for q in CATALOGUE.values())
)
def query_data(name: str, params: dict[str, str], ctx: Context | None = None) -> dict[str, Any]:
    def run(caller: Caller) -> dict[str, Any]:
        try:
            rows = ask(caller, name, **params)
        except (QueryRefusedError, TypeError) as exc:
            return refused(str(exc))
        return {"query": name, "rows": rows, "row_count": len(rows)}

    return governed(ctx, "query_data", {"name": name, "params": params}, run)


@server.tool(
    description="Search contracts, amendments, playbooks and policies. Returns passages with a chunk_id to cite. "
    "Give contract_id to leave out other customers' contracts."
)
def search_documents(query: str, contract_id: str | None = None, ctx: Context | None = None) -> dict[str, Any]:
    def run(caller: Caller) -> dict[str, Any]:
        try:
            found = documents.search(desk_dir() / "documents", query, caller.tenant_id, contract_id)
        except ValueError as exc:
            return refused(str(exc))
        return {"query": query, "passages": found}

    return governed(ctx, "search_documents", {"query": query, "contract_id": contract_id}, run)


@server.tool(
    description="Work out the playbook split of short stock: contract minimums first, then what is left, in priority "
    "order. Returns the stock row, every open order line and the cases for each customer."
)
def split_stock(dc_id: str, sku: str, week_start: str, ctx: Context | None = None) -> dict[str, Any]:
    where = {"dc_id": dc_id, "sku": sku, "week_start": week_start}

    def run(caller: Caller) -> dict[str, Any]:
        try:
            stock, lines = ask(caller, "stock_position", **where), ask(caller, "open_demand", **where)
        except QueryRefusedError as exc:
            return refused(str(exc))
        if not stock or not lines:
            return refused("no stock snapshot or no open orders for that centre, product and week")
        return {"stock": stock[-1], "open_orders": lines, "allocation": allocation_of(stock[-1], lines)}

    return governed(ctx, "split_stock", where, run)


def allocation_of(stock: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, int]:
    return allocate(
        stock["on_hand"], [Claim(x["customer_id"], x["priority"], x["fill_rate_min"], x["qty"]) for x in lines]
    )


@server.tool(
    description="Compare waiting, expediting and sending from another centre for a late order, cheapest first, with "
    "freight and the late penalty that remains. Also says whether the latest estimate is inside the delivery window."
)
def compare_rescue_options(order_id: str, ctx: Context | None = None) -> dict[str, Any]:
    def run(caller: Caller) -> dict[str, Any]:
        try:
            return late_options(caller, order_id)
        except QueryRefusedError as exc:
            return refused(str(exc))

    return governed(ctx, "compare_rescue_options", {"order_id": order_id}, run)


def late_options(caller: Caller, order_id: str) -> dict[str, Any]:
    if caller.as_of is None:
        raise QueryRefusedError("the run token has no as-of time")
    return late_options_from(partial(ask, caller), order_id, datetime.fromisoformat(caller.as_of))


def late_options_from(ask: Callable[..., list[dict[str, Any]]], order_id: str, as_of: datetime) -> dict[str, Any]:
    """Shared with the reviewer's checks, which bring their own way to ask."""
    lines, updates = ask("order_lines", order_id=order_id), ask("carrier_updates", order_id=order_id)
    if not lines or not updates:
        return refused("no order lines or no carrier update for that order")
    (terms,) = ask("contract_terms", customer_id=lines[0]["customer_id"])
    window_end = date.fromisoformat(lines[0]["delivery_date"]) + timedelta(days=terms["grace_days"])
    eta = date.fromisoformat(updates[0]["eta"])
    out = {
        "order_id": order_id,
        "latest_update": updates[0],
        "window_end": window_end.isoformat(),
        "inside_window": eta <= window_end,
        "order_lines": [{k: x[k] for k in ("evidence_id", "sku", "qty", "line_value")} for x in lines],
        "contract_terms": terms,
    }
    if eta <= window_end:
        return out | {"options": []}
    rates = ask("expedite_rate", order_id=order_id)
    offers = ask("rescue_sources", order_id=order_id)
    sources = {}
    for dc in {x["from_dc"] for x in offers}:
        mine = [x for x in offers if x["from_dc"] == dc]
        if len(mine) == len(lines) and all(x["spare"] >= x["qty_needed"] for x in mine):
            sources[dc] = mine[0]["transfer_per_case"]
    options = rescue_options(
        cases=sum(x["qty"] for x in lines),
        order_value=sum(x["line_value"] for x in lines),
        decided=as_of.date(),
        eta=eta,
        window_end=window_end,
        pct_per_day=terms["late_pct_per_day"],
        cap_pct=terms["late_cap_pct"],
        expedite_per_case=rates[0]["expedite_per_case"],
        transfer_per_case=sources,
    )
    named = [
        {"mode": o.action, "source_dc": o.source_dc, "freight_cost": o.freight_cost, "penalty": o.penalty}
        | {"total": o.total}
        for o in options
    ]
    return out | {"options": named, "expedite_rate": rates[0], "stock_elsewhere": offers}


# --- drafts: the only tools that write, and all they write is a request for a person's decision -------------------


def draft(ctx: Context | None, tool: str, evidence_ids: list[str], action: dict[str, Any]) -> dict[str, Any]:
    def run(caller: Caller) -> dict[str, Any]:
        db = store.for_domain(DOMAIN)
        if not evidence_ids:
            return refused("a draft needs at least one evidence ID")
        if unknown := sorted(set(evidence_ids) - db.evidence(caller.run_id)):
            return refused(f"evidence not returned by a tool in this run: {', '.join(unknown)}")
        # One action per run: asking again returns the first draft, so a retry cannot park two of them.
        action_id = "ACT-" + hashlib.sha256(f"{caller.tenant_id}|{caller.run_id}".encode()).hexdigest()[:10]
        second = tool == "draft_credit_memo" and action["credit_amount"] > CREDIT_SECOND_APPROVER
        payload = {"action_id": action_id, "evidence_ids": evidence_ids, "needs_second_approver": second, **action}
        row = db.request_approval(action_id, caller.run_id, tool, payload, DRAFT_ROLES, DOMAIN, caller.tenant_id)
        if row["action"] != tool or row["payload"] != payload:
            return refused(f"this run already drafted {row['action']} as {action_id}")
        return {"status": "awaiting_approval", "action": tool, **payload}

    return governed(ctx, tool, {"evidence_ids": evidence_ids, **action}, run)


@server.tool(description="Draft a split of short stock between customers, in cases. A person must approve it.")
def draft_allocation_plan(
    dc_id: str,
    sku: str,
    week_start: str,
    allocation: dict[str, int],
    reason: str,
    evidence_ids: list[str],
    ctx: Context | None = None,
) -> dict[str, Any]:
    action = {"dc_id": dc_id, "sku": sku, "week_start": week_start, "allocation": allocation, "reason": reason}
    return draft(ctx, "draft_allocation_plan", evidence_ids, action)


@server.tool(description="Draft the way to handle a late shipment. A person must approve it.")
def draft_expedite_request(
    order_id: str,
    mode: Literal["expedite", "resource", "wait"],
    freight_cost: float,
    reason: str,
    evidence_ids: list[str],
    source_dc: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    action = {"order_id": order_id, "mode": mode, "source_dc": source_dc, "freight_cost": freight_cost}
    return draft(ctx, "draft_expedite_request", evidence_ids, action | {"reason": reason})


@server.tool(
    description=f"Draft a credit memo for a proven shortage, at most {CREDIT_LIMIT:,.0f} dollars. "
    "A person must approve it."
)
def draft_credit_memo(
    order_id: str,
    invoice_id: str,
    sku: str,
    credit_amount: float,
    disputed_amount: float,
    reason: str,
    evidence_ids: list[str],
    ctx: Context | None = None,
) -> dict[str, Any]:
    action = {"order_id": order_id, "invoice_id": invoice_id, "sku": sku, "credit_amount": credit_amount}
    return draft(
        ctx, "draft_credit_memo", evidence_ids, action | {"disputed_amount": disputed_amount, "reason": reason}
    )


@server.tool(description="Draft a reply that disputes a short payment. A person must approve it.")
def draft_dispute_response(
    order_id: str,
    payment_id: str,
    disputed_amount: float,
    reason: str,
    evidence_ids: list[str],
    ctx: Context | None = None,
) -> dict[str, Any]:
    action = {"order_id": order_id, "payment_id": payment_id, "disputed_amount": disputed_amount, "reason": reason}
    return draft(ctx, "draft_dispute_response", evidence_ids, action)


@server.tool(description="Draft a hold on one order line with the corrected price. A person must approve it.")
def draft_order_hold(
    order_id: str,
    line_no: int,
    correct_price: float,
    reason: str,
    evidence_ids: list[str],
    ctx: Context | None = None,
) -> dict[str, Any]:
    action = {"order_id": order_id, "line_no": line_no, "correct_price": correct_price, "reason": reason}
    return draft(ctx, "draft_order_hold", evidence_ids, action)


if __name__ == "__main__":
    setup("exceptiondesk-tools")
    server.run(transport="streamable-http")
