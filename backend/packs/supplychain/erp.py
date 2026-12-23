"""A mock ERP: a small service with its own database, which publishes its changes through an outbox table.

A business document and its outbox row are written in one transaction, so there is never a change without its event or
an event without its change. A publisher thread then sends the outbox to the event log and marks each row sent. If it
stops between the two, the row is sent again: consumers see it twice, never zero times.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import ValidationError

from core.bus import KafkaPublisher, Publisher
from core.tracing import log, setup, span
from packs.supplychain import events as ev

# Orders, invoices, payments and stock are the ERP's own records. Ship notices and carrier updates come from partners.
OWNED = {ev.ORDERS: "order_id", ev.INVOICES: "invoice_id", ev.PAYMENTS: "payment_id", ev.INVENTORY: "dc_id"}


class Erp:
    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.executescript(
            """CREATE TABLE IF NOT EXISTS document (event_id TEXT PRIMARY KEY, tenant_id TEXT, kind TEXT, doc_id TEXT,
              body TEXT);
            CREATE TABLE IF NOT EXISTS outbox (seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE,
              topic TEXT, tenant_id TEXT, event TEXT, sent INTEGER DEFAULT 0);"""
        )

    def record(self, events: list[ev.Event]) -> int:
        """Save documents and their outbox rows together. A document that is already there is left alone."""
        with self.lock, self.db:
            new = 0
            for e in events:
                body = ev.PAYLOADS[e.topic].model_validate(e.payload).model_dump_json()
                row = (e.event_id, e.tenant_id, e.topic, e.payload[OWNED[e.topic]], body)
                if self.db.execute("INSERT OR IGNORE INTO document VALUES (?,?,?,?,?)", row).rowcount:
                    self.db.execute(
                        "INSERT INTO outbox (event_id, topic, tenant_id, event) VALUES (?,?,?,?)",
                        (e.event_id, e.topic, e.tenant_id, e.model_dump_json()),
                    )
                    new += 1
            return new

    def publish_outbox(self, publisher: Publisher, limit: int = 500) -> int:
        with self.lock:
            rows = self.db.execute(
                "SELECT seq, topic, tenant_id, event FROM outbox WHERE sent=0 ORDER BY seq LIMIT ?", (limit,)
            ).fetchall()
        if not rows:
            return 0
        with span("erp.publish_outbox", rows=len(rows)):
            for _, topic, tenant, event in rows:
                publisher.publish(topic, tenant, event.encode())
            publisher.flush()  # raises if anything was not delivered, so nothing is marked sent by mistake
            with self.lock, self.db:
                self.db.executemany("UPDATE outbox SET sent=1 WHERE seq=?", [(r[0],) for r in rows])
        return len(rows)

    def counts(self) -> dict[str, int]:
        with self.lock:
            docs = self.db.execute("SELECT count(*) FROM document").fetchone()[0]
            waiting = self.db.execute("SELECT count(*) FROM outbox WHERE sent=0").fetchone()[0]
        return {"documents": docs, "outbox_waiting": waiting}

    def reset(self) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM document")
            self.db.execute("DELETE FROM outbox")


def create_erp(erp: Erp, publisher: Publisher | None) -> FastAPI:
    setup("exceptiondesk-erp")
    stop = threading.Event()

    def pump() -> None:
        while not stop.is_set():
            try:
                sent = erp.publish_outbox(publisher) if publisher else 0
            except RuntimeError as exc:
                log(40, "outbox publish failed, will retry", error=str(exc))
                sent = 0
            if not sent:
                stop.wait(0.05)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        thread = threading.Thread(target=pump, daemon=True)
        if publisher:
            thread.start()
        yield
        stop.set()
        if publisher:
            thread.join(timeout=5)

    app = FastAPI(title="Exception Desk mock ERP", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok"} | erp.counts()

    @app.post("/transactions")
    def transactions(events: list[ev.Event]) -> dict[str, int]:
        if wrong := sorted({e.topic for e in events} - set(OWNED)):
            raise HTTPException(422, f"not an ERP record: {', '.join(wrong)}")
        with span("erp.record", events=len(events)):
            try:
                return {"recorded": erp.record(events)}
            except ValidationError as exc:
                raise HTTPException(422, f"bad document: {exc.error_count()} errors") from exc

    @app.post("/reset")
    def reset() -> dict[str, str]:
        """Empty the ERP before a replay. The mock holds only generated data."""
        with span("erp.reset"):
            erp.reset()
        return {"status": "empty"}

    return app


def from_env() -> FastAPI:
    path = Path(os.environ.get("DESK_ERP_DB", "erp.sqlite"))
    return create_erp(Erp(path), KafkaPublisher(os.environ["DESK_KAFKA"]))
