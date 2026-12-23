"""Splits the SQL model into statements, and lists the data expectations that every build must pass."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

REFERENCE_TABLES = (
    "customers",
    "contracts",
    "contract_prices",
    "promotions",
    "carriers",
    "transfer_lanes",
)


def statements() -> list[str]:
    text = (Path(__file__).with_name("model.sql")).read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))
    return [s.strip() for s in code.split(";") if s.strip()]


@dataclass(frozen=True)
class Expectation:
    name: str
    table: str
    must_hold: str  # true for every good row


EXPECTATIONS = (
    Expectation("events have an ID, a tenant and a time", "silver_events",
                "event_id IS NOT NULL AND tenant_id IN ('harrowfen', 'pellbrook') AND event_ts IS NOT NULL"),
    Expectation("order lines have a positive quantity and price", "gold_order_lines", "qty > 0 AND unit_price > 0"),
    Expectation("orders ship before they are due", "gold_order_lines",
                "order_date <= ship_date AND ship_date <= delivery_date"),
    Expectation("shipped quantities are not negative", "gold_shipment_lines", "qty_shipped >= 0"),
    Expectation("received quantities are not negative", "gold_delivery_lines", "qty_received >= 0"),
    Expectation("carrier updates name a shipment and a date", "gold_carrier_updates",
                "shipment_id IS NOT NULL AND eta IS NOT NULL"),
    Expectation("invoices and credits have a positive amount", "gold_invoices",
                "amount > 0 AND kind IN ('invoice', 'credit')"),
    Expectation("every payment points at an invoice", "gold_payments",
                "invoice_id IN (SELECT invoice_id FROM gold_invoices WHERE kind = 'invoice')"),
    Expectation("stock is not negative", "gold_inventory", "on_hand >= 0 AND inbound_late >= 0 AND damaged >= 0"),
    Expectation("contract terms are in range", "gold_contract_terms",
                "priority BETWEEN 1 AND 3 AND fill_rate_min BETWEEN 0 AND 1"),
)  # fmt: skip
