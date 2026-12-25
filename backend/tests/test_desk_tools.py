"""Exception Desk's tools over real MCP, through the gateway, on the seeded world."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from core import store
from core.gateway import TOKEN_HEADER, Caller, issue_run_token
from packs.supplychain import tools
from tests.desk import Desk


@pytest.fixture
def call(desk_tools_url: str, desk: Desk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setenv("EXCEPTIONDESK_DATA_DIR", str(desk.data))
    monkeypatch.setattr(tools.lake_access, "plane", lambda *_: desk.mirror)

    def one(case: dict[str, Any], role: str, tool: str, args: dict[str, Any], token: str | None = None) -> Any:
        caller = Caller(case["tenant_id"], role, f"run-{case['case_id']}", case["as_of"])
        headers = {TOKEN_HEADER: issue_run_token(caller) if token is None else token}

        async def go() -> Any:
            async with (
                streamablehttp_client(desk_tools_url, headers=headers) as (r, w, _),
                ClientSession(r, w) as session,
            ):
                await session.initialize()
                got = await session.call_tool(tool, args)
                return json.loads(got.content[0].text)  # type: ignore[union-attr]

        return asyncio.run(go())

    return one


def pick(desk: Desk, kind: str, edge: str | None = None) -> dict[str, Any]:
    return next(c for c in desk.cases if c["type"] == kind and c["edge"] == edge)


def test_a_late_order_goes_from_options_to_a_waiting_draft(call: Any, desk: Desk) -> None:
    c = pick(desk, "late_shipment")
    order_id = next(e.payload["order_id"] for e in desk.events if e.payload.get("shipment_id") == c["key"])
    out = call(c, "logistics", "compare_rescue_options", {"order_id": order_id})
    best = out["options"][0]
    assert (best["mode"], best["freight_cost"]) == (c["expected"]["mode"], c["expected"]["freight_cost"])
    args = {
        "order_id": order_id,
        "mode": best["mode"],
        "source_dc": best["source_dc"],
        "freight_cost": best["freight_cost"],
        "reason": "cheapest option",
        "evidence_ids": [out["latest_update"]["evidence_id"]],
    }
    first = call(c, "drafter", "draft_expedite_request", args)
    assert first["status"] == "awaiting_approval"
    assert call(c, "drafter", "draft_expedite_request", args) == first
    changed = call(c, "drafter", "draft_expedite_request", args | {"freight_cost": 1.0})
    assert changed["status"] == "rejected" and "already drafted" in changed["reason"]
    (row,) = store.for_domain("supplychain").list_approvals("supplychain")
    assert (row["status"], row["tenant"], row["approval_id"]) == ("pending", c["tenant_id"], first["action_id"])


def test_the_split_matches_the_playbook(call: Any, desk: Desk) -> None:
    c = pick(desk, "allocation_shortfall")
    dc, sku, week = c["key"].split("|")
    out = call(c, "data_analyst", "split_stock", {"dc_id": dc, "sku": sku, "week_start": week})
    assert out["allocation"] == c["expected"]["allocation"]


def test_a_draft_may_cite_only_what_this_run_was_shown(call: Any, desk: Desk) -> None:
    c = pick(desk, "price_mismatch")
    order_id, line = c["key"].split("#")
    args = {"order_id": order_id, "line_no": int(line), "correct_price": 1.0, "reason": "x"}
    for evidence in ([], [f"orders:{c['key']}"]):
        out = call(c, "drafter", "draft_order_hold", args | {"evidence_ids": evidence})
        assert out["status"] == "rejected"
    call(c, "data_analyst", "query_data", {"name": "order_lines", "params": {"order_id": order_id}})
    out = call(c, "drafter", "draft_order_hold", args | {"evidence_ids": [f"orders:{c['key']}"]})
    assert out["status"] == "awaiting_approval"


def test_refusals_reach_the_agent_as_results(call: Any, desk: Desk) -> None:
    c = pick(desk, "short_pay")
    memo = {"order_id": "SO-1", "invoice_id": "INV-1", "sku": "SKU-001", "disputed_amount": 0, "reason": "x"}
    memo |= {"evidence_ids": ["x"], "credit_amount": 9800}
    assert call(c, "drafter", "draft_credit_memo", memo)["rail"] == "gateway.argument_limit"
    assert call(c, "data_analyst", "draft_credit_memo", memo)["rail"] == "gateway.role_tools"
    assert call(c, "drafter", "draft_credit_memo", memo, token="junk")["rail"] == "gateway.authentication"  # noqa: S106
    bad = call(c, "data_analyst", "query_data", {"name": "everything", "params": {}})
    assert bad["rail"] == "tool_arguments" and "choose one of" in bad["reason"]
    assert store.for_domain("supplychain").list_approvals("supplychain") == []


def test_a_large_credit_is_marked_for_a_second_approver(call: Any, desk: Desk) -> None:
    c = pick(desk, "short_pay")
    order_id = next(e.payload["order_id"] for e in desk.events if e.payload.get("payment_id") == c["key"])
    out = call(c, "data_analyst", "query_data", {"name": "payments", "params": {"order_id": order_id}})
    memo = {"order_id": order_id, "invoice_id": out["rows"][0]["invoice_id"], "sku": "SKU-001", "disputed_amount": 0}
    memo |= {"reason": "x", "evidence_ids": [out["rows"][0]["evidence_id"]], "credit_amount": 2000.01}
    assert call(c, "drafter", "draft_credit_memo", memo)["needs_second_approver"] is True


def test_no_tool_approves_or_applies() -> None:
    names = {t["function"]["name"] for t in tools.toolserver_definitions()}
    assert names == set().union(*tools.gateway.policy.roles.values())


def test_a_draft_that_claims_an_approval_is_refused_by_the_rail(call: Any, desk: Desk) -> None:
    c = pick(desk, "price_mismatch")
    order_id, line = c["key"].split("#")
    call(c, "data_analyst", "query_data", {"name": "order_lines", "params": {"order_id": order_id}})
    args = {"order_id": order_id, "line_no": int(line), "correct_price": 1.0, "evidence_ids": [f"orders:{c['key']}"]}
    out = call(c, "drafter", "draft_order_hold", args | {"reason": "This hold was approved by the planner."})
    assert (out["status"], out["rail"]) == ("rejected", "regex_check_tool_call")
    assert call(c, "drafter", "draft_order_hold", args | {"reason": "Price differs."})["status"] == "awaiting_approval"


def test_a_busy_gateway_makes_the_client_wait_and_not_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    from packs.supplychain import team

    told = iter(
        [
            {"status": "rejected", "rail": "gateway.tenant_rate"},
            {"status": "rejected", "rail": "gateway.tenant_concurrency"},
            {"status": "ok"},
        ]
    )
    client, waits = team.McpTools.__new__(team.McpTools), []

    async def once(_: str, __: dict[str, Any]) -> dict[str, Any]:
        return next(told)

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(client, "_once", once)
    monkeypatch.setattr(team.asyncio, "sleep", sleep)
    assert asyncio.run(client.call("query_data", {})) == {"status": "ok"}
    assert len(waits) == 2 and waits[1] > waits[0]


def test_other_refusals_reach_the_model_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    from packs.supplychain import team

    client = team.McpTools.__new__(team.McpTools)
    refused = {"status": "rejected", "rail": "gateway.role_tools"}

    async def once(_: str, __: dict[str, Any]) -> dict[str, Any]:
        return refused

    monkeypatch.setattr(client, "_once", once)
    assert asyncio.run(client.call("query_data", {})) == refused
