"""Runs the exception team: builds its services, streams a run, and carries on after a person has decided."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import random
import time
import weakref
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from core import runner, store
from core.chat import Budget, ChatClient
from core.gateway import TOKEN_HEADER, Caller, issue_run_token
from core.models import CHAT_MODEL, CHAT_MODEL_FAST, endpoints, key_variable
from core.paths import ARTIFACTS
from core.runner import AgentResult, Event, RunPlan, RunState, make_event
from core.toolserver import definitions
from core.tracing import inject_headers, run_id_var, span
from packs.supplychain import approvals, lake_access, loop, memory, tools
from packs.supplychain.graph import Desk, Services, State
from packs.supplychain.rails import rails
from packs.supplychain.tools import DOMAIN

MAX_CALLS = int(os.environ.get("DESK_MAX_MODEL_CALLS", "40"))
MAX_TOKENS = int(os.environ.get("DESK_MAX_TOKENS", "250000"))
BUSY = ("gateway.tenant_rate", "gateway.tenant_concurrency")
BUSY_SECONDS = 60.0
MAX_SECONDS = float(os.environ.get("DESK_MAX_SECONDS", "280"))
# Hosted models a run may use. All answered a tool-call probe on 2026-12-22 (docs/STACK_NOTES.md).
ALLOWED_MODELS = {
    CHAT_MODEL,
    CHAT_MODEL_FAST,
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    "poolside/laguna-xs-2.1",
    "qwen/qwen4-35b-a3b",
}
TOTALS = ("input_tokens", "output_tokens", "tokens", "model_calls", "seconds")


@dataclass(frozen=True)
class DeskOptions:
    small: str = CHAT_MODEL_FAST
    large: str = CHAT_MODEL
    models: dict[str, str] = field(default_factory=dict)
    memory: bool = True
    guardrails: bool = True
    rails_off: tuple[str, ...] = ()
    data_plane: str = ""  # "" is the deployment's default
    endpoint: str = "hosted"
    orchestration: str = "langgraph"  # or "loop" or "fabric": the other two variants of the bake-off

    def __post_init__(self) -> None:
        rails.validate_off(self.rails_off)
        if unknown := {self.small, self.large, *self.models.values()} - ALLOWED_MODELS:
            raise ValueError(f"unknown models: {', '.join(sorted(unknown))}")
        if self.data_plane and self.data_plane not in lake_access.offered():
            raise ValueError(f"the data plane {self.data_plane} is not set up here")
        if self.orchestration not in SESSIONS:
            raise ValueError(f"unknown orchestration: {self.orchestration}")
        if self.endpoint not in endpoints():
            raise ValueError(f"unknown endpoint: {self.endpoint}")

    def client(self) -> ChatClient:
        return ChatClient(endpoints()[self.endpoint], key_variable(self.endpoint))


def checkpoint_path() -> Path:
    return Path(os.environ.get("DESK_CHECKPOINTS", ARTIFACTS / "desk" / "checkpoints.sqlite"))


_savers: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Future[Any]] = weakref.WeakKeyDictionary()


async def _postgres_saver(url: str) -> Any:
    """One pooled saver for each event loop, with its tables made once even when several processes start together."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool

    loop = asyncio.get_running_loop()
    if loop in _savers:
        return await asyncio.shield(_savers[loop])
    ready = _savers[loop] = loop.create_future()
    try:
        # autocommit and dict_row are what the saver requires of a connection it did not make itself.
        kwargs: dict[str, Any] = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
        pool: Any = AsyncConnectionPool(url, min_size=1, max_size=8, kwargs=kwargs, open=False)
        await pool.open()
        saver = AsyncPostgresSaver(pool)
        async with pool.connection() as con:
            await con.execute("SELECT pg_advisory_lock(712034)")
            try:
                await saver.setup()
            finally:
                await con.execute("SELECT pg_advisory_unlock(712034)")
    except BaseException as exc:
        del _savers[loop]
        ready.set_exception(exc)
        ready.exception()  # seen here, so a lone failure is not reported twice
        raise
    ready.set_result(saver)
    return saver


@asynccontextmanager
async def checkpointer() -> AsyncIterator[Any]:
    """Where the graph saves its state after every step: Postgres when DESK_CHECKPOINT_URL is set, else a file."""
    if url := os.environ.get("DESK_CHECKPOINT_URL"):
        yield await _postgres_saver(url)
        return
    path = checkpoint_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
        yield saver


class McpTools:
    """One role's connection to the tool server. The token in its header says who is calling."""

    def __init__(self, session: ClientSession, allowed: frozenset[str]) -> None:
        self.session = session
        self.definitions = [d for d in definitions(tools.server) if d["function"]["name"] in allowed]

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """A busy gateway is this client's problem, not the model's: wait and ask again, for at most a minute."""
        until, pause = time.monotonic() + BUSY_SECONDS, 0.5
        while True:
            out = await self._once(name, arguments)
            if out.get("rail") not in BUSY or time.monotonic() + pause > until:
                return out
            await asyncio.sleep(pause * random.uniform(0.7, 1.3))  # noqa: S311 - spreads retries, not a secret
            pause = min(pause * 2, 5.0)

    async def _once(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        got = await self.session.call_tool(name, arguments)
        text = "".join(getattr(c, "text", "") for c in got.content)
        if got.isError:  # arguments that do not fit the tool's schema end up here
            return {"status": "rejected", "rail": "tool_arguments", "reason": text[:500], "is_error": True}
        return dict(json.loads(text))


def tool_call_target(options: DeskOptions, state: dict[str, Any], role: str) -> tuple[str, dict[str, str]]:
    """The tool server's address, and the headers that say who is calling and how the run is set up."""
    x = state["exception"]
    token = issue_run_token(Caller(x["tenant_id"], role, state["run_id"], x["as_of"]))
    url = os.environ.get("DESK_MCP_URL", "http://127.0.0.1:8767/mcp")
    headers = {TOKEN_HEADER: token, "x-fieldops-run-id": state["run_id"], **inject_headers()}
    headers["x-fieldops-guardrails"] = "on" if options.guardrails else "off"
    headers["x-fieldops-rails-off"] = ",".join(options.rails_off)
    headers[tools.PLANE_HEADER] = options.data_plane
    return url, headers


@asynccontextmanager
async def mcp_tools(options: DeskOptions, state: dict[str, Any], role: str) -> AsyncIterator[McpTools]:
    url, headers = tool_call_target(options, state, role)
    async with streamablehttp_client(url, headers=headers) as (r, w, _), ClientSession(r, w) as session:
        await session.initialize()
        yield McpTools(session, tools.gateway.policy.roles[role])


def asker(state: dict[str, Any], data_plane: str = "") -> Callable[..., list[dict[str, Any]]]:
    x = state["exception"]
    at = datetime.fromisoformat(x["as_of"])

    def ask(name: str, **params: Any) -> list[dict[str, Any]]:
        return lake_access.plane(data_plane).query(name, params, x["tenant_id"], at).rows

    return ask


_link: approvals.ErpLink | None = None


def erp_link() -> approvals.ErpLink:
    global _link
    _link = _link or approvals.link_from_env()
    return _link


def services(options: DeskOptions, chat: ChatClient, used: dict[str, Any] | None = None) -> Services:
    used = used or {}
    budget = Budget(MAX_CALLS, MAX_TOKENS, MAX_SECONDS, int(used.get("model_calls", 0)), int(used.get("tokens", 0)))
    return Services(
        chat=chat,
        tools=partial(mcp_tools, options),
        ask=partial(asker, data_plane=options.data_plane),
        shown=lambda run_id: store.for_domain(DOMAIN).evidence(run_id),
        approval=approvals.standing,
        erp=erp_link(),
        remember=memory.remember if options.memory else lambda _: None,
        similar=memory.similar if options.memory else lambda _: [],
        small=options.small,
        large=options.large,
        models=options.models,
        budget=budget,
    )


def prepare(exception: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
    """The case as the team gets it: the detected exception, the time it is worked at, and the customer's contract."""
    # One spelling of the time, so the same case always makes the same prompts.
    at = datetime.fromisoformat(str(as_of or exception["detected_at"])).isoformat()
    x = exception | {"as_of": at}
    if x.get("customer_id"):
        terms = asker({"exception": x})("contract_terms", customer_id=x["customer_id"])
        x["contract_id"] = terms[0]["contract_id"] if terms else None
    return x


def waiting_for(run_id: str, row: dict[str, Any]) -> Event:
    ids = {"approval_id": row["approval_id"], "action": row["action"], "roles": row["roles"]}
    return make_event("awaiting_approval", run_id, **ids, payload=row["payload"])


class GraphSession:
    """The graph as core.runner sees it. `start` is the first input, a resume command, or None after a crash."""

    def __init__(self, start: Any, options: DeskOptions, chat: ChatClient | None = None) -> None:
        self.start, self.options, self.chat = start, options, chat or options.client()
        self.values: dict[str, Any] = {}

    async def events(self, state: RunState) -> AsyncIterator[Event]:
        config: Any = {"configurable": {"thread_id": state.run_id}, "recursion_limit": 40}
        async with checkpointer() as saver:
            used = {}
            if not isinstance(self.start, dict):
                used = (await saver.aget_tuple(config)).checkpoint["channel_values"]
            graph = Desk(services(self.options, self.chat, used)).build().compile(checkpointer=saver)
            # "sync" writes each checkpoint before the next node starts, so a crash never repeats a finished node.
            async for ev in graph.astream(self.start, config, stream_mode="custom", durability="sync"):
                if ev["type"] == "step_started" and ev["kind"] == "tool":
                    state.tools_called.append(ev["name"])
                yield ev
            now = await graph.aget_state(config)
            self.values = now.values
        if now.next:
            row = approvals.standing(self.values["draft"]["action_id"])
            assert row is not None
            yield waiting_for(state.run_id, row)

    async def result(self) -> AgentResult:
        v = self.values
        usage = {k: v.get(k, 0) for k in TOTALS}
        return AgentResult(v["proposal"]["summary"], v["outcome"], usage)

    async def aclose(self) -> None:
        await self.chat.aclose()


class LoopSession(GraphSession):
    """The plain loop (loop.py) and the Fabric agent (harness.py), which share how they wait and finish."""

    def _saved(self, run_id: str) -> Path:
        return checkpoint_path().parent / "loop" / f"{run_id}.json"

    async def events(self, state: RunState) -> AsyncIterator[Event]:
        queue: asyncio.Queue[Event | None] = asyncio.Queue()
        path, fresh = self._saved(state.run_id), isinstance(self.start, dict)
        self.values = dict(self.start) if fresh else json.loads(path.read_text())
        desk = Desk(services(self.options, self.chat, self.values), queue.put_nowait)
        work = self._propose(desk, state) if fresh else loop.finish(desk, self.values)
        async for ev in loop.stream(work, queue):
            if ev["type"] == "step_started" and ev["kind"] == "tool":
                state.tools_called.append(ev["name"])
            yield ev
        if fresh and "draft" in self.values:
            loop.save(path, self.values)
            row = approvals.standing(self.values["draft"]["action_id"])
            assert row is not None
            yield waiting_for(state.run_id, row)

    async def _propose(self, desk: Desk, state: RunState) -> None:
        await loop.propose(desk, self.values)


class FabricSession(LoopSession):
    async def _propose(self, desk: Desk, state: RunState) -> None:
        from packs.supplychain import harness  # Fabric is slow to import, and only this variant needs it

        def configure(values: dict[str, Any]) -> Any:
            url, headers = tool_call_target(self.options, values, "solo")
            endpoint = self.options.endpoint
            return harness.config(self.options.large, endpoints()[endpoint], key_variable(endpoint), url, headers)

        solo = harness.Solo(desk, configure)
        try:
            await solo.propose(self.values)
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(solo.stop(), runner.CLEANUP_TIMEOUT_SECONDS)


SESSIONS: dict[str, type[GraphSession]] = {"langgraph": GraphSession, "loop": LoopSession, "fabric": FabricSession}


def _plan(session: GraphSession, x: dict[str, Any]) -> RunPlan:
    def fields(_: str, __: RunState) -> dict[str, Any]:
        claims = session.values["proposal"].get("claims") or []
        return {"citations": sorted({e for c in claims for e in c["evidence_ids"]})}

    shown = asdict(session.options) | {"exception_id": x["exception_id"], "as_of": x["as_of"]}
    return RunPlan(
        rails=None,
        session=lambda: session,
        options=shown,
        app_written=True,
        final_fields=fields,
        span_attributes={"domain": DOMAIN, "tenant_id": x["tenant_id"], "exception_id": x["exception_id"]},
    )


def question(x: dict[str, Any]) -> str:
    return f"{x['kind'].replace('_', ' ').capitalize()}: {x['key']}"


def investigate(
    x: dict[str, Any], options: DeskOptions | None = None, run_id: str | None = None, chat: ChatClient | None = None
) -> AsyncIterator[Event]:
    """Work one case, from triage to a draft that waits for a person (or to a close with nothing to approve)."""
    run_id = run_id or runner.new_run_id()
    first: State = {"run_id": run_id, "exception": x}
    options = options or DeskOptions()
    session = SESSIONS[options.orchestration](first, options, chat)
    return runner.run(question(x), _plan(session, x), run_id)


async def _saved_state(run_id: str, options: DeskOptions) -> dict[str, Any]:
    if options.orchestration != "langgraph":
        path = checkpoint_path().parent / "loop" / f"{run_id}.json"
        if not path.exists():  # it stopped before it had a draft, and these variants save nothing before that
            raise KeyError(run_id)
        return dict(json.loads(path.read_text()))
    async with checkpointer() as saver:
        saved = await saver.aget_tuple({"configurable": {"thread_id": run_id}})
    if saved is None:
        raise KeyError(run_id)
    return dict(saved.checkpoint["channel_values"])


async def carry_on(run_id: str, chat: ChatClient | None = None) -> list[Event]:
    """Continue a stored run: after a person's decision, or after the process stopped half way through."""
    db = store.for_domain(DOMAIN)
    stored = db.get_run(run_id)
    if stored is None:
        raise KeyError(run_id)
    chosen = {k: v for k, v in (stored["options"] or {}).items() if k in DeskOptions.__dataclass_fields__}
    options = DeskOptions(**chosen)
    values = await _saved_state(run_id, options)
    if values.get("outcome") and stored["status"] == "succeeded":
        return []
    draft = values.get("draft")
    row = approvals.standing(draft["action_id"]) if draft else None
    if row is not None and "decision" not in values and row["status"] not in ("approved", "rejected"):
        if stored["status"] == "awaiting_approval":
            return []  # still waiting for a person
        # The process stopped after the draft was parked and before the run said so.
        ev = waiting_for(run_id, row)
        db.record(db.next_seq(run_id), ev, "investigate", DOMAIN, values["exception"]["tenant_id"])
        return [ev]
    waiting = row is not None and "decision" not in values
    session = SESSIONS[options.orchestration](Command(resume=True) if waiting else None, options, chat)
    seq, started = db.next_seq(run_id), time.monotonic()
    out: list[Event] = []
    run_id_var.set(run_id)
    x = values["exception"]
    with span("agent.resume", run_id=run_id, domain=DOMAIN, tenant_id=x["tenant_id"]) as root:
        state = RunState(run_id, stored["question"], root, None, inject_headers())
        try:
            async for ev in session.events(state):
                out.append(ev)
                db.record(seq, ev, "investigate", DOMAIN, x["tenant_id"])
                seq += 1
            if not (out and out[-1]["type"] == "awaiting_approval"):
                got = await session.result()
                fields = _plan(session, x).final_fields(got.text, state)
                last = make_event(
                    "final_answer",
                    run_id,
                    text=got.text,
                    status=got.status,
                    tools_called=[
                        e["name"] for e in stored["events"] if e["type"] == "step_started" and e["kind"] == "tool"
                    ]
                    + state.tools_called,
                    usage=got.usage,
                    duration_ms=int((time.monotonic() - started + (got.usage or {}).get("seconds", 0)) * 1000),
                    **{"work_order": None, "work_order_ids": [], **fields},
                )
                out.append(last)
                db.record(seq, last, "investigate", DOMAIN, x["tenant_id"])
        except Exception as exc:
            root.record_exception(exc)
            failed = make_event("error", run_id, message=f"{type(exc).__name__}: {exc}"[:500])
            out.append(failed)
            db.record(seq, failed, "investigate", DOMAIN, x["tenant_id"])
        finally:
            await session.aclose()
    return out


async def record(run: AsyncIterator[Event], tenant_id: str) -> list[Event]:
    """Run to the end without a browser watching, and store the events as the API would."""
    db = store.for_domain(DOMAIN)
    out: list[Event] = []
    async for ev in run:
        await asyncio.to_thread(db.record, len(out), ev, "investigate", DOMAIN, tenant_id)
        if ev["type"] != "heartbeat":
            out.append(ev)
    return out


__all__ = ["DeskOptions", "carry_on", "investigate", "prepare", "record"]
