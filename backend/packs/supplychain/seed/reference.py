"""Master data: tenants, customers, contracts, prices, products, centres, carriers.

Every company name is invented. Each was searched on 2026-12-22 and no company of that name came up.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

T0 = date(2026, 9, 21)  # a Monday
DAYS = 90
PRICE_CHANGE = date(2026, 10, 1)

TENANTS = [
    {"tenant_id": "harrowfen", "name": "Harrowfen Supply", "size": "large"},
    {"tenant_id": "pellbrook", "name": "Pellbrook Wholesale", "size": "small"},
]
CENTRES = [
    {"dc_id": "HF-DC1", "tenant_id": "harrowfen", "name": "Harrowfen North"},
    {"dc_id": "HF-DC2", "tenant_id": "harrowfen", "name": "Harrowfen Central"},
    {"dc_id": "HF-DC3", "tenant_id": "harrowfen", "name": "Harrowfen South"},
    {"dc_id": "PB-DC1", "tenant_id": "pellbrook", "name": "Pellbrook East"},
    {"dc_id": "PB-DC2", "tenant_id": "pellbrook", "name": "Pellbrook West"},
]
# name, tenant, priority, minimum fill rate, grace days, late % a day, late cap %, claim window days, discount
_CUSTOMERS = [
    ("Oakvane", "harrowfen", 1, 0.97, 1, 2.5, 12, 35, 0.12),
    ("Brindlecove", "harrowfen", 1, 0.95, 0, 2.0, 10, 30, 0.11),
    ("Kestrelby", "harrowfen", 2, 0.92, 1, 2.0, 10, 35, 0.09),
    ("Wexmoor Markets", "harrowfen", 2, 0.90, 2, 1.5, 9, 40, 0.08),
    ("Dunlarrow", "harrowfen", 2, 0.90, 1, 2.0, 10, 35, 0.08),
    ("Fennimarsh", "harrowfen", 3, 0.80, 2, 1.5, 8, 30, 0.05),
    ("Quorndale", "harrowfen", 3, 0.80, 1, 1.5, 8, 30, 0.05),
    ("Larkhollow Stores", "harrowfen", 3, 0.75, 2, 1.0, 8, 30, 0.04),
    ("Mistrow", "pellbrook", 1, 0.95, 1, 2.5, 12, 35, 0.10),
    ("Vantorrey", "pellbrook", 2, 0.90, 1, 2.0, 10, 35, 0.07),
    ("Ostravane", "pellbrook", 3, 0.80, 2, 1.5, 8, 30, 0.04),
]
CARRIERS = [
    {"carrier_id": "TGF", "name": "Tullgate Freight", "expedite_per_case": 0.95},
    {"carrier_id": "CRW", "name": "Corrowmere", "expedite_per_case": 1.10},
    {"carrier_id": "SKW", "name": "Skelderway", "expedite_per_case": 1.25},
]
_PRODUCTS: list[tuple[str, float]] = [
    ("Kitchen roll, 12 pack", 14.40), ("Bath tissue, 24 pack", 21.60), ("Facial tissue, 36 box", 25.20),
    ("Dish soap, 12 x 500 ml", 18.00), ("Laundry liquid, 6 x 2 l", 34.80), ("Laundry pods, 8 x 30", 42.00),
    ("Surface cleaner, 12 x 750 ml", 22.80), ("Glass cleaner, 12 x 500 ml", 19.20), ("Bin liners, 20 roll", 16.00),
    ("Food wrap, 24 roll", 26.40), ("Foil, 24 roll", 31.20), ("Sponges, 48 pack", 15.60),
    ("Hand soap, 12 x 250 ml", 17.40), ("Shampoo, 12 x 400 ml", 33.60), ("Toothpaste, 24 x 75 ml", 36.00),
    ("Batteries AA, 24 x 8", 48.00), ("Candles, 12 pack", 20.40), ("Air freshener, 12 pack", 23.40),
]  # fmt: skip
SMALL_RANGE = 10  # the small tenant stocks the first ten products


def skus(tenant: str) -> list[str]:
    n = len(_PRODUCTS) if tenant == "harrowfen" else SMALL_RANGE
    return [f"SKU-{i + 1:03d}" for i in range(n)]


def build_reference(rng: random.Random) -> dict[str, list[dict[str, Any]]]:
    products: list[dict[str, Any]] = [
        {"sku": f"SKU-{i + 1:03d}", "name": name, "list_price": price} for i, (name, price) in enumerate(_PRODUCTS)
    ]
    customers, contracts, prices = [], [], []
    count: dict[str, int] = {}
    for name, tenant, priority, fill, grace, late, cap, claim, discount in _CUSTOMERS:
        count[tenant] = count.get(tenant, 0) + 1
        code = f"{'HF' if tenant == 'harrowfen' else 'PB'}-{count[tenant]:02d}"
        homes = [c["dc_id"] for c in CENTRES if c["tenant_id"] == tenant]
        customers.append(
            {
                "customer_id": f"CU-{code}",
                "tenant_id": tenant,
                "name": name,
                "home_dc": homes[(count[tenant] - 1) % len(homes)],
                "contract_id": f"CTR-{code}",
            }
        )
        contracts.append(
            {
                "contract_id": f"CTR-{code}",
                "tenant_id": tenant,
                "customer_id": f"CU-{code}",
                "priority": priority,
                "fill_rate_min": fill,
                "grace_days": grace,
                "late_pct_per_day": late,
                "late_cap_pct": float(cap),
                "claim_window_days": claim,
            }
        )
        for p in products:
            if p["sku"] not in skus(tenant):
                continue
            now = round(p["list_price"] * (1 - discount), 2)
            before = round(now * (1 - rng.choice([0.03, 0.04, 0.05])), 2)
            for price, start, end in (
                (before, date(2025, 10, 1), PRICE_CHANGE - timedelta(days=1)),
                (now, PRICE_CHANGE, date(2027, 9, 30)),
            ):
                prices.append(
                    {
                        "contract_id": f"CTR-{code}",
                        "tenant_id": tenant,
                        "sku": p["sku"],
                        "unit_price": price,
                        "valid_from": start.isoformat(),
                        "valid_to": end.isoformat(),
                    }
                )
    lanes = [
        {"tenant_id": a["tenant_id"], "from_dc": a["dc_id"], "to_dc": b["dc_id"], "transfer_per_case": rate}
        for a in CENTRES
        for b in CENTRES
        if a["tenant_id"] == b["tenant_id"] and a != b
        for rate in [rng.choice([0.55, 0.65, 0.75])]
    ]
    return {
        "tenants": TENANTS,
        "centres": CENTRES,
        "customers": customers,
        "contracts": contracts,
        "contract_prices": prices,
        "products": products,
        "carriers": CARRIERS,
        "transfer_lanes": lanes,
    }
