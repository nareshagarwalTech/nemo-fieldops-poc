"""The FieldOps agent: a Fabric (Deep Agents) runtime whose Relay ATOF records become the run's step events.

core.runner owns the run around it. The Deep Agents adapter does not stream model tokens, so `token` events carry
each model turn's text when that turn ends. Step events come from ATOF scope start/end records for tool and llm
scopes.

Each model call and tool call becomes a child span of `agent.run` (`agent.llm`, `agent.tool`) with model ID, tokens
and duration, and the W3C `traceparent` of `agent.run` goes to the MCP server in the runtime's custom headers, so the
server's `tool.*` spans (and their retrieval and SQLite children) land in the same trace. The Relay ATIF trajectory is
copied to artifacts/trajectories/<run_id>.json.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import os
import re
import shutil
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from nemo_fabric import Fabric, RunRequest

from core import runner
from core.fabric_events import final_text as _final_text
from core.fabric_events import map_record as _map_record
from core.paths import ARTIFACTS
from core.rails import Decision
from core.runner import AgentResult, Event, RunPlan, RunState
from core.tracing import span
from packs.fieldops.config import RunOptions, build_config
from packs.fieldops.rails import check_citations, rails

TRAJECTORIES = ARTIFACTS / "trajectories"

CITATION = re.compile(r"\[([A-Z0-9][A-Z0-9-]+#s\d+(?:-\d+)?)\]")
WO_ID = re.compile(r"\bWO-\d{5}\b")


def store_trajectory(runtime_id: str, run_id: str) -> Path | None:
    """Copy the Relay ATIF trajectory for one runtime to artifacts/trajectories/<run_id>.json."""
    files = sorted((ARTIFACTS / "relay" / runtime_id).glob("nemo-relay-atif-*.json"))
    if not files:
        return None
    TRAJECTORIES.mkdir(parents=True, exist_ok=True)
    dest = TRAJECTORIES / f"{run_id}.json"
    shutil.copyfile(files[-1], dest)
    return dest


class FabricSession:
    """One Fabric runtime for one run: a runtime per run lets the per-run MCP headers reach the tool server."""

    def __init__(self, options: RunOptions, standin_url: str | None = None) -> None:
        self.options = options
        self.standin_url = standin_url  # a scripted model in place of the hosted one (packs.fieldops.attacks)
        self.run_id = ""
        self.runtime: Any = None
        self.stream: Any = None
        self.steps: dict[str, dict[str, Any]] = {}

    async def events(self, state: RunState) -> AsyncIterator[Event]:
        self.run_id = state.run_id
        os.environ.setdefault("VIRTUAL_ENV", sys.prefix)  # the adapter host needs the project venv (STACK_NOTES)
        headers = {**self.options.extra_headers, **state.trace_headers}
        config = build_config(state.run_id, dataclasses.replace(self.options, extra_headers=headers), self.standin_url)
        with span("fabric.start_runtime"):
            self.runtime = await Fabric().start_runtime(config, base_dir=ARTIFACTS, streaming=True)
        state.root.set_attribute("fieldops.runtime_id", self.runtime.runtime_id)
        self.stream = self.runtime.invoke_stream(
            request=RunRequest(input=state.question, context={"run_id": state.run_id})
        )
        llm_seen = [0]
        async for rec in self.stream:
            for ev in _map_record(
                rec, state.run_id, self.steps, state.tools_called, state.tool_outputs, state.root_ctx, llm_seen
            ):
                yield ev

    async def result(self) -> AgentResult:
        data = (await self.stream.result()).to_mapping()
        return AgentResult(_final_text(data), str(data.get("status", "")), data.get("usage"))

    async def aclose(self) -> None:
        for open_step in self.steps.values():  # a failed run can leave steps open
            open_step["span"].end()
        # A stalled invocation can also stall its cleanup: bound it so the caller always gets control back.
        if self.stream is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.stream.aclose(), runner.CLEANUP_TIMEOUT_SECONDS)
        if self.runtime is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.runtime.stop(), runner.CLEANUP_TIMEOUT_SECONDS)
            store_trajectory(self.runtime.runtime_id, self.run_id)


def _final_fields(text: str, state: RunState) -> dict[str, Any]:
    drafted = [o for o in state.tool_outputs if o.get("tool") == "draft_work_order"]
    last_draft = drafted[-1]["output"] if drafted else None
    return {
        "citations": sorted(set(CITATION.findall(text))),
        "work_order": last_draft if isinstance(last_draft, dict) else None,
        "work_order_ids": sorted(set(WO_ID.findall(text))),
    }


def check_answer_sources(text: str, state: RunState) -> tuple[str, Decision]:
    returned = {
        p["chunk_id"]
        for o in state.tool_outputs
        if o.get("tool") == "search_manuals" and isinstance(o.get("output"), dict)
        for p in o["output"].get("passages", [])
    }
    return "citation_check", check_citations(text, returned)


def run_agent(question: str, options: RunOptions, run_id: str | None = None) -> AsyncIterator[Event]:
    """The events of one FieldOps run (docs/EVENTS.md)."""
    plan = RunPlan(
        rails=rails,
        session=lambda: FabricSession(options),
        options={
            "rerank": options.rerank,
            "guardrails": options.guardrails,
            "rails_off": sorted(options.rails_off),
            "model": options.model,
            "endpoint": options.endpoint,
        },
        guardrails=options.guardrails,
        rails_off=options.rails_off,
        app_written=options.app_written,
        evidence_check=(lambda text, state: None) if "citation_check" in options.rails_off else check_answer_sources,
        final_fields=_final_fields,
        span_attributes={"rerank": options.rerank, "model": options.model},
    )
    return runner.run(question, plan, run_id)
