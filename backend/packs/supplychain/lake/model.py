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
    Expectation("every payment points at an invoice", "gold_payment_links", "found_invoice_id IS NOT NULL"),
    Expectation("stock is not negative", "gold_inventory", "on_hand >= 0 AND inbound_late >= 0 AND damaged >= 0"),
    Expectation("contract terms are in range", "gold_contract_terms",
                "priority BETWEEN 1 AND 3 AND fill_rate_min BETWEEN 0 AND 1"),
)  # fmt: skip


def pipeline_sql() -> str:
    """The same model as a Databricks declarative pipeline, where a broken expectation stops the update."""
    # Event times have no time zone. Delta stores that type only in tables that declare it.
    props = "\nTBLPROPERTIES ('delta.feature.timestampNtz' = 'supported')"
    out = ["-- Generated from backend/packs/supplychain/lake/model.sql by `make lake-sql`. Do not edit."]
    sources = ["bronze_events", "bronze_lines", *(f"ref_{t}" for t in REFERENCE_TABLES)]
    out += [
        f"CREATE OR REFRESH MATERIALIZED VIEW {t}{props} AS\n"
        f"SELECT * EXCEPT (_rescued_data) FROM read_files('${{landing}}/{t}', format => 'parquet');"
        for t in sources
    ]
    for sql in statements():
        head, body = sql.split(" AS\n", 1)
        table = head.removeprefix("CREATE OR REPLACE TABLE ")
        checks = ",\n".join(
            f"  CONSTRAINT `{x.name}` EXPECT ({x.must_hold}) ON VIOLATION FAIL UPDATE"
            for x in EXPECTATIONS
            if x.table == table
        )
        rules = f" (\n{checks}\n)" if checks else ""
        out.append(f"CREATE OR REFRESH MATERIALIZED VIEW {table}{rules}{props} AS\n{body};")
    return "\n\n".join(out) + "\n"


if __name__ == "__main__":
    print(pipeline_sql(), end="")
