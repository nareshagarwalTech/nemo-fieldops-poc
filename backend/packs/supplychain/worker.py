"""An agent worker: takes detected exceptions from the event log and works each one to a proposal.

    python -m packs.supplychain.worker

What makes it safe to kill at any moment: the graph's state is saved after every step, and an offset is committed only
when its case, and every case before it, has a stored result. After a crash the event log delivers the unfinished
messages to another worker, which finds the saved state and carries on.

What keeps one customer from starving another: a worker reads ahead, picks the tenant with the fewest running cases
first, never lets one tenant have more than its share of slots, and stops starting cases for a tenant that has spent
its tokens for the minute.
"""

from __future__ import annotations

import asyncio
import os
import signal
import socket
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from prometheus_client import Counter as Count
from prometheus_client import Gauge, Histogram
from pydantic import ValidationError

from core import metrics, store
from core.bus import KafkaConsumer, KafkaPublisher, Message, Progress, Publisher, ensure_topics
from core.tracing import extract_context, log, setup, span
from packs.supplychain import events as ev
from packs.supplychain import team, work
from packs.supplychain.detector import dead_letter
from packs.supplychain.tools import DOMAIN

GROUP = "desk-workers"
CASES = Count("desk_cases_total", "Cases a worker finished", ["tenant", "result"])
TOKENS = Count("desk_tokens_total", "Model tokens spent", ["tenant"])
RESUMES = Count("desk_resumes_total", "Cases continued from a saved state after a worker stopped")
RUNNING = Gauge("desk_cases_running", "Cases being worked now", ["tenant"])
WAITING = Gauge("desk_cases_waiting", "Cases read ahead and not started", ["tenant"])
SECONDS = Histogram("desk_time_to_proposal_seconds", "From the event log to a proposal", ["tenant"],
                    buckets=(5, 10, 20, 30, 45, 60, 90, 120, 180, 300, 600, 1200))  # fmt: skip


@dataclass(frozen=True)
class Limits:
    slots: int = int(os.environ.get("WORKER_SLOTS", "8"))
    tenant_slots: int = int(os.environ.get("WORKER_TENANT_SLOTS", "6"))
    tenant_tokens_per_minute: int = int(os.environ.get("WORKER_TENANT_TOKENS_PER_MINUTE", "0"))  # 0 is no limit
    read_ahead: int = int(os.environ.get("WORKER_READ_AHEAD", "400"))
    attempts: int = int(os.environ.get("WORKER_ATTEMPTS", "3"))
    retry_seconds: float = 2.0
    # Off is only for the experiment that shows why it is on.
    fair: bool = os.environ.get("WORKER_FAIR", "on") == "on"


@dataclass
class Item:
    message: Message
    exception: dict[str, Any]
    work_id: str
    queued_at: float
    not_before: float = 0.0
    as_of: str | None = None
    batch: str = ""

    @property
    def tenant(self) -> str:
        return str(self.exception["tenant_id"])


def read(m: Message) -> Item:
    """A copy made for a load test has its own work ID; otherwise the exception's ID is the work ID."""
    x = ev.DetectedException.model_validate_json(m.value).model_dump(mode="json")
    copy = m.headers.get("copy", "")
    queued = float(m.headers.get("queued_at") or time.time())
    work_id = f"{x['exception_id']}-{copy}" if copy else x["exception_id"]
    return Item(m, x, work_id, queued, as_of=m.headers.get("as_of"), batch=m.headers.get("batch", ""))


@dataclass
class Worker:
    consumer: Any
    publisher: Publisher
    options: team.DeskOptions = field(default_factory=lambda: team.DeskOptions(memory=False))
    limits: Limits = field(default_factory=Limits)
    name: str = field(default_factory=socket.gethostname)
    chat: Callable[[Item], Any] | None = None  # tests give a scripted model

    def __post_init__(self) -> None:
        self.waiting: dict[str, deque[Item]] = {}
        self.running: Counter[str] = Counter()
        self.tasks: set[asyncio.Task[None]] = set()
        self.progress, self.locks = Progress(), work.Locks()
        self.committed: dict[tuple[str, int], int] = {}
        self.lost: deque[tuple[str, int]] = deque()
        self.polled = 0.0
        self.stopping = asyncio.Event()

    def taken_away(self, topic: str, partition: int) -> None:
        """The group gave a partition to another worker. Called from the polling thread, so only note it."""
        self.lost.append((topic, partition))

    def _drop(self, topic: str, partition: int) -> None:
        """Forget what has not started. Running cases go on; the lock keeps the other worker off them until done."""
        for q in self.waiting.values():
            for item in [i for i in q if (i.message.topic, i.message.partition) == (topic, partition)]:
                q.remove(item)
        self.progress.forget(topic, partition)
        self.committed.pop((topic, partition), None)

    async def run(self, until_idle: bool = False) -> None:
        while not self.stopping.is_set():
            room = self.limits.read_ahead - sum(map(len, self.waiting.values()))
            got: list[Message] = []
            # Even with no room the client is polled now and then, or the group takes this worker for dead.
            if room > 0 or time.monotonic() - self.polled > 2:
                got = await asyncio.to_thread(self.consumer.poll, max(1, min(room, 100)), 0.2)
                self.polled = time.monotonic()
            else:
                await asyncio.sleep(0.2)
            while self.lost:
                self._drop(*self.lost.popleft())
            for m in got:
                self._take(m)
            await self._start_ready()
            await self._commit()
            if until_idle and not got and not self.tasks and not any(self.waiting.values()):
                return

    async def stop(self, patience: float = 20.0) -> None:
        """Finish what is nearly done; leave the rest to whoever gets its message next."""
        self.stopping.set()
        if self.tasks:
            await asyncio.wait(self.tasks, timeout=patience)
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self._commit()

    def _take(self, m: Message) -> None:
        self.progress.took(m)
        try:
            item = read(m)
        except (ValidationError, ValueError) as exc:
            work_id = f"unreadable-{m.topic}-{m.partition}-{m.offset}"
            work.unreadable(work_id, m.key or "unknown", self.name, str(exc)[:300])
            self._bury(m, exc)
            return
        self.waiting.setdefault(item.tenant, deque()).append(item)

    def _bury(self, m: Message, problem: Exception) -> None:
        dead_letter(self.publisher, m, problem)
        self.publisher.flush()  # the letter is stored before the message counts as done
        CASES.labels(m.key or "unknown", "dead").inc()
        self.progress.done(m)

    async def _start_ready(self) -> None:
        over: set[str] = set()
        if self.limits.tenant_tokens_per_minute:
            for tenant in [t for t, q in self.waiting.items() if q]:
                spent = await asyncio.to_thread(work.tokens_since, tenant, time.time() - 60)
                if spent >= self.limits.tenant_tokens_per_minute:
                    over.add(tenant)
        while len(self.tasks) < self.limits.slots:
            item = self._next(over)
            if item is None:
                break
            self.running[item.tenant] += 1
            task = asyncio.create_task(self._work(item))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        for tenant, q in self.waiting.items():
            WAITING.labels(tenant).set(len(q))
            RUNNING.labels(tenant).set(self.running[tenant])

    def _next(self, over: set[str]) -> Item | None:
        now = time.time()
        ready = []
        for tenant, q in self.waiting.items():
            if tenant in over or (self.limits.fair and self.running[tenant] >= self.limits.tenant_slots):
                continue
            item = next((i for i in q if i.not_before <= now), None)
            if item:
                share = self.running[tenant] if self.limits.fair else 0
                ready.append((share, item.queued_at, tenant, item))
        if not ready:
            return None
        _, _, tenant, item = min(ready, key=lambda r: r[:3])
        self.waiting[tenant].remove(item)
        return item

    def _again(self, item: Item, seconds: float) -> None:
        if self.progress.owns(item.message):
            item.not_before = time.time() + seconds
            self.waiting[item.tenant].append(item)

    async def _work(self, item: Item) -> None:
        try:
            if not await asyncio.to_thread(self.locks.take, item.work_id):
                self._again(item, self.limits.retry_seconds)  # its old worker is still finishing it
                return
            try:
                parent = extract_context(item.message.headers)
                with span("worker.case", parent=parent, work_id=item.work_id, tenant_id=item.tenant, worker=self.name):
                    await self._case(item)
            finally:
                await asyncio.shield(asyncio.to_thread(self.locks.release, item.work_id))
        except Exception as exc:  # the store or the event log is away: keep the message and try again
            log(40, "case not finished, will retry", work_id=item.work_id, error=f"{type(exc).__name__}: {exc}"[:300])
            self._again(item, self.limits.retry_seconds)
        finally:
            self.running[item.tenant] -= 1

    async def _case(self, item: Item) -> None:
        before = await asyncio.to_thread(work.get, item.work_id)
        if before and before["status"] in work.FINISHED:
            self.progress.done(item.message)  # a repeated message
            return
        args = (item.work_id, item.tenant, item.exception["exception_id"], item.batch, item.queued_at, self.name)
        row = await asyncio.to_thread(work.start, *args)
        last = await self._investigate(item, row["run_id"])
        if last["type"] == "error":
            if row["attempts"] < self.limits.attempts:
                self._again(item, self.limits.retry_seconds)
                return
            await asyncio.to_thread(work.finish, item.work_id, "dead", 0, last["message"])
            self._bury(item.message, RuntimeError(last["message"]))
            return
        stored = await asyncio.to_thread(store.for_domain(DOMAIN).events, row["run_id"])
        done = [e for e in stored if e["type"] == "step_finished"]
        tokens = sum((e.get("tokens") or {}).get("total_tokens", 0) for e in done)
        status = "proposed" if last["type"] == "awaiting_approval" else "closed"
        await asyncio.to_thread(work.finish, item.work_id, status, tokens)
        self.progress.done(item.message)
        CASES.labels(item.tenant, status).inc()
        TOKENS.labels(item.tenant).inc(tokens)
        SECONDS.labels(item.tenant).observe(time.time() - item.queued_at)

    async def _investigate(self, item: Item, run_id: str) -> dict[str, Any]:
        """The run's last event. Carries on from the saved state when there is one."""
        chat = self.chat(item) if self.chat else None
        db = store.for_domain(DOMAIN)
        stored = await asyncio.to_thread(db.get_run, run_id)
        if stored is not None:
            if stored["status"] not in ("awaiting_approval", "succeeded"):
                try:
                    more = await team.carry_on(run_id, chat)
                    await asyncio.to_thread(work.resumed, item.work_id)
                    RESUMES.inc()
                    if more:
                        return more[-1]
                except KeyError:  # it stopped before its first step was saved
                    stored = None
            if stored is not None:
                return (await asyncio.to_thread(db.events, run_id))[-1]
        x = await asyncio.to_thread(team.prepare, item.exception, item.as_of)
        return (await team.record(team.investigate(x, self.options, run_id, chat), item.tenant))[-1]

    async def _commit(self) -> None:
        new = {at: n for at, n in self.progress.safe().items() if self.committed.get(at) != n}
        if new:
            await asyncio.to_thread(self.consumer.commit_to, new)
            self.committed |= new


async def main() -> None:
    setup("exceptiondesk-worker")
    metrics.serve(int(os.environ.get("METRICS_PORT", "9100")))
    servers = os.environ["DESK_KAFKA"]
    ensure_topics(servers, ev.PARTITIONS)
    options = team.DeskOptions(
        memory=False,  # what a case is told must not depend on which cases happened to finish before it
        endpoint=os.environ.get("WORKER_ENDPOINT", "hosted"),
        orchestration=os.environ.get("WORKER_ORCHESTRATION", "langgraph"),
    )
    worker = Worker(None, KafkaPublisher(servers), options)
    # A dead worker is noticed after session.timeout.ms. Moving only the partitions that must move keeps the others
    # working while the group changes.
    settings = {"session.timeout.ms": 10000, "heartbeat.interval.ms": 3000,
                "partition.assignment.strategy": "cooperative-sticky"}  # fmt: skip
    worker.consumer = KafkaConsumer(servers, GROUP, (ev.EXCEPTIONS,), worker.taken_away, settings)
    asked = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, asked.set)
    going = asyncio.create_task(worker.run())
    await asyncio.wait({going, asyncio.create_task(asked.wait())}, return_when=asyncio.FIRST_COMPLETED)
    await worker.stop()
    worker.consumer.close()
    if going.done() and going.exception():
        raise going.exception()  # type: ignore[misc]


if __name__ == "__main__":
    asyncio.run(main())
