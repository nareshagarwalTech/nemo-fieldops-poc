"""The mock ERP and its outbox, and the replayer that feeds it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.bus import MemoryBus
from packs.supplychain import events as ev
from packs.supplychain.erp import OWNED, Erp, create_erp
from packs.supplychain.replay import by_day, replay
from tests.desk import Desk


def test_a_document_and_its_outbox_row_are_saved_together(desk: Desk) -> None:
    erp, bus = Erp(":memory:"), MemoryBus()
    own = [e for e in desk.events if e.topic in OWNED][:20]
    assert erp.record(own) == 20 and erp.record(own) == 0  # sending the same document again changes nothing
    assert erp.counts() == {"documents": 20, "outbox_waiting": 20}
    assert erp.publish_outbox(bus) == 20 and erp.publish_outbox(bus) == 0
    sent = [ev.Event.model_validate_json(m.value) for log in bus.topics.values() for m in log]
    assert {e.event_id for e in sent} == {e.event_id for e in own}


def test_a_bad_document_saves_nothing_from_its_batch(desk: Desk) -> None:
    erp = Erp(":memory:")
    good = [e for e in desk.events if e.topic == ev.ORDERS][:2]
    bad = good[1].model_copy(update={"payload": good[1].payload | {"lines": []}})
    with pytest.raises(ValueError):
        erp.record([good[0], bad])
    assert erp.counts() == {"documents": 0, "outbox_waiting": 0}


def test_an_undelivered_outbox_is_sent_again(desk: Desk) -> None:
    class Down(MemoryBus):
        def flush(self) -> None:
            raise RuntimeError("broker is down")

    erp, bus = Erp(":memory:"), MemoryBus()
    erp.record([e for e in desk.events if e.topic == ev.ORDERS][:3])
    with pytest.raises(RuntimeError):
        erp.publish_outbox(Down())
    assert erp.counts()["outbox_waiting"] == 3
    assert erp.publish_outbox(bus) == 3


def test_replay_sends_every_event_through_the_right_door(desk: Desk, tmp_path: Path) -> None:
    partners, log = MemoryBus(), MemoryBus()
    events = [e for day in list(by_day(desk.events))[:12] for e in day]
    erp = Erp(tmp_path / "erp.sqlite")
    with TestClient(create_erp(erp, None)) as client:
        assert replay(events, client, partners, speed=10_000) == len(events)
        assert client.get("/health").json()["documents"] == sum(e.topic in OWNED for e in events)
        carrier = next(e for e in desk.events if e.topic == ev.CARRIER)
        assert client.post("/transactions", json=[carrier.model_dump(mode="json")]).status_code == 422
    while erp.publish_outbox(log):
        pass
    assert set(partners.topics) == {ev.SHIP_NOTICES, ev.CARRIER}
    assert sum(len(v) for bus in (partners, log) for v in bus.topics.values()) == len(events)
