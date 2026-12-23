"""Turn the seeded world into the event stream, in time order."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from packs.supplychain import events as ev
from packs.supplychain.seed.world import END, World

Raw = tuple[datetime, str, str, dict[str, Any]]


def build_events(world: World) -> list[ev.Event]:
    raw: list[Raw] = []
    for o in world.orders:
        priced = [{"line_no": i + 1, "sku": x.sku, "qty": x.qty, "unit_price": x.price} for i, x in enumerate(o.lines)]
        raw.append(
            (o.ts, ev.ORDERS, o.tenant, {
                "order_id": o.order_id, "customer_id": o.customer["customer_id"],
                "contract_id": o.contract["contract_id"], "dc_id": o.dc, "order_date": o.ts.date().isoformat(),
                "ship_date": o.ships.isoformat(), "delivery_date": o.delivers.isoformat(), "note": o.note,
                "lines": priced,
            })
        )  # fmt: skip
        if o.shipped_ts:
            lines = [{"line_no": i + 1, "sku": x.sku, "qty": o.shipped[x.sku]} for i, x in enumerate(o.lines)]
            raw.append(
                (o.shipped_ts, ev.SHIP_NOTICES, o.tenant, {
                    "shipment_id": o.shipment_id, "order_id": o.order_id, "carrier_id": o.carrier,
                    "eta": o.delivers.isoformat(), "lines": lines,
                })
            )  # fmt: skip
        for u in o.updates:
            got = u["received"] or {}
            raw.append(
                (u["ts"], ev.CARRIER, o.tenant, {
                    "shipment_id": o.shipment_id, "order_id": o.order_id, "status": u["status"],
                    "eta": u["eta"].isoformat(), "reason": u["reason"], "note": u["note"],
                    "lines": [
                        {"line_no": i + 1, "sku": x.sku, "qty": got[x.sku]} for i, x in enumerate(o.lines) if got
                    ],
                })
            )  # fmt: skip
        if o.invoice_ts:
            base = {"invoice_id": o.invoice_id, "order_id": o.order_id}
            raw.append((o.invoice_ts, ev.INVOICES, o.tenant, base | {"amount": o.value, "lines": priced}))
            if o.credit:
                raw.append((o.credit[0], ev.INVOICES, o.tenant, base | {"kind": "credit", "amount": o.credit[1]}))
        if p := o.payment:
            fields = ("amount", "reason", "claimed_sku", "claimed_qty", "note")
            raw.append(
                (p["ts"], ev.PAYMENTS, o.tenant, {
                    "payment_id": o.payment_id, "invoice_id": o.invoice_id, "order_id": o.order_id,
                } | {k: p[k] for k in fields})
            )  # fmt: skip
    stock: dict[tuple[datetime, str, str, str], list[dict[str, Any]]] = {}
    for s in world.snapshots:
        rows = stock.setdefault((s["ts"], s["tenant_id"], s["dc_id"], s["week_start"]), [])
        fields = ("sku", "on_hand", "forecast", "inbound_late", "damaged")
        rows.append({"line_no": len(rows) + 1} | {k: s[k] for k in fields})
    for (ts, tenant, dc, week), rows in stock.items():
        raw.append((ts, ev.INVENTORY, tenant, {"dc_id": dc, "week_start": week, "lines": rows}))
    raw = [r for r in raw if r[0] < END]
    raw.sort(key=lambda r: (r[0], r[1], r[2], str(sorted(r[3].items(), key=lambda kv: kv[0]))))
    return [
        ev.Event(
            event_id=f"evt-{i + 1:06d}",
            topic=topic,
            tenant_id=tenant,
            event_ts=ts,
            payload=ev.PAYLOADS[topic].model_validate(body).model_dump(),
        )
        for i, (ts, topic, tenant, body) in enumerate(raw)
    ]
