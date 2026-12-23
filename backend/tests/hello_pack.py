"""The smallest useful domain, in tests only: one read tool, one two-node agent, a rule rail and a route.

If this stops loading, the pack interface has grown a FieldOps assumption.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from core.pack import Pack, ToolSpec
from core.rails import Decision
from core.runner import AgentResult, Event, RunPlan, RunState, make_event, run
from core.serving import stream_run


def look_up_name(greeting_id: str) -> dict[str, Any]:
    return {"greeting_id": greeting_id, "name": {"G-1": "Ada"}.get(greeting_id)}


class HelloSession:
    def __init__(self, ask_first: bool) -> None:
        self.ask_first, self.text, self.closed = ask_first, "", False

    async def events(self, state: RunState) -> AsyncIterator[Event]:
        found = look_up_name(state.question)
        yield make_event("node_started", state.run_id, step_id="n1", node="look_up")
        state.tools_called.append("look_up_name")
        state.tool_outputs.append({"tool": "look_up_name", "output": found})
        yield make_event("node_finished", state.run_id, step_id="n1", node="look_up", duration_ms=1, output=found)
        if self.ask_first:
            yield make_event(
                "awaiting_approval", state.run_id, approval_id="AP-1", action="greet", payload=found, roles=["greeter"]
            )
            return
        self.text = f"Hello, {found['name'] or 'Bob'}"

    async def result(self) -> AgentResult:
        return AgentResult(self.text, "succeeded")

    async def aclose(self) -> None:
        self.closed = True


def _name_was_found(text: str, state: RunState) -> tuple[str, Decision]:
    """Evidence check: the greeting may only use a name the tool returned."""
    names = [o["output"]["name"] for o in state.tool_outputs]
    ok = any(n and n in text for n in names)
    return "name_check", Decision("output", "allow" if ok else "block", None if ok else "name_check", "unknown name")


def say_hello(greeting_id: str, ask_first: bool = False, run_id: str | None = None) -> AsyncIterator[Event]:
    plan = RunPlan(
        rails=None,
        session=lambda: HelloSession(ask_first),
        options={"ask_first": ask_first},
        evidence_check=_name_was_found,
        final_fields=lambda text, state: {"citations": [o["output"]["greeting_id"] for o in state.tool_outputs]},
    )
    return run(greeting_id, plan, run_id)


def _router() -> Any:
    from fastapi import APIRouter

    router = APIRouter()

    @router.post("/greet/{greeting_id}")
    def greet(greeting_id: str, ask_first: bool = False) -> Any:
        return stream_run("hello", "greet", greeting_id, say_hello(greeting_id, ask_first))

    return router


HELLO = Pack(
    id="hello",
    title="Hello",
    roles=("guest", "greeter"),
    default_role="guest",
    approver_roles=("greeter",),
    tools=(ToolSpec("look_up_name", look_up_name, "read"),),
    agents={"hello": say_hello},
    router=_router,
)
