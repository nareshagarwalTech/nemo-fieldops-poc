"""Shared setup for the Exception Desk tests: one seeded world, sent through an in-memory event log."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from core.bus import MemoryBus
from packs.supplychain import events as ev
from packs.supplychain.lake.planes import LocalMirror, build_mirror
from packs.supplychain.lake.writer import write_batch
from packs.supplychain.replay import load_events
from packs.supplychain.seed.__main__ import DEFAULT_SEED, write


@dataclass
class Desk:
    data: Path
    reference: dict[str, Any]
    events: list[ev.Event]
    cases: list[dict[str, Any]]
    mirror: LocalMirror
    expectations: dict[str, int]

    def ask(self, case: dict[str, Any], name: str, **params: Any) -> list[dict[str, Any]]:
        return self.mirror.query(name, params, case["tenant_id"], datetime.fromisoformat(case["as_of"])).rows


def make_desk(root: Path) -> Desk:
    data, answers = root / "desk", root / "answers.json"
    write(DEFAULT_SEED, data, answers)
    events = load_events(data / "events.jsonl")
    bus = MemoryBus()
    for e in [*events, *events[100:300]]:  # some events arrive twice, as they may in real life
        bus.publish(e.topic, e.tenant_id, e.model_dump_json().encode())
    consumer = bus.consumer("lake", ev.SOURCE_TOPICS)
    while write_batch(consumer, root / "lake"):
        pass
    bad = build_mirror(root / "lake", data / "reference.json", root / "mirror.duckdb")
    return Desk(
        data=data,
        reference=json.loads((data / "reference.json").read_text()),
        events=events,
        cases=json.loads(answers.read_text())["cases"],
        mirror=LocalMirror(root / "mirror.duckdb"),
        expectations=bad,
    )
