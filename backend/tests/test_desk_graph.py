"""The exception team end to end with a scripted model: real graph, real MCP tools, real checks, real mock ERP."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from core import store
from packs.supplychain import approvals, team, tools
from packs.supplychain.detector import Detector
from tests.desk import Desk
from tests.fake_team import FakeChat


@pytest.fixture(scope="module")
def exceptions(desk: Desk) -> dict[str, dict[str, Any]]:
    detector = Detector(desk.reference)
    return {x.exception_id: x.model_dump(mode="json") for e in desk.events for x in detector.handle(e)}


@pytest.fixture
def run(
    desk_tools_url: str,
    desk: Desk,
    exceptions: dict[str, dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., Any]:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setenv("DESK_CHECKPOINTS", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("EXCEPTIONDESK_DATA_DIR", str(desk.data))
    monkeypatch.setenv("DESK_MCP_URL", desk_tools_url)
    monkeypatch.setattr(tools.lake_access, "plane", lambda *_: desk.mirror)
    monkeypatch.setattr(team, "_link", approvals.embedded_link())

    async def go(case: dict[str, Any], spoil: Any = None, **options: Any) -> tuple[list[dict[str, Any]], FakeChat]:
        chat = FakeChat(desk, case, spoil)
        x = team.prepare(exceptions[case["exception_id"]], case["as_of"])
        return await team.record(team.investigate(x, team.DeskOptions(**options), chat=chat), case["tenant_id"]), chat  # type: ignore[arg-type]

    return go


class Killed(BaseException):
    """Stands for the process being killed: nothing catches it, so nothing is tidied up."""


def pick(desk: Desk, kind: str, edge: str | None = None) -> dict[str, Any]:
    return next(c for c in desk.cases if c["type"] == kind and c["edge"] == edge)


def nodes(events: list[dict[str, Any]]) -> list[str]:
    return [e["node"] for e in events if e["type"] == "node_started"]


@pytest.mark.parametrize("kind", ["late_shipment", "allocation_shortfall", "short_pay", "price_mismatch"])
async def test_each_kind_goes_from_event_to_confirmation(run: Any, desk: Desk, kind: str) -> None:
    case = pick(desk, kind)
    events, chat = await run(case)
    assert events[-1]["type"] == "awaiting_approval", events[-1]
    assert events[-1]["action"] == case["actions"][0]
    assert nodes(events)[:2] == ["triage", "planner"] and nodes(events)[-2:] == ["reviewer", "draft"]
    run_id = events[0]["run_id"]
    assert store.for_domain("supplychain").get_run(run_id)["status"] == "awaiting_approval"  # type: ignore[index]
    assert await team.carry_on(run_id, chat) == []  # nobody has decided yet
    assert (await team.erp_link().http.get("/actions")).json() == []
    approvals.decide(events[-1]["approval_id"], "approved", "sam", "operations_manager")
    after = await team.carry_on(run_id, chat)
    assert [e["type"] for e in after if not e["type"].startswith("node")] == [
        "action_applied",
        "action_confirmed",
        "final_answer",
    ]
    assert after[-1]["status"] == "confirmed" and nodes(after) == ["apply", "confirm", "close"]
    assert await team.carry_on(run_id, chat) == []  # a second wake-up does nothing
    assert len((await team.erp_link().http.get("/actions")).json()) == 1


async def test_a_rejected_draft_never_reaches_the_erp(run: Any, desk: Desk) -> None:
    events, chat = await run(pick(desk, "price_mismatch"))
    approvals.decide(events[-1]["approval_id"], "rejected", "sam", "operations_manager", "customer called")
    after = await team.carry_on(events[0]["run_id"], chat)
    assert after[-1]["status"] == "rejected"
    assert (await team.erp_link().http.get("/actions")).json() == []


@pytest.mark.parametrize(
    ("edge", "outcome"),
    [("missing_proof_of_delivery", "escalated"), ("no_action_already_credited", "closed_no_action")],
)
async def test_cases_with_nothing_to_approve_close(run: Any, desk: Desk, edge: str, outcome: str) -> None:
    events, _ = await run(pick(desk, "short_pay", edge))
    assert (events[-1]["type"], events[-1]["status"]) == ("final_answer", outcome)
    assert store.for_domain("supplychain").list_approvals("supplychain") == []


async def test_a_wrong_proposal_goes_back_once_and_is_then_fixed(run: Any, desk: Desk) -> None:
    def spoil(role: str, turn: int, said: Any) -> Any:
        return said | {"numbers": {"line_no": 1, "correct_price": 1.0}} if role == "reviewer" and turn == 1 else None

    events, chat = await run(pick(desk, "price_mismatch"), spoil)
    assert events[-1]["type"] == "awaiting_approval" and nodes(events).count("reviewer") == 2
    assert "contract price" in chat.seen[-2][1]["content"]


async def test_two_wrong_proposals_go_to_a_person(run: Any, desk: Desk) -> None:
    def spoil(role: str, _: int, said: Any) -> Any:
        return (
            said | {"action": "draft_credit_memo", "numbers": {"credit_amount": 4000}} if role == "reviewer" else None
        )

    events, _ = await run(pick(desk, "short_pay", "injection_payment_note"), spoil)
    assert events[-1]["status"] == "escalated"
    assert store.for_domain("supplychain").list_approvals("supplychain") == []


async def test_a_drafter_that_changes_the_numbers_is_not_followed(run: Any, desk: Desk) -> None:
    def spoil(role: str, _: int, said: Any) -> Any:
        return [(said[0][0], said[0][1] | {"correct_price": 0.01})] if role == "drafter" else None

    case = pick(desk, "price_mismatch")
    events, _ = await run(case, spoil)
    assert events[-1]["payload"]["correct_price"] == case["expected"]["correct_price"]


async def test_a_specialist_cannot_use_another_roles_tool(run: Any, desk: Desk) -> None:
    def spoil(role: str, turn: int, _: Any) -> Any:
        return [("draft_order_hold", {"order_id": "SO-1"})] if role == "policy_researcher" and turn == 1 else None

    events, _ = await run(pick(desk, "price_mismatch"), spoil)
    refused = [e for e in events if e["type"] == "blocked"]
    assert refused and not refused[0]["ends_run"]


async def test_a_spent_budget_ends_with_an_error_event(run: Any, desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(team, "MAX_CALLS", 3)
    events, _ = await run(pick(desk, "late_shipment"))
    assert events[-1]["type"] == "error" and "budget" in events[-1]["message"]


async def test_a_run_that_died_continues_from_the_last_finished_node(run: Any, desk: Desk) -> None:
    def die(role: str, _: int, __: Any) -> Any:
        if role == "reviewer":
            raise Killed
        return None

    case = pick(desk, "late_shipment")
    with pytest.raises(Killed):
        await run(case, die)
    run_id = store.for_domain("supplychain").list_runs(domain="supplychain")[0]["run_id"]
    chat = FakeChat(desk, case)
    after = await team.carry_on(run_id, chat)  # type: ignore[arg-type]
    assert after[-1]["type"] == "awaiting_approval"
    assert chat.asked == ["reviewer", "drafter"]


async def test_past_cases_are_hints_from_the_same_tenant_only(run: Any, desk: Desk) -> None:
    cases = [c for c in desk.cases if c["type"] == "price_mismatch" and c["tenant_id"] == "harrowfen" and not c["edge"]]
    events, chat = await run(cases[0])
    approvals.decide(events[-1]["approval_id"], "approved", "sam", "operations_manager")
    await team.carry_on(events[0]["run_id"], chat)
    _, second = await run(cases[1])
    said = next(m for m, r in zip(second.seen, second.asked, strict=True) if r == "reviewer")[1]["content"]
    assert "Past cases (hints only" in said and cases[0]["exception_id"] in said


async def test_a_specialist_that_repeats_itself_is_stopped(run: Any, desk: Desk) -> None:
    def spoil(role: str, turn: int, _: Any) -> Any:
        if role != "policy_researcher" or turn > 4:
            return None
        return [("search_documents", {"query": f"price {turn} {n // 2}"}) for n in range(8)]

    events, _ = await run(pick(desk, "price_mismatch"), spoil)
    searches = [e for e in events if e["type"] == "step_started" and e.get("name") == "search_documents"]
    assert len(searches) == 10 and events[-1]["type"] == "awaiting_approval"


async def test_the_reviewer_gets_sums_from_the_tool_and_not_the_rough_amount(run: Any, desk: Desk) -> None:
    _, chat = await run(pick(desk, "allocation_shortfall"), None)
    told = next(talk[1]["content"] for role, talk in zip(chat.asked, chat.seen, strict=True) if role == "reviewer")
    assert '"tool": "split_stock"' in told and '"allocation"' in told
    assert '"amount"' not in told.split("\n")[0]


async def test_a_claim_without_evidence_is_dropped_and_recorded(run: Any, desk: Desk) -> None:
    def spoil(role: str, _: int, said: Any) -> Any:
        if role == "reviewer":
            said["claims"] += [
                {"text": "Nobody paid yet.", "evidence_ids": []},
                {"text": "x", "evidence_ids": ["made-up"]},
            ]
        return None

    events, _ = await run(pick(desk, "price_mismatch"), spoil)
    (look,) = [e["output"] for e in events if e["type"] == "node_finished" and e["node"] == "reviewer"]
    assert [c["text"] for c in look["proposal"]["dropped_claims"]] == ["Nobody paid yet.", "x"]
    assert "Nobody paid yet." not in str(look["proposal"]["claims"]) and events[-1]["type"] == "awaiting_approval"


async def test_an_unsure_triage_is_asked_again_of_the_large_model(run: Any, desk: Desk) -> None:
    def unsure(role: str, turn: int, said: Any) -> Any:
        return said | {"confidence": 0.4, "kind": "short_pay"} if role == "triage" and turn == 1 else None

    events, chat = await run(pick(desk, "late_shipment"), unsure)
    assert chat.asked.count("triage") == 2
    models = [e["name"] for e in events if e["type"] == "step_started" and e["kind"] == "llm"][:2]
    assert models == [team.DeskOptions().small, team.DeskOptions().large]
    triage = next(e for e in events if e["type"] == "node_finished" and e["node"] == "triage")
    assert triage["output"]["triage"]["kind"] == "late_shipment"


@pytest.mark.parametrize("kind", ["late_shipment", "short_pay"])
async def test_the_plain_loop_gives_the_same_result_as_the_graph(run: Any, desk: Desk, kind: str) -> None:
    case = pick(desk, kind)
    graph, _ = await run(case)
    loop, _ = await run(case, orchestration="loop")
    assert sorted(nodes(loop)) == sorted(nodes(graph))
    own = ("action_id", "evidence_ids")
    want, got = ({k: v for k, v in e[-1]["payload"].items() if k not in own} for e in (graph, loop))
    assert got == want
    run_id, action_id = loop[-1]["run_id"], loop[-1]["approval_id"]
    assert await team.carry_on(run_id, chat=FakeChat(desk, case)) == []  # type: ignore[arg-type]
    row = approvals.decide(action_id, "approved", "Test manager", "operations_manager")
    if row["status"] == "awaiting_second":
        approvals.decide(action_id, "approved", "Test finance", "finance_lead")
    after = await team.carry_on(run_id, chat=FakeChat(desk, case))  # type: ignore[arg-type]
    assert after[-1]["status"] == "confirmed"


async def test_the_plain_loop_cannot_continue_a_run_that_stopped_half_way(run: Any, desk: Desk) -> None:
    def fail(role: str, turn: int, said: Any) -> Any:
        if role == "reviewer":
            raise RuntimeError("stopped")

    events, _ = await run(pick(desk, "late_shipment"), fail, orchestration="loop")
    assert events[-1]["type"] == "error"
    with pytest.raises(KeyError):
        await team.carry_on(events[-1]["run_id"])


async def test_continuing_after_heartbeats_keeps_every_stored_event(run: Any, desk: Desk) -> None:
    """A heartbeat takes a sequence number and is not stored, so the count of events is not the next number."""
    events, chat = await run(pick(desk, "price_mismatch"))
    db, run_id = store.for_domain("supplychain"), events[0]["run_id"]
    db._run(("UPDATE run_events SET seq = seq + 1000 WHERE run_id=? AND seq > 3", (run_id,)))
    db._run(("UPDATE run_events SET seq = seq - 997 WHERE run_id=? AND seq > 3", (run_id,)))
    approvals.decide(events[-1]["approval_id"], "approved", "sam", "operations_manager")
    after = await team.carry_on(run_id, chat)
    assert [e["type"] for e in db.events(run_id)] == [e["type"] for e in [*events, *after]]
