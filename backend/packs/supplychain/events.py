"""Topics and the event envelope for Exception Desk.

The order, ship notice and invoice payloads are "EDI-shaped": JSON modelled loosely on the 850, 856 and 810 documents.
They are not real X12 and they do not come from any real system.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ORDERS, SHIP_NOTICES, INVOICES = "desk.orders", "desk.ship_notices", "desk.invoices"
PAYMENTS, INVENTORY, CARRIER = "desk.payments", "desk.inventory", "desk.carrier_updates"
EXCEPTIONS, ACTIONS, CONFIRMATIONS = "desk.exceptions", "desk.actions", "desk.confirmations"
DEAD_LETTER = "desk.dead_letter"
SOURCE_TOPICS = (ORDERS, SHIP_NOTICES, INVOICES, PAYMENTS, INVENTORY, CARRIER)
# A worker group can have as many members as the topic has partitions.
PARTITIONS = {EXCEPTIONS: 24} | dict.fromkeys((*SOURCE_TOPICS, ACTIONS, CONFIRMATIONS, DEAD_LETTER), 3)
ALL_TOPICS = (*SOURCE_TOPICS, EXCEPTIONS, ACTIONS, CONFIRMATIONS, DEAD_LETTER)

ExceptionKind = Literal["allocation_shortfall", "late_shipment", "short_pay", "price_mismatch"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderLine(Strict):
    line_no: int
    sku: str
    qty: int = Field(gt=0)
    unit_price: float = Field(gt=0)


class OrderDoc(Strict):
    doc_type: Literal["850"] = "850"
    order_id: str
    customer_id: str
    contract_id: str
    dc_id: str
    order_date: str
    ship_date: str
    delivery_date: str
    note: str = ""
    lines: list[OrderLine] = Field(min_length=1)


class QtyLine(Strict):
    line_no: int
    sku: str
    qty: int = Field(ge=0)


class ShipNotice(Strict):
    doc_type: Literal["856"] = "856"
    shipment_id: str
    order_id: str
    carrier_id: str
    eta: str
    lines: list[QtyLine] = Field(min_length=1)


class CarrierUpdate(Strict):
    shipment_id: str
    order_id: str
    status: Literal["in_transit", "delayed", "delivered"]
    eta: str
    reason: str = ""
    note: str = ""
    lines: list[QtyLine] = []  # what the receiver signed for, on delivery


class Invoice(Strict):
    doc_type: Literal["810"] = "810"
    kind: Literal["invoice", "credit"] = "invoice"
    invoice_id: str
    order_id: str
    amount: float = Field(gt=0)
    lines: list[OrderLine] = []


class Payment(Strict):
    payment_id: str
    invoice_id: str
    order_id: str
    amount: float = Field(ge=0)
    reason: str = ""
    claimed_sku: str | None = None
    claimed_qty: int = 0
    note: str = ""


class StockLine(Strict):
    line_no: int
    sku: str
    on_hand: int = Field(ge=0)
    forecast: int
    inbound_late: int = 0
    damaged: int = 0


class StockSnapshot(Strict):
    dc_id: str
    week_start: str
    lines: list[StockLine] = Field(min_length=1)


PAYLOADS: dict[str, type[Strict]] = {
    ORDERS: OrderDoc,
    SHIP_NOTICES: ShipNotice,
    INVOICES: Invoice,
    PAYMENTS: Payment,
    INVENTORY: StockSnapshot,
    CARRIER: CarrierUpdate,
}


class Event(Strict):
    event_id: str
    topic: str
    tenant_id: str
    event_ts: datetime
    payload: dict[str, Any]


class Approver(Strict):
    actor: str = Field(min_length=1)
    role: str = Field(min_length=1)


class ApprovedAction(Strict):
    """What the ERP is asked to do. It carries who approved it; the ERP refuses one that nobody did."""

    action_id: str
    tenant_id: str
    action: str
    payload: dict[str, Any]
    approved_by: list[Approver] = Field(min_length=1)


class DetectedException(Strict):
    exception_id: str
    tenant_id: str
    kind: ExceptionKind
    key: str  # what it is about: a shipment, a payment, an order line, or centre|sku|week
    detected_at: datetime  # event time, not wall clock, so a replay gives the same record
    order_id: str | None = None
    customer_id: str | None = None
    amount: float  # money at stake, computed by code
    severity: Literal["low", "medium", "high"]
    facts: dict[str, Any]
    source_event_ids: list[str]


def exception_id(kind: str, tenant_id: str, key: str) -> str:
    """The same problem always gets the same ID, so a replayed or repeated event cannot open a second case."""
    return "EX-" + hashlib.sha256(f"{kind}|{tenant_id}|{key}".encode()).hexdigest()[:10]
