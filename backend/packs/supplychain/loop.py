"""The exception team as a plain Python loop: the same steps and prompts as graph.py, without LangGraph.

This is variant 1 of the orchestration bake-off. It is as short as an honest version can be. It saves its state once,
when it starts to wait for a person, because without that nobody could approve. It saves nothing before that, so a
crash in the middle starts the case again. Saving after every step, and reading that back in the right place, would be
writing a checkpointer by hand.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from core.runner import Event
from packs.supplychain.graph import Desk, after_review, send_out

ADDED_UP = {"findings", "worked_out", "tokens", "input_tokens", "output_tokens", "model_calls", "seconds"}


def merge(state: dict[str, Any], new: dict[str, Any]) -> None:
    for k, v in new.items():
        state[k] = state[k] + v if k in ADDED_UP and k in state else v


async def propose(desk: Desk, state: dict[str, Any]) -> None:
    """Triage to a draft, or to a proposal that needs none."""
    merge(state, await desk.node("triage", desk.triage)(state))  # type: ignore[arg-type]
    merge(state, await desk.node("planner", desk.planner)(state))  # type: ignore[arg-type]
    work: Any = send_out(state)  # type: ignore[arg-type]
    while True:
        if isinstance(work, list):
            specialist = desk.node("specialist", desk.specialist)
            for out in await asyncio.gather(*(specialist(s.arg) for s in work)):
                merge(state, out)
        merge(state, await desk.node("reviewer", desk.reviewer)(state))  # type: ignore[arg-type]
        work = after_review(state)  # type: ignore[arg-type]
        if work == "draft":
            merge(state, await desk.node("draft", desk.draft)(state))  # type: ignore[arg-type]
            return
        if work == "close":
            merge(state, await desk.node("close", desk.close)(state))  # type: ignore[arg-type]
            return


async def finish(desk: Desk, state: dict[str, Any]) -> None:
    """After a person has decided."""
    row = desk.s.approval(state["draft"]["action_id"])
    if row is None or row["status"] == "pending":
        raise RuntimeError("resumed without a recorded decision")
    state["decision"] = {k: row[k] for k in ("status", "actor", "role", "reason")}
    if row["status"] == "approved":
        merge(state, await desk.node("apply", desk.apply)(state))  # type: ignore[arg-type]
        merge(state, await desk.node("confirm", desk.confirm)(state))  # type: ignore[arg-type]
    merge(state, await desk.node("close", desk.close)(state))  # type: ignore[arg-type]


async def stream(work: Any, queue: asyncio.Queue[Event | None]) -> AsyncIterator[Event]:
    """The events `work` puts in the queue, while it runs."""
    task = asyncio.ensure_future(work)
    task.add_done_callback(lambda _: queue.put_nowait(None))
    try:
        while (ev := await queue.get()) is not None:
            yield ev
        await task  # raises what the work raised
    finally:
        task.cancel()


def save(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, default=str))


__all__ = ["finish", "propose", "save", "stream"]
