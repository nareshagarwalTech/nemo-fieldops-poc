"""Plays the 90 seeded days into the system. At speed 1 one day takes one second; at speed 10, a tenth of that.

The ERP's own records go in through its API and come out through its outbox. Ship notices and carrier updates come from
partners, so they go straight to the event log.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from itertools import groupby
from pathlib import Path

import httpx

from core.bus import Publisher
from core.tracing import inject_headers, span
from packs.supplychain import events as ev
from packs.supplychain.erp import OWNED


def load_events(path: Path) -> list[ev.Event]:
    return [ev.Event.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()]


def by_day(events: list[ev.Event]) -> Iterator[list[ev.Event]]:
    for _, day in groupby(events, key=lambda e: e.event_ts.date()):
        yield list(day)


def replay(events: list[ev.Event], erp: httpx.Client, partners: Publisher, speed: float) -> int:
    """Send every event, one simulated day at a time. Returns how many were sent."""
    started, sent = time.monotonic(), 0
    first = events[0].event_ts.date()
    for day in by_day(events):
        due = started + (day[0].event_ts.date() - first).days / speed
        time.sleep(max(0.0, due - time.monotonic()))
        with span("replay.day", day=day[0].event_ts.date().isoformat(), events=len(day)):
            own = [e.model_dump(mode="json") for e in day if e.topic in OWNED]
            if own:
                erp.post("/transactions", json=own, headers=inject_headers()).raise_for_status()
            for e in day:
                if e.topic not in OWNED:
                    partners.publish(e.topic, e.tenant_id, e.model_dump_json().encode())
            partners.flush()
        sent += len(day)
    return sent
