"""Sends detected exceptions to the event log at a chosen rate, for load tests and the load dial.

Every message is one of the seeded exceptions, marked as a new copy, so its work and its action are its own. Only
exceptions with recorded model traffic are used: the replay model refuses anything else.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import cycle
from pathlib import Path
from typing import Any

from core.bus import Publisher
from core.paths import REPO
from core.tracing import span
from packs.supplychain import events as ev
from packs.supplychain import inbox

RECORDED = REPO / "data" / "recordings" / "desk_cases.json"
ONE_X_PER_MINUTE = 6  # the dial's 1x; 10x and 100x multiply it


def recorded_cases(orchestration: str = "langgraph", path: Path = RECORDED) -> list[dict[str, Any]]:
    """[{exception_id, as_of}] of the cases whose model traffic was recorded with this version of the team."""
    return list(json.loads(path.read_text(encoding="utf-8"))["cases"][orchestration])


def payloads(cases: list[dict[str, Any]], tenant: str | None = None) -> Iterator[tuple[dict[str, Any], str]]:
    found = [(inbox.exception(c["exception_id"]), c["as_of"]) for c in cases]
    mine = [(x, at) for x, at in found if x is not None and tenant in (None, x["tenant_id"])]
    if not mine:
        raise ValueError(f"no recorded case for {tenant or 'any tenant'}")
    return cycle(mine)


@dataclass
class Load:
    """One batch in the background. `sent` and `running` can be read while it goes."""

    publisher: Publisher
    per_minute: float
    seconds: float
    tenant: str | None = None
    cases: list[dict[str, Any]] = field(default_factory=recorded_cases)
    batch: str = field(default_factory=lambda: uuid.uuid4().hex[:6])

    def __post_init__(self) -> None:
        self.sent, self.running = 0, False
        self._stop = threading.Event()

    def start(self) -> None:
        self.running = True
        threading.Thread(target=self.send, name=f"load-{self.batch}", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def send(self) -> int:
        started, source = time.monotonic(), payloads(self.cases, self.tenant)
        self.running = True
        with span("load.send", batch=self.batch, per_minute=self.per_minute, tenant_id=self.tenant or "all"):
            try:
                while not self._stop.is_set() and (gone := time.monotonic() - started) < self.seconds:
                    due = min(int(gone * self.per_minute / 60) + 1, max(1, round(self.per_minute * self.seconds / 60)))
                    while self.sent < due:
                        self._one(*next(source))
                    self.publisher.flush()
                    self._stop.wait(0.05)
            finally:
                self.running = False
        return self.sent

    def _one(self, x: dict[str, Any], as_of: str) -> None:
        copy = f"{self.batch}{self.sent:05d}"
        headers = {"copy": copy, "queued_at": f"{time.time():.3f}", "as_of": as_of, "batch": self.batch}
        self.publisher.publish(ev.EXCEPTIONS, f"{x['exception_id']}-{copy}", json.dumps(x).encode(), headers)
        self.sent += 1
