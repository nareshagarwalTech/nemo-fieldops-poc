"""Finds exceptions with plain rules. No model is involved: the rules are enough, cheaper and testable.

One rule per exception type. Topics are not ordered against each other, so a payment can arrive before its invoice.
Each rule therefore runs again when any record it needs arrives, and the same problems are raised in any arrival order.
The money at stake on an allocation shortfall counts only the orders that had arrived by then.
State is a small SQLite file. It is committed after the exceptions are published, so a crash repeats work and never
loses any; exception IDs are derived from the problem, so a repeat is the same record.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from core.bus import Consumer, Message, Publisher
from core.tracing import extract_context, span
from packs.supplychain import events as ev
from packs.supplychain.policy import (
    PRICE_TOLERANCE,
    SHORT_PAY_TOLERANCE,
    contract_price,
    late_penalty,
    week_start,
)

Row = dict[str, Any]


def severity(amount: float) -> str:
    return "low" if amount < 300 else "medium" if amount < 1500 else "high"


class Detector:
    def __init__(self, reference: dict[str, list[Row]], state: Path | str = ":memory:") -> None:
        self.contracts = {c["contract_id"]: c for c in reference["contracts"]}
        self.promotions = reference["promotions"]
        self.promoted = {(p["tenant_id"], p["sku"], p["week_start"]) for p in self.promotions}
        self.prices: dict[str, list[Row]] = {}
        for p in reference["contract_prices"]:
            self.prices.setdefault(p["contract_id"], []).append(p)
        self.db = sqlite3.connect(state, check_same_thread=False, isolation_level=None)
        self.db.executescript(
            """CREATE TABLE IF NOT EXISTS seen (event_id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS raised (exception_id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS doc (kind TEXT, id TEXT, ref TEXT, event TEXT, PRIMARY KEY (kind, id));
            CREATE INDEX IF NOT EXISTS doc_ref ON doc (kind, ref);
            CREATE TABLE IF NOT EXISTS demand (dc TEXT, sku TEXT, week TEXT, line TEXT PRIMARY KEY, qty INT,
              price REAL, ts TEXT, event_id TEXT);
            CREATE INDEX IF NOT EXISTS demand_key ON demand (dc, sku, week);"""
        )
        self.db.execute("BEGIN")

    # --- state -----------------------------------------------------------------------------------------------

    def _put(self, kind: str, doc_id: str, ref: str, e: ev.Event) -> None:
        self.db.execute("INSERT OR IGNORE INTO doc VALUES (?,?,?,?)", (kind, doc_id, ref, e.model_dump_json()))

    def _get(self, kind: str, doc_id: str) -> ev.Event | None:
        row = self.db.execute("SELECT event FROM doc WHERE kind=? AND id=?", (kind, doc_id)).fetchone()
        return ev.Event.model_validate_json(row[0]) if row else None

    def _by_ref(self, kind: str, ref: str) -> list[ev.Event]:
        rows = self.db.execute("SELECT event FROM doc WHERE kind=? AND ref=? ORDER BY id", (kind, ref)).fetchall()
        return [ev.Event.model_validate_json(r[0]) for r in rows]

    # --- one event -------------------------------------------------------------------------------------------

    def handle(self, e: ev.Event) -> list[ev.DetectedException]:
        """Store the event and return any new exceptions. Call `commit` once they are safely published.

        If the event cannot be processed, everything it stored is undone, so a bad record cannot spoil a later good one.
        """
        self.db.execute("SAVEPOINT event")
        try:
            return self._handle(e)
        except Exception:
            self.db.execute("ROLLBACK TO event")
            raise
        finally:
            self.db.execute("RELEASE event")

    def _handle(self, e: ev.Event) -> list[ev.DetectedException]:
        if self.db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (e.event_id,)).rowcount == 0:
            return []
        p = e.payload
        found: list[ev.DetectedException] = []
        if e.topic == ev.ORDERS:
            self._put("order", p["order_id"], "", e)
            week = week_start(date.fromisoformat(p["ship_date"])).isoformat()
            for x in p["lines"]:
                self.db.execute(
                    "INSERT OR IGNORE INTO demand VALUES (?,?,?,?,?,?,?,?)",
                    (p["dc_id"], x["sku"], week, f"{p['order_id']}#{x['line_no']}", x["qty"], x["unit_price"],
                     e.event_ts.isoformat(), e.event_id),
                )  # fmt: skip
            found += self.price_mismatch(e)
            for x in p["lines"]:
                found += self.allocation_shortfall(e.tenant_id, p["dc_id"], x["sku"], week)
            for u in self._by_ref("late_update", p["order_id"]):
                found += self.late_shipment(u, e)
        elif e.topic == ev.CARRIER and p["status"] != "delivered":
            self._put("late_update", e.event_id, p["order_id"], e)
            if order := self._get("order", p["order_id"]):
                found += self.late_shipment(e, order)
        elif e.topic == ev.INVOICES and p["kind"] == "invoice":
            self._put("invoice", p["invoice_id"], "", e)
            for pay in self._by_ref("payment", p["invoice_id"]):
                found += self.short_pay(pay, e)
        elif e.topic == ev.PAYMENTS:
            self._put("payment", p["payment_id"], p["invoice_id"], e)
            if invoice := self._get("invoice", p["invoice_id"]):
                found += self.short_pay(e, invoice)
        elif e.topic == ev.INVENTORY:
            for x in p["lines"]:
                self._put("stock", f"{p['dc_id']}|{x['sku']}|{p['week_start']}", "", e)
                found += self.allocation_shortfall(e.tenant_id, p["dc_id"], x["sku"], p["week_start"])
        fresh = []
        for x in found:
            if self.db.execute("INSERT OR IGNORE INTO raised VALUES (?)", (x.exception_id,)).rowcount:
                fresh.append(x)
        return fresh

    def commit(self) -> None:
        self.db.execute("COMMIT")
        self.db.execute("BEGIN")

    # --- the four rules --------------------------------------------------------------------------------------

    def price_mismatch(self, order: ev.Event) -> list[ev.DetectedException]:
        """An order line price differs from the contract price for that date by more than half a percent."""
        p, out = order.payload, []
        for x in p["lines"]:
            right = contract_price(
                self.prices[p["contract_id"]], self.promotions, order.tenant_id, x["sku"],
                date.fromisoformat(p["order_date"]), date.fromisoformat(p["ship_date"]),
            )  # fmt: skip
            if abs(x["unit_price"] - right) > right * PRICE_TOLERANCE:
                facts = {"sku": x["sku"], "line_no": x["line_no"], "ordered_price": x["unit_price"],
                         "contract_price": right, "qty": x["qty"]}  # fmt: skip
                amount = abs(x["unit_price"] - right) * x["qty"]
                out.append(self._found("price_mismatch", f"{p['order_id']}#{x['line_no']}", amount, facts, [order], p))
        return out

    def late_shipment(self, update: ev.Event, order: ev.Event) -> list[ev.DetectedException]:
        """The carrier's estimate falls after the customer's delivery window, grace days included."""
        o, contract = order.payload, self.contracts[order.payload["contract_id"]]
        eta = date.fromisoformat(update.payload["eta"])
        days = (eta - date.fromisoformat(o["delivery_date"])).days - contract["grace_days"]
        if days <= 0:
            return []
        value = round(sum(x["qty"] * x["unit_price"] for x in o["lines"]), 2)
        amount = late_penalty(value, days, contract["late_pct_per_day"], contract["late_cap_pct"])
        facts = {"shipment_id": update.payload["shipment_id"], "eta": eta.isoformat(), "days_late": days,
                 "delivery_date": o["delivery_date"], "order_value": value}  # fmt: skip
        return [self._found("late_shipment", update.payload["shipment_id"], amount, facts, [order, update], o)]

    def short_pay(self, payment: ev.Event, invoice: ev.Event) -> list[ev.DetectedException]:
        """A payment is below the invoice total. Credits are left for the investigation to find."""
        p = payment.payload
        gap = round(invoice.payload["amount"] - p["amount"], 2)
        if gap <= SHORT_PAY_TOLERANCE:
            return []
        facts = {"invoice_id": p["invoice_id"], "invoiced": invoice.payload["amount"], "paid": p["amount"],
                 "reason": p["reason"], "claimed_sku": p["claimed_sku"], "claimed_qty": p["claimed_qty"]}  # fmt: skip
        return [self._found("short_pay", p["payment_id"], gap, facts, [invoice, payment], p)]

    def allocation_shortfall(self, tenant: str, dc: str, sku: str, week: str) -> list[ev.DetectedException]:
        """In a promotion week, stock at a centre is below the open orders placed before the stock check."""
        key = f"{dc}|{sku}|{week}"
        if (tenant, sku, week) not in self.promoted or not (stock := self._get("stock", key)):
            return []
        on_hand = next(x["on_hand"] for x in stock.payload["lines"] if x["sku"] == sku)
        lines = self.db.execute(
            "SELECT qty, price, event_id, ts FROM demand WHERE dc=? AND sku=? AND week=? ORDER BY line", (dc, sku, week)
        ).fetchall()
        lines = [r for r in lines if datetime.fromisoformat(r[3]) <= stock.event_ts]
        ordered = sum(r[0] for r in lines)
        if ordered <= on_hand:
            return []
        amount = (ordered - on_hand) * sum(r[0] * r[1] for r in lines) / ordered
        facts = {"dc_id": dc, "sku": sku, "week_start": week, "on_hand": on_hand}
        found = self._found("allocation_shortfall", key, amount, facts, [stock], {})
        return [found.model_copy(update={"source_event_ids": [stock.event_id]})]

    def _found(
        self, kind: str, key: str, amount: float, facts: Row, sources: list[ev.Event], about: Row
    ) -> ev.DetectedException:
        last = max(sources, key=lambda e: (e.event_ts, e.event_id))
        order = self._get("order", about["order_id"]) if about.get("order_id") else None
        return ev.DetectedException(
            exception_id=ev.exception_id(kind, last.tenant_id, key),
            tenant_id=last.tenant_id,
            kind=kind,  # type: ignore[arg-type]
            key=key,
            detected_at=last.event_ts,
            order_id=about.get("order_id"),
            customer_id=order.payload["customer_id"] if order else None,
            amount=round(amount, 2),
            severity=severity(amount),  # type: ignore[arg-type]
            facts=facts,
            source_event_ids=[e.event_id for e in sources],
        )


def parse(m: Message) -> ev.Event:
    """Envelope and payload must both match the schema. Anything else is a ValueError."""
    e = ev.Event.model_validate_json(m.value)
    if e.topic != m.topic or e.topic not in ev.PAYLOADS:
        raise ValueError(f"event topic {e.topic!r} does not belong on {m.topic!r}")
    ev.PAYLOADS[e.topic].model_validate(e.payload)
    return e


def dead_letter(publisher: Publisher, m: Message, error: Exception) -> None:
    body = {
        "topic": m.topic,
        "partition": m.partition,
        "offset": m.offset,
        "error": f"{type(error).__name__}: {str(error)[:500]}",
        "value": m.value.decode("utf-8", "replace")[:4000],
    }
    publisher.publish(ev.DEAD_LETTER, m.key or "unknown", json.dumps(body).encode())


def detect_batch(consumer: Consumer, publisher: Publisher, detector: Detector) -> int:
    """Read a batch, publish what it reveals, then save state, then commit offsets. In that order."""
    batch = consumer.poll()
    if not batch:
        return 0
    with span("detector.batch", events=len(batch)) as s:
        raised = dead = 0
        for m in batch:
            try:
                event = parse(m)
                with span("detector.event", parent=extract_context(m.headers), event_id=event.event_id, topic=m.topic):
                    for x in detector.handle(event):
                        publisher.publish(ev.EXCEPTIONS, x.exception_id, x.model_dump_json().encode())
                        raised += 1
            except (ValidationError, ValueError, KeyError) as exc:
                dead_letter(publisher, m, exc)
                dead += 1
        publisher.flush()
        detector.commit()
        consumer.commit()
        s.set_attribute("fieldops.exceptions", raised)
        s.set_attribute("fieldops.dead_letters", dead)
    return len(batch)
