"""The business rules of Exception Desk as plain functions: prices, late penalties, allocation and rescue options.

One copy, used by the seed generator (to derive expected answers), the detector, and later the reviewer's checks.
No model is involved in any of them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

PRICE_TOLERANCE = 0.005  # share of the contract price
SHORT_PAY_TOLERANCE = 1.00  # dollars
CREDIT_SECOND_APPROVER = 2_000.00  # above this a second role must approve
CREDIT_LIMIT = 5_000.00  # above this no credit memo may be drafted at all
EXPEDITE_DAYS, RESOURCE_DAYS = 2, 3  # days from the decision to arrival


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def contract_price(
    prices: list[dict[str, Any]], promotions: list[dict[str, Any]], tenant: str, sku: str, ordered: date, ships: date
) -> float:
    """The contract price valid on the order date, less the promotion discount if it ships in a promotion week."""
    row = next(p for p in prices if p["sku"] == sku and p["valid_from"] <= ordered.isoformat() <= p["valid_to"])
    week = week_start(ships).isoformat()
    promo = next(
        (p for p in promotions if (p["tenant_id"], p["sku"], p["week_start"]) == (tenant, sku, week)),
        None,
    )
    return round(row["unit_price"] * (1 - (promo["discount_pct"] / 100 if promo else 0)), 2)


def late_penalty(order_value: float, days_late: int, pct_per_day: float, cap_pct: float) -> float:
    return round(order_value * min(max(days_late, 0) * pct_per_day, cap_pct) / 100, 2)


@dataclass(frozen=True)
class Claim:
    customer_id: str
    priority: int
    fill_rate: float
    ordered: int


def allocate(stock: int, claims: list[Claim]) -> dict[str, int]:
    """Contract minimums first, in priority order; then what is left, in priority order, up to the quantity ordered."""
    ranked = sorted(claims, key=lambda c: (c.priority, c.customer_id))
    out = dict.fromkeys((c.customer_id for c in ranked), 0)
    for target in (lambda c: math.ceil(round(c.fill_rate * c.ordered, 6)), lambda c: c.ordered):
        for c in ranked:
            give = min(stock, max(target(c) - out[c.customer_id], 0))
            out[c.customer_id] += give
            stock -= give
    return out


@dataclass(frozen=True)
class Option:
    action: str  # expedite | resource | wait
    source_dc: str | None
    freight_cost: float
    penalty: float

    @property
    def total(self) -> float:
        return round(self.freight_cost + self.penalty, 2)


def rescue_options(
    *,
    cases: int,
    order_value: float,
    decided: date,
    eta: date,
    window_end: date,
    pct_per_day: float,
    cap_pct: float,
    expedite_per_case: float,
    transfer_per_case: dict[str, float],
) -> list[Option]:
    """Every way to handle a late shipment, cheapest first. `transfer_per_case` holds only centres with the stock."""

    def penalty(arrives: date) -> float:
        return late_penalty(order_value, (arrives - window_end).days, pct_per_day, cap_pct)

    found = [
        Option("wait", None, 0.0, penalty(eta)),
        Option("expedite", None, round(cases * expedite_per_case, 2), penalty(decided + timedelta(days=EXPEDITE_DAYS))),
    ]
    for dc, rate in sorted(transfer_per_case.items()):
        found.append(Option("resource", dc, round(cases * rate, 2), penalty(decided + timedelta(days=RESOURCE_DAYS))))
    return sorted(found, key=lambda o: (o.total, o.action, o.source_dc or ""))
