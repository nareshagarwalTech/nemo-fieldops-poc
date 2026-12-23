"""The detector: exactly the planted exceptions, in any order, once each, and bad messages set aside."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from core.bus import MemoryBus
from packs.supplychain import events as ev
from packs.supplychain.detector import Detector, detect_batch
from tests.desk import Desk


def _run(desk: Desk, events: list[ev.Event]) -> dict[str, ev.DetectedException]:
    d = Detector(desk.reference)
    return {x.exception_id: x for e in events for x in d.handle(e)}


def test_finds_exactly_the_planted_exceptions(desk: Desk) -> None:
    found = _run(desk, desk.events)
    assert {k: v.kind for k, v in found.items()} == {c["exception_id"]: c["type"] for c in desk.cases}
    for c in desk.cases:
        x = found[c["exception_id"]]
        assert (x.key, x.tenant_id) == (c["key"], c["tenant_id"])
        assert x.detected_at.isoformat() <= c["as_of"] and x.amount > 0


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_arrival_order_does_not_change_what_is_found(desk: Desk, seed: int) -> None:
    shuffled = desk.events[:]
    random.Random(seed).shuffle(shuffled)  # noqa: S311
    assert _run(desk, shuffled).keys() == _run(desk, desk.events).keys()


def _publish(bus: MemoryBus, events: list[ev.Event]) -> None:
    for e in events:
        bus.publish(e.topic, e.tenant_id, e.model_dump_json().encode())


def _raised(bus: MemoryBus) -> list[str]:
    return [json.loads(m.value)["exception_id"] for m in bus.topics.get(ev.EXCEPTIONS, [])]


def test_repeated_events_raise_nothing_new(desk: Desk) -> None:
    bus = MemoryBus()
    _publish(bus, desk.events + desk.events)
    consumer, detector = bus.consumer("d", ev.SOURCE_TOPICS), Detector(desk.reference)
    while detect_batch(consumer, bus, detector):
        pass
    assert len(_raised(bus)) == 60 and ev.DEAD_LETTER not in bus.topics


def test_a_crash_before_the_commit_loses_nothing(desk: Desk, tmp_path: Path) -> None:
    """Stop after publishing but before saving state, then start again: the work repeats with the same IDs."""
    bus = MemoryBus()
    _publish(bus, desk.events)

    class Dies(Detector):
        def commit(self) -> None:
            raise RuntimeError("killed")

    state = tmp_path / "state.sqlite"
    first = Dies(desk.reference, state)
    with pytest.raises(RuntimeError):
        detect_batch(bus.consumer("d", ev.SOURCE_TOPICS), bus, first)
    first.db.close()
    consumer, detector = bus.consumer("d", ev.SOURCE_TOPICS), Detector(desk.reference, state)
    while detect_batch(consumer, bus, detector):
        pass
    assert set(_raised(bus)) == {c["exception_id"] for c in desk.cases}


def test_bad_messages_go_to_the_dead_letter_topic_and_the_rest_continue(desk: Desk) -> None:
    bus = MemoryBus()
    order = next(e for e in desk.events if e.topic == ev.ORDERS)
    negative = order.model_dump(mode="json")
    negative["payload"]["lines"][0]["qty"] = -5
    unknown = order.model_dump(mode="json") | {"event_id": "evt-x"}
    unknown["payload"] = unknown["payload"] | {"contract_id": "CTR-NONE"}
    bus.publish(ev.ORDERS, "harrowfen", b"not json")
    bus.publish(ev.ORDERS, "harrowfen", json.dumps(negative).encode())
    bus.publish(ev.ORDERS, "harrowfen", json.dumps(unknown).encode())
    bus.publish(ev.PAYMENTS, "harrowfen", order.model_dump_json().encode())  # right event, wrong topic
    _publish(bus, desk.events)
    consumer, detector = bus.consumer("d", ev.SOURCE_TOPICS), Detector(desk.reference)
    while detect_batch(consumer, bus, detector):
        pass
    dead = [json.loads(m.value) for m in bus.topics[ev.DEAD_LETTER]]
    assert len(dead) == 4 and all(d["error"] and d["topic"] and d["value"] for d in dead)
    assert len(set(_raised(bus))) == 60
