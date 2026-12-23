"""The data plane switch: the same named queries answered by the local mirror or by Databricks."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import duckdb

from core.tracing import span
from packs.supplychain.lake.catalogue import LIMIT, bind
from packs.supplychain.lake.model import EXPECTATIONS, REFERENCE_TABLES, statements


@dataclass(frozen=True)
class Rows:
    rows: list[dict[str, Any]]
    truncated: bool


class DataPlane(Protocol):
    name: str

    def query(self, name: str, params: dict[str, Any], tenant_id: str, as_of: datetime) -> Rows: ...


def normal(value: Any) -> Any:
    """One form for values from both planes: numbers as float or int, dates and times as ISO text."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%S")
    return value.isoformat() if isinstance(value, date) else value


class LocalMirror:
    """DuckDB tables built from the bronze Parquet files with the shared SQL model."""

    name = "local"

    def __init__(self, path: Path) -> None:
        self.db = duckdb.connect(str(path), read_only=True)
        self.lock = threading.Lock()

    def query(self, name: str, params: dict[str, Any], tenant_id: str, as_of: datetime) -> Rows:
        sql, values = bind(name, params, tenant_id, as_of)
        sql = re.sub(r"(?<!:):([a-z_]+)", r"$\1", sql).replace("$as_of", "CAST($as_of AS TIMESTAMP)")
        with span("lake.query", plane=self.name, named_query=name, tenant_id=tenant_id) as s, self.lock:
            cur = self.db.execute(sql, values)
            names = [c[0] for c in cur.description or []]
            found = [dict(zip(names, map(normal, r), strict=True)) for r in cur.fetchall()]
            s.set_attribute("fieldops.rows", len(found))
        return Rows(found[:LIMIT], len(found) > LIMIT)

    def close(self) -> None:
        self.db.close()


def build_mirror(lake: Path, reference: Path, target: Path) -> dict[str, int]:
    """Build silver and gold from bronze. Returns the number of bad rows for each expectation (all should be 0)."""
    partial = target.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    with span("lake.build_mirror"), duckdb.connect(str(partial)) as db:
        # Databricks has this function built in; DuckDB has the same thing under another name.
        db.execute("CREATE MACRO get_json_object(doc, path) AS json_extract_string(doc, path)")
        for table in ("bronze_events", "bronze_lines"):
            files = str(lake / table / "*.parquet")
            db.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet($files)", {"files": files})  # noqa: S608
        for table in REFERENCE_TABLES:
            db.execute(
                f"CREATE TABLE ref_{table} AS SELECT unnest(rows, recursive := true) FROM "  # noqa: S608
                f"(SELECT unnest({table}) AS rows FROM read_json($file, maximum_object_size = 50000000))",
                {"file": str(reference)},
            )
        for sql in statements():
            db.execute(sql)
        bad = {}
        for x in EXPECTATIONS:
            row = db.execute(f"SELECT count(*) FROM {x.table} WHERE NOT coalesce({x.must_hold}, false)").fetchone()  # noqa: S608
            bad[x.name] = int(row[0]) if row else -1
    partial.replace(target)
    return bad
