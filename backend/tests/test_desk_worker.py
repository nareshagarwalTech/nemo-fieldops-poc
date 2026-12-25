"""The agent worker: what it commits, what it repeats, what it buries, and how it shares its slots."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from core import store
from core.bus import MemoryBus, Message, Progress
from packs.supplychain import approvals, team, tools, work
from packs.supplychain import events as ev
from packs.supplychain.detector import Detector
from packs.supplychain.scale import figures
from packs.supplychain.worker import GROUP, Item, Limits, Worker
from tests.desk import Desk
from tests.fake_team import FakeChat

Spoil = Callable[[str, int, Any], Any]


class Killed(BaseException):
    """Stands for the process being killed."""


class Bench:
    def __init__(self, desk: Desk) -> None:
        self.desk, self.bus = desk, MemoryBus()
        detector = Detector(desk.reference)
        self.found = {x.exception_id: x.model_dump(mode="json") for e in desk.events for x in detector.handle(e)}

    def case(self, kind: str = "price_mismatch", tenant: str | None = None) -> dict[str, Any]:
        return next(
            c for c in self.desk.cases if c["type"] == kind and not c["edge"] and tenant in (None, c["tenant_id"])
        )

    def send(self, case: dict[str, Any], copy: str) -> None:
        x = self.found[case["exception_id"]]
        self.bus.publish(
            ev.EXCEPTIONS, x["exception_id"], json.dumps(x).encode(), {"copy": copy, "as_of": case["as_of"]}
        )

    def worker(self, name: str = "w1", spoil: Spoil | None = None, **limits: Any) -> Worker:
        by_id = {c["exception_id"]: c for c in self.desk.cases}

        def chat(item: Item) -> FakeChat:
            return FakeChat(self.desk, by_id[item.exception["exception_id"]], spoil)

        rules = Limits(**{"retry_seconds": 0.0} | limits)
        consumer = self.bus.consumer(GROUP, (ev.EXCEPTIONS,))
        return Worker(consumer, self.bus, limits=rules, name=name, chat=chat)

    @property
    def committed(self) -> int:
        return self.bus.committed.get((GROUP, ev.EXCEPTIONS), 0)


@pytest.fixture
def bench(desk_tools_url: str, desk: Desk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bench:
    monkeypatch.setenv("FIELDOPS_RUNS_PATH", str(tmp_path / "runs.sqlite"))
    monkeypatch.setenv("DESK_CHECKPOINTS", str(tmp_path / "checkpoints.sqlite"))
    monkeypatch.setenv("EXCEPTIONDESK_DATA_DIR", str(desk.data))
    monkeypatch.setenv("DESK_MCP_URL", desk_tools_url)
    monkeypatch.setattr(tools.lake_access, "plane", lambda *_: desk.mirror)
    monkeypatch.setattr(team, "_link", approvals.embedded_link())
    return Bench(desk)


def drafts() -> list[dict[str, Any]]:
    return store.for_domain("supplychain").list_approvals("supplychain")


def test_an_offset_is_safe_only_when_everything_before_it_is_done() -> None:
    p, ms = Progress(), [Message("t", 0, n, "", b"", {}) for n in range(3)]
    for m in ms:
        p.took(m)
    p.done(ms[1])
    assert p.safe() == {("t", 0): 0}
    p.done(ms[0])
    assert p.safe() == {("t", 0): 2}
    p.done(ms[2])
    assert p.safe() == {("t", 0): 3}
    p.forget("t", 0)
    assert p.safe() == {} and not p.owns(ms[0])


async def test_each_copy_gets_one_proposal_and_a_repeat_gets_none(bench: Bench) -> None:
    case = bench.case()
    for copy in ("a", "b", "a"):
        bench.send(case, copy)
    await bench.worker().run(until_idle=True)
    assert len(drafts()) == 2 and bench.committed == 3
    row = work.get(f"{case['exception_id']}-a")
    assert row and row["status"] == "proposed" and row["attempts"] == 1


async def test_a_killed_workers_case_is_carried_on_by_the_next(bench: Bench) -> None:
    case = bench.case("late_shipment")
    bench.send(case, "a")

    def die(role: str, _: int, __: Any) -> Any:
        if role == "reviewer":
            raise Killed
        return None

    first = bench.worker(spoil=die)
    going = asyncio.create_task(first.run())
    while not (row := work.get(f"{case['exception_id']}-a")) or first.tasks:
        await asyncio.sleep(0.02)
    going.cancel()
    await asyncio.gather(going, return_exceptions=True)
    assert row["status"] == "running" and bench.committed == 0 and drafts() == []

    await bench.worker("w2").run(until_idle=True)
    row = work.get(f"{case['exception_id']}-a")
    assert row and (row["status"], row["resumes"], row["worker"]) == ("proposed", 1, "w2")
    assert len(drafts()) == 1 and bench.committed == 1
    steps = [e["node"] for e in store.for_domain("supplychain").events(row["run_id"]) if e["type"] == "node_finished"]
    assert steps.count("triage") == 1  # finished steps are not paid for twice


async def test_a_bad_message_is_buried_at_once_and_does_not_block(bench: Bench) -> None:
    bench.bus.publish(ev.EXCEPTIONS, "x", b"{not json")
    bench.send(bench.case(), "a")
    await bench.worker().run(until_idle=True)
    assert len(bench.bus.topics[ev.DEAD_LETTER]) == 1
    assert len(drafts()) == 1 and bench.committed == 2
    assert work.totals()["by_status"] == {"dead": 1, "proposed": 1}


async def test_a_case_that_keeps_failing_is_buried_after_its_attempts(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(team, "MAX_CALLS", 1)
    case = bench.case()
    bench.send(case, "a")
    await bench.worker(attempts=2).run(until_idle=True)
    row = work.get(f"{case['exception_id']}-a")
    assert row and (row["status"], row["attempts"]) == ("dead", 2)
    assert len(bench.bus.topics[ev.DEAD_LETTER]) == 1 and bench.committed == 1


async def test_a_flood_from_one_tenant_leaves_slots_for_the_other(bench: Bench) -> None:
    big, small = bench.case(tenant="harrowfen"), bench.case(tenant="pellbrook")
    w = bench.worker(slots=3, tenant_slots=2)
    for n in range(6):
        bench.send(big, f"b{n}")
    bench.send(small, "s")
    for m in w.consumer.poll():
        w._take(m)
    picked = []
    while item := w._next(set()):
        w.running[item.tenant] += 1
        picked.append(item.tenant)
    assert picked == ["harrowfen", "pellbrook", "harrowfen"]
    w.running.clear()
    assert w._next({"harrowfen"}) is None  # over its tokens for this minute, and pellbrook has nothing left


async def test_a_partition_that_moves_away_takes_its_waiting_cases_along(bench: Bench) -> None:
    w = bench.worker()
    bench.send(bench.case(), "a")
    for m in w.consumer.poll():
        w._take(m)
    w._drop(ev.EXCEPTIONS, 0)
    assert w._next(set()) is None and w.progress.safe() == {}


def test_the_tiles_count_only_the_last_minute() -> None:
    def row(finished: float | None, status: str = "proposed") -> dict[str, Any]:
        return {"finished_at": finished, "queued_at": 900.0, "status": status, "tokens": 10}

    out = figures([row(990.0), row(970.0), row(930.0), row(980.0, "dead"), row(None, "running")], 1000.0)
    assert (out["per_minute"], out["tokens_per_minute"], out["running"]) == (2, 20, 1)
    assert (out["p50_seconds"], out["p95_seconds"]) == (70.0, 90.0)
