"""The only questions an agent may ask of the data: named queries with typed parameters over gold tables.

There is no free-form SQL. Every query is limited to one tenant and to what was known at the case's "as of" time, and
returns at most LIMIT rows. `tenant_id` and `as_of` come from the run, never from the model.
"""

# ruff: noqa: S608 - every query is fixed text; callers can only supply bound parameters

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

LIMIT = 50


@dataclass(frozen=True)
class NamedQuery:
    name: str
    description: str
    params: dict[str, type]  # what the caller supplies
    sql: str

    @property
    def text(self) -> str:
        return f"{self.sql.strip()}\nLIMIT {LIMIT + 1}"


_KNOWN = "tenant_id = :tenant_id AND event_ts <= :as_of"

_QUERIES = [
    NamedQuery("order_lines", "All lines of one order with prices, dates, centre, customer and the order note.",
        {"order_id": str},
        f"""SELECT evidence_id, order_id, customer_id, customer_name, contract_id, dc_id, order_date, ship_date,
          delivery_date, note, line_no, sku, qty, unit_price, CAST(qty * unit_price AS DECIMAL(14, 2)) AS line_value
        FROM gold_order_lines WHERE {_KNOWN} AND order_id = :order_id ORDER BY line_no"""),
    NamedQuery("shipment_lines", "What the ship notice says left the centre for one order, with the carrier.",
        {"order_id": str},
        f"""SELECT evidence_id, shipment_id, order_id, carrier_id, event_ts, first_eta, line_no, sku, qty_shipped
        FROM gold_shipment_lines WHERE {_KNOWN} AND order_id = :order_id ORDER BY shipment_id, line_no"""),
    NamedQuery("carrier_updates", "Every carrier update for one order, latest first. The latest one counts.",
        {"order_id": str},
        f"""SELECT evidence_id, shipment_id, event_ts, status, eta, reason, note
        FROM gold_carrier_updates WHERE {_KNOWN} AND order_id = :order_id ORDER BY event_ts DESC, evidence_id DESC"""),
    NamedQuery("proof_of_delivery", "Cases the receiver signed for on one order. No rows means no proof on file.",
        {"order_id": str},
        f"""SELECT evidence_id, shipment_id, event_ts, line_no, sku, qty_received
        FROM gold_delivery_lines WHERE {_KNOWN} AND order_id = :order_id ORDER BY event_ts, evidence_id, line_no"""),
    NamedQuery("invoices_and_credits", "The invoice for one order and any credit already issued against it.",
        {"order_id": str},
        f"""SELECT evidence_id, invoice_id, order_id, kind, event_ts, amount
        FROM gold_invoices WHERE {_KNOWN} AND order_id = :order_id ORDER BY event_ts, evidence_id"""),
    NamedQuery("payments", "Payments for one order with the reason, claimed shortage and the customer's note.",
        {"order_id": str},
        f"""SELECT evidence_id, payment_id, invoice_id, event_ts, amount, reason, claimed_sku, claimed_qty, note
        FROM gold_payments WHERE {_KNOWN} AND order_id = :order_id ORDER BY event_ts, evidence_id"""),
    NamedQuery("contract_terms", "Priority, fill rate, delivery window, late penalty and claim window of a customer.",
        {"customer_id": str},
        """SELECT evidence_id, contract_id, customer_id, customer_name, priority, fill_rate_min, grace_days,
          late_pct_per_day, late_cap_pct, claim_window_days
        FROM gold_contract_terms WHERE tenant_id = :tenant_id AND customer_id = :customer_id ORDER BY contract_id"""),
    NamedQuery("contract_price", "The contract price of a product on an order date, and any promotion that applies.",
        {"contract_id": str, "sku": str, "order_date": date, "ship_date": date},
        """SELECT p.evidence_id, p.contract_id, p.sku, p.unit_price, p.valid_from, p.valid_to,
          m.evidence_id AS promotion_evidence_id, m.week_start AS promotion_week, m.discount_pct,
          CAST(round(p.unit_price * (1 - coalesce(m.discount_pct, 0) / 100), 2) AS DECIMAL(12, 2)) AS price_to_use
        FROM gold_contract_prices p
        LEFT JOIN gold_promotions m ON m.tenant_id = p.tenant_id AND m.sku = p.sku
          AND m.week_start = CAST(date_trunc('week', CAST(:ship_date AS DATE)) AS DATE)
        WHERE p.tenant_id = :tenant_id AND p.contract_id = :contract_id AND p.sku = :sku
          AND CAST(:order_date AS DATE) BETWEEN p.valid_from AND p.valid_to
        ORDER BY p.valid_from"""),
    NamedQuery("stock_position", "Stock, forecast, late inbound and damaged cases for a product at a centre in a week.",
        {"dc_id": str, "sku": str, "week_start": date},
        f"""SELECT evidence_id, dc_id, sku, week_start, event_ts, on_hand, forecast, inbound_late, damaged
        FROM gold_inventory WHERE {_KNOWN} AND dc_id = :dc_id AND sku = :sku
          AND week_start = CAST(:week_start AS DATE) ORDER BY event_ts, evidence_id"""),
    NamedQuery("open_demand", "Every open order line for a product at a centre in a week, with each customer's terms.",
        {"dc_id": str, "sku": str, "week_start": date},
        """SELECT o.evidence_id, o.order_id, o.line_no, o.customer_id, o.customer_name, o.qty, o.unit_price,
          t.contract_id, t.priority, t.fill_rate_min
        FROM gold_order_lines o JOIN gold_contract_terms t ON t.contract_id = o.contract_id
        WHERE o.tenant_id = :tenant_id AND o.event_ts <= :as_of AND o.dc_id = :dc_id AND o.sku = :sku
          AND o.ship_week = CAST(:week_start AS DATE) ORDER BY t.priority, o.customer_id, o.evidence_id"""),
    NamedQuery("rescue_sources", "Spare stock at the other centres for every line of an order, with the transfer cost.",
        {"order_id": str},
        f"""WITH known AS (SELECT * FROM gold_order_lines WHERE {_KNOWN}),
        demand AS (SELECT dc_id, sku, ship_week, sum(qty) AS needed FROM known GROUP BY dc_id, sku, ship_week)
        SELECT i.evidence_id, l.from_dc, o.sku, o.qty AS qty_needed, i.on_hand,
          CAST(coalesce(d.needed, 0) AS INT) AS open_orders,
          CAST(i.on_hand - coalesce(d.needed, 0) AS INT) AS spare, l.transfer_per_case
        FROM known o
        JOIN gold_transfer_lanes l ON l.to_dc = o.dc_id AND l.tenant_id = o.tenant_id
        JOIN gold_inventory i ON i.dc_id = l.from_dc AND i.sku = o.sku AND i.week_start = o.ship_week
          AND i.event_ts <= :as_of
        LEFT JOIN demand d ON d.dc_id = l.from_dc AND d.sku = o.sku AND d.ship_week = o.ship_week
        WHERE o.order_id = :order_id ORDER BY l.from_dc, o.sku"""),
    NamedQuery("expedite_rate", "The expedite cost per case of the carrier that has one order's shipment.",
        {"order_id": str},
        f"""SELECT DISTINCT c.evidence_id, c.carrier_id, c.name, c.expedite_per_case
        FROM gold_carriers c JOIN (SELECT carrier_id FROM gold_shipment_lines
          WHERE {_KNOWN} AND order_id = :order_id) s ON s.carrier_id = c.carrier_id ORDER BY c.carrier_id"""),
]  # fmt: skip
CATALOGUE = {q.name: q for q in _QUERIES}


class QueryRefusedError(ValueError):
    """The name or a parameter is not one the catalogue allows. The message is safe to show to a model."""


def bind(name: str, params: dict[str, Any], tenant_id: str, as_of: datetime) -> tuple[str, dict[str, str]]:
    """Check a request against the catalogue and return its SQL and text parameters."""
    q = CATALOGUE.get(name)
    if q is None:
        raise QueryRefusedError(f"unknown query {name!r}; choose one of: {', '.join(CATALOGUE)}")
    if set(params) != set(q.params):
        raise QueryRefusedError(f"{name} takes exactly: {', '.join(q.params)}")
    values: dict[str, str] = {}
    for key, kind in q.params.items():
        value = str(params[key])
        if kind is date:
            try:
                value = date.fromisoformat(value).isoformat()
            except ValueError as exc:
                raise QueryRefusedError(f"{key} must be a date like 2026-10-05") from exc
        elif not re.fullmatch(r"[A-Za-z0-9_\-#|]{1,64}", value):
            raise QueryRefusedError(f"{key} is not a valid ID")
        values[key] = value
    used = set(re.findall(r":([a-z_]+)", q.text))
    values |= {"tenant_id": tenant_id, "as_of": as_of.strftime("%Y-%m-%d %H:%M:%S")}
    return q.text, {k: v for k, v in values.items() if k in used}
