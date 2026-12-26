"""The exception team as an explicit LangGraph graph.

    triage -> planner -> specialists (in parallel) -> reviewer -> draft -> approval -> apply -> confirm -> close
                                  ^---- once ----------'   '-> close (escalate, or no action needed)

LangGraph saves a checkpoint after every node, so a run continues from the last finished node after a crash. A node
starts again from its first line when it is resumed. That is why the draft, the wait and the apply step are separate
nodes, and why everything that writes is safe to repeat.

The graph knows nothing about HTTP or MCP: `Services` brings the model, the tools, the data and the ERP.
"""

from __future__ import annotations

import asyncio
import json
import operator
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Annotated, Any, Protocol, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from opentelemetry import trace

from core.chat import Budget, ChatClient, Message, Reply, ask_json
from core.gateway import evidence_ids
from core.runner import make_event
from core.screen import for_model
from core.tracing import span
from packs.supplychain import checks, prompts

SPECIALISTS = ("data_analyst", "policy_researcher", "logistics")
KINDS = tuple(checks.DRAFTS)
MAX_TOOL_TURNS = 5
MAX_TOOL_CALLS = 10  # for one specialist in one round; without it, one short-stock case made 66 data calls
WORKED_OUT = ("split_stock", "compare_rescue_options")  # sums done by code; the reviewer gets these results as they are
ESCALATE_BELOW = 0.7  # a triage answer less sure than this is asked again of the large model
MAX_REVIEWS = 2  # the first look and one more after sending work back


class Tools(Protocol):
    """The tools one agent role may use, already carrying that role's run token."""

    definitions: list[dict[str, Any]]

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


class Erp(Protocol):
    async def apply(self, approval: dict[str, Any]) -> dict[str, Any]: ...
    async def confirmation(self, action_id: str) -> dict[str, Any] | None: ...


@dataclass
class Services:
    chat: ChatClient
    tools: Callable[[dict[str, Any], str], AbstractAsyncContextManager[Tools]]  # (state, role)
    ask: Callable[[dict[str, Any]], checks.Ask]
    shown: Callable[[str], set[str]]  # run ID -> evidence IDs the gateway saw
    approval: Callable[[str], dict[str, Any] | None]
    erp: Erp
    remember: Callable[[dict[str, Any]], None]
    similar: Callable[[dict[str, Any]], list[dict[str, Any]]]
    small: str
    large: str
    budget: Budget
    models: dict[str, str] = field(default_factory=dict)  # role -> model, over the small and large defaults

    def model(self, role: str) -> str:
        return self.models.get(role) or (self.small if role == "triage" else self.large)


class State(TypedDict, total=False):
    run_id: str
    exception: dict[str, Any]
    triage: dict[str, Any]
    plan: dict[str, Any]
    round: int
    findings: Annotated[list[dict[str, Any]], operator.add]
    worked_out: Annotated[list[dict[str, Any]], operator.add]
    problems: list[str]
    proposal: dict[str, Any]
    draft: dict[str, Any]
    decision: dict[str, Any]
    applied: dict[str, Any]
    outcome: str
    tokens: Annotated[int, operator.add]
    input_tokens: Annotated[int, operator.add]
    output_tokens: Annotated[int, operator.add]
    model_calls: Annotated[int, operator.add]
    seconds: Annotated[float, operator.add]


class Desk:
    """One run's nodes. Each node returns only what it adds to the state."""

    def __init__(self, services: Services, write: Callable[[Any], None] | None = None) -> None:
        """`write` receives each event. Inside LangGraph it is the graph's own stream writer."""
        self.s, self.write = services, write

    # ---- what every node shares: events, spans, usage ----

    def node(self, name: str, work: Callable[[dict[str, Any], _Step], Any]) -> Callable[[State], Any]:
        async def node(state: State) -> dict[str, Any]:
            step = _Step(str(state["run_id"]), self.write or get_stream_writer())
            label = str(state.get("specialist") or name)
            started = time.monotonic()
            with span(f"desk.{name}", node=label, run_id=step.run_id) as s:
                sid = format(s.get_span_context().span_id, "016x")
                attempt = int(state.get("round") or 1)
                step.emit("node_started", step_id=step.id, node=label, attempt=attempt, span_id=sid)
                try:
                    out: dict[str, Any] = await work(dict(state), step)
                except Exception as exc:
                    cause = _single(exc)
                    s.record_exception(cause)
                    step.finish(label, started, sid, {"error": f"{type(cause).__name__}: {cause}"[:300]}, True)
                    raise cause from None
                step.finish(label, started, sid, {k: v for k, v in out.items() if k != "round"}, False)
            return out | step.usage | {"seconds": time.monotonic() - started}

        return node

    # ---- nodes ----

    async def triage(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        """Names the kind of case from the raw facts. The detector's rule already knows it, and its answer stands."""
        x = state["exception"]
        facts = {k: x[k] for k in ("key", "order_id", "customer_id", "facts")}

        def valid(v: dict[str, Any]) -> dict[str, Any]:
            if v.get("kind") not in KINDS:
                raise ValueError(f"kind must be one of {', '.join(KINDS)}")
            return {"kind": v["kind"], "confidence": float(v.get("confidence", 0)), "reason": str(v.get("reason", ""))}

        record = f"Event record: {json.dumps(facts)}"
        got = await self._json(step, "triage", prompts.TRIAGE, record, valid)
        # The routing rule: the small model first, and the large one only when the small one is not sure.
        unsure = got is None or got["confidence"] < ESCALATE_BELOW
        if unsure and self.s.model("triage") != self.s.large:
            got = await self._json(step, "triage_again", prompts.TRIAGE, record, valid) or got
        got = got or {"kind": None, "confidence": 0.0, "reason": "no valid reply"}
        return {"triage": got | {"severity": x["severity"], "agrees_with_rule": got["kind"] == x["kind"]}}

    async def planner(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        def valid(v: dict[str, Any]) -> dict[str, Any]:
            tasks = {t["specialist"]: str(t["task"]) for t in v["tasks"]}
            if not tasks or set(tasks) - set(SPECIALISTS):
                raise ValueError(f"specialist must be one of {', '.join(SPECIALISTS)}")
            return {"goal": str(v.get("goal", "")), "tasks": [{"specialist": s, "task": t} for s, t in tasks.items()]}

        plan = await self._json(step, "planner", prompts.PLANNER, self._case(state), valid)
        if plan is None:  # a fixed plan is better than no investigation
            work = "logistics" if state["exception"]["kind"] == "late_shipment" else "data_analyst"
            tasks = [{"specialist": s, "task": "Gather the facts for this case."} for s in (work, "policy_researcher")]
            plan = {"goal": "Fixed plan: the planner gave no valid reply.", "tasks": tasks}
        return {"plan": plan, "round": 1}

    async def specialist(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        role, turns = state["specialist"], 0
        made: set[tuple[str, str]] = set()
        worked: list[dict[str, Any]] = []
        system = prompts.SPECIALIST.format(role=role.replace("_", " "), hint=prompts.HINTS[role])
        talk: list[Message] = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"{self._case(state)}\n\nYour task: {state['task']}"},
        ]
        async with self.s.tools(state, role) as tools:
            while True:
                offered = tools.definitions if turns < MAX_TOOL_TURNS else []
                reply = await self._complete(step, role, talk, offered)
                if not reply.tool_calls or not offered:
                    break
                turns += 1
                talk.append(reply.as_message())
                for call in reply.tool_calls:
                    if (call.name, call.raw) in made:
                        out: dict[str, Any] = {"note": "You already made this call. Its result is above."}
                    elif len(made) >= MAX_TOOL_CALLS:
                        out = {"note": "No tool calls are left. Write your report from what you have."}
                    else:
                        made.add((call.name, call.raw))
                        # The trace keeps the withheld text for people; from here on only models read the result.
                        out = for_model(await step.tool(tools, call.name, call.arguments))
                        if call.name in WORKED_OUT and out.get("status") != "rejected" and not out.get("is_error"):
                            worked.append(
                                {"tool": call.name, "arguments": call.arguments, "result": out}
                                | {"evidence_ids": sorted(evidence_ids(out))}
                            )
                    body = json.dumps(out, default=str)
                    talk.append({"role": "tool", "tool_call_id": call.id, "content": body[:24_000]})
        report = _report(reply.text)
        if report is None:
            talk += [
                {"role": "assistant", "content": reply.text or "(empty)"},
                {"role": "user", "content": "Reply with only the JSON object described in your instructions."},
            ]
            report = _report((await self._complete(step, role, talk, [])).text)
        found = report or [{"text": f"{role} gave no usable report.", "evidence_ids": []}]
        shown = self.s.shown(state["run_id"])  # an ID no tool returned is dropped here, before anyone relies on it
        return {
            "findings": [
                {"by": role, "round": state["round"], "text": f["text"]}
                | {"evidence_ids": [e for e in f["evidence_ids"] if e in shown]}
                for f in found
            ],
            "worked_out": worked,
        }

    async def reviewer(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        x, turn = state["exception"], int(state["round"])

        def valid(v: dict[str, Any]) -> dict[str, Any]:
            allowed = (*checks.DRAFTS[x["kind"]], *checks.NO_DRAFT)
            if v.get("action") not in allowed:
                raise ValueError(f"action must be one of {', '.join(allowed)}")
            claims = [
                {"text": str(c["text"]), "evidence_ids": [str(e) for e in c["evidence_ids"]]} for c in v["claims"]
            ]
            keep = {k: str(v.get(k, "")) for k in ("action", "summary", "root_cause")}
            return keep | {"numbers": dict(v.get("numbers") or {}), "claims": claims}

        parts = [self._case(state), f"Findings:\n{json.dumps(state.get('findings', []))}"]
        if worked := state.get("worked_out"):
            # Straight from the tool. A specialist's retelling can lose a number or an ID.
            parts.append(
                f"Worked out by code from the data (use these numbers as they are):\n{json.dumps(worked[-3:])}"
            )
        if past := self.s.similar(x):
            parts.append(f"Past cases (hints only, never evidence):\n{json.dumps(past)}")
        if state.get("problems"):
            parts.append("Your last proposal failed these checks:\n- " + "\n- ".join(state["problems"]))
        proposal = await self._json(step, "reviewer", prompts.REVIEWER, "\n\n".join(parts), valid)
        if proposal is None:
            problems = ["The reviewer gave no valid proposal."]
        else:
            # One side remark without evidence must not sink a sound proposal, and must not reach a person as a fact.
            shown = self.s.shown(state["run_id"])
            kept, dropped = checks.split_claims(proposal["claims"], shown)
            proposal |= {"claims": kept, "dropped_claims": dropped}
            args = (x, proposal, shown, self.s.ask(state))
            problems = await asyncio.to_thread(checks.review, *args)
        if not problems:
            return {"proposal": proposal, "problems": [], "round": turn}
        if turn < MAX_REVIEWS:
            return {"proposal": proposal or {}, "problems": problems, "round": turn + 1}
        # Two failed looks: a person gets the case, with what was found and what was wrong with it.
        summary = "The team could not support a proposal, so a person should look at this case."
        return {
            "proposal": {"action": "escalate", "numbers": {}, "claims": (proposal or {}).get("claims", [])}
            | {"dropped_claims": (proposal or {}).get("dropped_claims", [])}
            | {"summary": summary, "root_cause": (proposal or {}).get("root_cause", ""), "forced": True},
            "problems": problems,
            "round": turn,
        }

    async def draft(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        """The model writes the reason and makes the call. The numbers must be the ones the reviewer checked."""
        p = state["proposal"]
        want = action_arguments(state["exception"], p)
        talk: list[Message] = [
            {"role": "system", "content": prompts.DRAFTER},
            {"role": "user", "content": json.dumps({"tool": p["action"], "arguments": want, "summary": p["summary"]})},
        ]
        async with self.s.tools(state, "drafter") as tools:
            offered = [d for d in tools.definitions if d["function"]["name"] == p["action"]]
            for _ in range(2):
                reply = await self._complete(step, "drafter", talk, offered)
                call = next(iter(reply.tool_calls), None)
                wrong = _differs(call.name, call.arguments, p["action"], want) if call else "no tool was called"
                if call and not wrong:
                    out = await step.tool(tools, call.name, call.arguments)
                    if out.get("status") == "awaiting_approval":
                        return {"draft": out}
                    wrong = str(out.get("reason"))
                talk.append({"role": "user", "content": f"That call was not made: {wrong}. Call the tool again."})
            # The checked numbers are known, so a clumsy drafter must not lose the case.
            out = await step.tool(tools, p["action"], want | {"reason": p["summary"]})
        if out.get("status") != "awaiting_approval":
            raise RuntimeError(f"the draft was refused: {out.get('reason')}")
        return {"draft": out}

    async def approval(self, state: State) -> dict[str, Any]:
        """Only waits. The value that resumes it is a wake-up call; the decision itself is read from the store."""
        interrupt({"approval_id": state["draft"]["action_id"]})
        row = self.s.approval(state["draft"]["action_id"])
        if row is None or row["status"] == "pending":
            raise RuntimeError("resumed without a recorded decision")
        return {"decision": {k: row[k] for k in ("status", "actor", "role", "reason")}}

    async def apply(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        """Plain code. The ERP client checks the approval record again and uses the action ID as idempotency key."""
        row = self.s.approval(state["draft"]["action_id"])
        if row is None:
            raise RuntimeError("no approval record")
        result = await self.s.erp.apply(row)
        ids = {"approval_id": row["approval_id"], "action_id": row["approval_id"], "action": row["action"]}
        step.emit("action_applied", **ids, result=result)
        return {"applied": result}

    async def confirm(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        action_id = state["draft"]["action_id"]
        event = await self.s.erp.confirmation(action_id)
        step.emit("action_confirmed", action_id=action_id, confirmed=event is not None, evidence=event or {})
        return {"outcome": "confirmed" if event else "applied_unconfirmed"}

    async def close(self, state: dict[str, Any], step: _Step) -> dict[str, Any]:
        rejected = (state.get("decision") or {}).get("status") == "rejected"
        action = state["proposal"]["action"]
        ends = {"escalate": "escalated", "close_no_action": "closed_no_action"}
        outcome = "rejected" if rejected else state.get("outcome") or ends[action]
        self.s.remember(state | {"outcome": outcome})
        return {"outcome": outcome}

    # ---- model calls ----

    def _case(self, state: dict[str, Any]) -> str:
        keep = ("kind", "key", "order_id", "customer_id", "contract_id", "severity", "facts", "as_of")
        return f"Case: {json.dumps({k: state['exception'].get(k) for k in keep})}"

    async def _complete(self, step: _Step, role: str, talk: list[Message], tools: list[dict[str, Any]]) -> Reply:
        model, step_id, started = self.s.model(role), uuid.uuid4().hex, time.monotonic()
        new = [_shown(m) for m in talk[-6:] if len(talk) == 2 or m["role"] != "system"][-3:]
        # The node's span, so the UI can put each step under its agent.
        sid = format(trace.get_current_span().get_span_context().span_id, "016x")
        done = {"step_id": step_id, "kind": "llm", "name": model, "span_id": sid}
        offered = [t["function"]["name"] for t in tools]
        asked = {"message_count": len(talk), "new_messages": new, "tools_offered": offered}
        step.emit("step_started", **done, input=asked)
        try:
            reply = await self.s.chat.complete(model, talk, tools, budget=self.s.budget)
        except Exception as exc:
            ms = int((time.monotonic() - started) * 1000)
            step.emit(
                "step_finished", **done, duration_ms=ms, is_error=True, output=f"{type(exc).__name__}: {exc}"[:300]
            )
            raise
        step.count(reply)
        calls = [{"name": c.name, "args": c.arguments} for c in reply.tool_calls]
        step.emit("step_finished", **done, duration_ms=reply.latency_ms, is_error=False, tokens=reply.usage,
                  output={"text": reply.text, "tool_calls": calls})  # fmt: skip
        return reply

    async def _json(
        self, step: _Step, role: str, system: str, user: str, check: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> dict[str, Any] | None:
        class Watched:  # ask_json talks to a client; this one also reports each call as a step
            complete = staticmethod(lambda model, talk, **_: self._complete(step, role, talk, []))

        talk: list[Message] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        return await ask_json(Watched(), self.s.model(role), talk, check)  # type: ignore[arg-type]

    # ---- the graph ----

    def build(self) -> StateGraph[State]:
        g: Any = StateGraph(State)  # its overloads do not accept nodes built by a function
        g.add_node("triage", self.node("triage", self.triage))
        g.add_node("planner", self.node("planner", self.planner))
        g.add_node("specialist", self.node("specialist", self.specialist), input_schema=dict)
        g.add_node("reviewer", self.node("reviewer", self.reviewer))
        g.add_node("draft", self.node("draft", self.draft))
        g.add_node("approval", self.approval)
        g.add_node("apply", self.node("apply", self.apply))
        g.add_node("confirm", self.node("confirm", self.confirm))
        g.add_node("close", self.node("close", self.close))
        g.add_edge(START, "triage")
        g.add_edge("triage", "planner")
        g.add_conditional_edges("planner", send_out, ["specialist"])
        g.add_edge("specialist", "reviewer")
        g.add_conditional_edges("reviewer", after_review, ["specialist", "reviewer", "draft", "close"])
        g.add_edge("draft", "approval")
        g.add_conditional_edges("approval", _after_decision, ["apply", "close"])
        g.add_edge("apply", "confirm")
        g.add_edge("confirm", "close")
        g.add_edge("close", END)
        return g


class _Step:
    """Events and token counts of one node."""

    def __init__(self, run_id: str, write: Callable[[Any], None]) -> None:
        self.run_id, self._write, self.id = run_id, write, uuid.uuid4().hex
        self.usage = {"tokens": 0, "input_tokens": 0, "output_tokens": 0, "model_calls": 0}

    def emit(self, event_type: str, /, **data: Any) -> None:
        self._write(make_event(event_type, self.run_id, **data))

    def count(self, reply: Reply) -> None:
        self.usage["tokens"] += reply.usage["total_tokens"]
        self.usage["input_tokens"] += reply.usage["input_tokens"]
        self.usage["output_tokens"] += reply.usage["output_tokens"]
        self.usage["model_calls"] += 1

    def finish(self, node: str, started: float, span_id: str, output: Any, is_error: bool) -> None:
        ms = int((time.monotonic() - started) * 1000)
        ids = {"step_id": self.id, "node": node, "span_id": span_id}
        self.emit("node_finished", **ids, duration_ms=ms, output=output, is_error=is_error)

    async def tool(self, tools: Tools, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        step_id, started = uuid.uuid4().hex, time.monotonic()
        sid = format(trace.get_current_span().get_span_context().span_id, "016x")
        ids = {"step_id": step_id, "kind": "tool", "name": name, "span_id": sid}
        self.emit("step_started", **ids, input=arguments or {})
        if arguments is None:
            out: dict[str, Any] = {"status": "rejected", "rail": "tool_arguments", "reason": "arguments were not JSON"}
        else:
            out = await tools.call(name, arguments)
        ms = int((time.monotonic() - started) * 1000)
        self.emit("step_finished", **ids, duration_ms=ms, is_error=bool(out.get("is_error")), output=out)
        return out


def _shown(m: Message) -> dict[str, Any]:
    """A message as the trace shows it: the same role names and call format for every agent in the app."""
    calls = [
        {"name": c["function"]["name"], "args": json.loads(c["function"]["arguments"])}
        for c in m.get("tool_calls") or []
    ]
    role = {"user": "human", "assistant": "ai"}.get(m["role"], m["role"])
    return {"role": role, "content": m.get("content") or ""} | ({"tool_calls": calls} if calls else {})


def _single(exc: Exception) -> Exception:
    """The tool connection runs in a task group, which wraps an error in ExceptionGroups. Show the error itself."""
    while isinstance(exc, ExceptionGroup) and len(exc.exceptions) == 1:
        exc = exc.exceptions[0]
    return exc


def send_out(state: State) -> list[Send]:
    """One parallel branch per specialist. On a second round each one is told what the checks found."""
    problems = state.get("problems") or []
    again = f" The first round left these problems, so look again: {' '.join(problems)}" if problems else ""
    same = {"run_id": state["run_id"], "exception": state["exception"], "round": state["round"]}
    return [
        Send("specialist", same | {"specialist": t["specialist"], "task": t["task"] + again})
        for t in state["plan"]["tasks"]
    ]


def after_review(state: State) -> list[Send] | str:
    proposal = state["proposal"]
    if state.get("problems") and not proposal.get("forced"):
        return send_out(state) if proposal else "reviewer"  # an unreadable reply needs no new investigation
    return "close" if proposal["action"] in checks.NO_DRAFT else "draft"


def _after_decision(state: State) -> str:
    return "apply" if state["decision"]["status"] == "approved" else "close"


def action_arguments(x: dict[str, Any], p: dict[str, Any]) -> dict[str, Any]:
    """The draft tool's arguments. IDs come from the case, numbers from the checked proposal."""
    n, action = p["numbers"], p["action"]
    evidence = {"evidence_ids": sorted({e for c in p["claims"] for e in c["evidence_ids"]})}
    if action == "draft_allocation_plan":
        dc, sku, week = x["key"].split("|")
        return {"dc_id": dc, "sku": sku, "week_start": week, "allocation": n["allocation"]} | evidence
    order = {"order_id": x["order_id"]}
    if action == "draft_expedite_request":
        return order | {k: n.get(k) for k in ("mode", "source_dc", "freight_cost")} | evidence
    if action == "draft_order_hold":
        return order | {k: n[k] for k in ("line_no", "correct_price")} | evidence
    if action == "draft_dispute_response":
        return order | {"payment_id": x["key"], "disputed_amount": n["disputed_amount"]} | evidence
    same = {"invoice_id": x["facts"]["invoice_id"], "sku": x["facts"]["claimed_sku"]}
    return order | same | {k: n[k] for k in ("credit_amount", "disputed_amount")} | evidence


def _differs(name: str, got: dict[str, Any] | None, action: str, want: dict[str, Any]) -> str:
    if name != action:
        return f"the tool must be {action}"
    if got is None:
        return "the arguments were not valid JSON"
    if not str(got.get("reason") or "").strip():
        return "the reason is missing"
    wrong = [k for k, v in want.items() if (sorted(got.get(k) or []) if k == "evidence_ids" else got.get(k)) != v]
    if extra := set(got) - set(want) - {"reason"}:
        return f"unknown arguments: {', '.join(sorted(extra))}"
    return f"these arguments differ from the proposal: {', '.join(wrong)}" if wrong else ""


def _report(text: str) -> list[dict[str, Any]] | None:
    from core.chat import find_json

    found = (find_json(text) or {}).get("findings")
    if not isinstance(found, list) or not found:
        return None
    return [
        {"text": str(f.get("text", "")), "evidence_ids": [str(e) for e in f.get("evidence_ids") or []]}
        for f in found
        if isinstance(f, dict)
    ] or None


__all__ = ["Desk", "Services", "State", "Tools", "action_arguments"]
