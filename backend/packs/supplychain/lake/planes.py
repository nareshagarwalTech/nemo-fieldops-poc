"""The data plane switch: the same named queries answered by the local mirror or by Databricks."""

from __future__ import annotations

import configparser
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import duckdb
import httpx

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


class DatabricksError(RuntimeError):
    """The warehouse refused or could not finish a statement."""


class Databricks:
    """The same tables in Unity Catalog, read through a SQL warehouse with the Statement Execution API."""

    name = "databricks"
    WAIT_SECONDS = 240  # a stopped serverless warehouse has to start first

    def __init__(self, client: httpx.Client, warehouse_id: str, catalog: str, schema: str) -> None:
        self.http, self.warehouse_id, self.catalog, self.schema = client, warehouse_id, catalog, schema

    @classmethod
    def from_env(cls) -> Databricks:
        """Sign in with DATABRICKS_HOST and DATABRICKS_TOKEN, or with a profile of ~/.databrickscfg."""
        client = databricks_client()
        warehouse = os.environ.get("DESK_WAREHOUSE_ID") or find_warehouse(client, "exceptiondesk")
        catalog, schema = os.environ.get("DESK_CATALOG", "workspace"), os.environ.get("DESK_SCHEMA", "exceptiondesk")
        return cls(client, warehouse, catalog, schema)

    def query(self, name: str, params: dict[str, Any], tenant_id: str, as_of: datetime) -> Rows:
        sql, values = bind(name, params, tenant_id, as_of)
        sql = re.sub(r"(?<!:):as_of\b", "CAST(:as_of AS TIMESTAMP_NTZ)", sql)
        with span("lake.query", plane=self.name, named_query=name, tenant_id=tenant_id) as s:
            found = self.execute(sql, values)
            s.set_attribute("fieldops.rows", len(found))
        return Rows(found[:LIMIT], len(found) > LIMIT)

    def execute(self, sql: str, values: dict[str, str]) -> list[dict[str, Any]]:
        body = {
            "statement": sql,
            "warehouse_id": self.warehouse_id,
            "catalog": self.catalog,
            "schema": self.schema,
            "parameters": [{"name": k, "value": v} for k, v in values.items()],
            "format": "JSON_ARRAY",
            "disposition": "INLINE",
            "wait_timeout": "50s",
        }
        reply = self._json(self.http.post("/api/2.0/sql/statements", json=body))
        give_up = time.monotonic() + self.WAIT_SECONDS
        while reply["status"]["state"] in ("PENDING", "RUNNING"):
            if time.monotonic() > give_up:
                self.http.post(f"/api/2.0/sql/statements/{reply['statement_id']}/cancel")
                raise DatabricksError("the warehouse did not answer in time")
            time.sleep(1)
            reply = self._json(self.http.get(f"/api/2.0/sql/statements/{reply['statement_id']}"))
        if reply["status"]["state"] != "SUCCEEDED":
            raise DatabricksError(str(reply["status"].get("error", {}).get("message", reply["status"]["state"])))
        if reply["manifest"].get("total_chunk_count", 1) > 1:
            raise DatabricksError("the answer is larger than one chunk; named queries never should be")
        columns = reply["manifest"]["schema"]["columns"]
        return [
            {c["name"]: typed(v, c["type_name"]) for c, v in zip(columns, row, strict=True)}
            for row in reply.get("result", {}).get("data_array") or []
        ]

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            raise DatabricksError(f"HTTP {response.status_code}: {response.text[:300]}")
        return dict(response.json())

    def close(self) -> None:
        self.http.close()


def typed(value: str | None, type_name: str) -> Any:
    """JSON_ARRAY sends every value as text. Turn it into what `normal` gives for the local mirror."""
    if value is None:
        return None
    if type_name in ("INT", "LONG", "SHORT", "BYTE"):
        return int(value)
    if type_name in ("DECIMAL", "DOUBLE", "FLOAT"):
        return float(value)
    if type_name.startswith("TIMESTAMP"):
        return normal(datetime.fromisoformat(value.removesuffix("Z")))
    return value


def databricks_client() -> httpx.Client:
    host, token = os.environ.get("DATABRICKS_HOST"), os.environ.get("DATABRICKS_TOKEN")
    if not (host and token):
        cfg = configparser.ConfigParser(default_section="")
        cfg.read(Path.home() / ".databrickscfg")
        profile = cfg[os.environ.get("DESK_DATABRICKS_PROFILE", "exceptiondesk")]
        host, token = profile["host"].strip(), profile["token"].strip()
    host = host if host.startswith("https://") else f"https://{host}"
    return httpx.Client(base_url=host, headers={"Authorization": f"Bearer {token}"}, timeout=90)


def find_warehouse(client: httpx.Client, name: str) -> str:
    listed = Databricks._json(client.get("/api/2.0/sql/warehouses")).get("warehouses", [])
    found = [w["id"] for w in listed if w["name"] == name]
    if len(found) != 1:
        raise DatabricksError(f"expected one SQL warehouse called {name}, found {len(found)}; run `make lake-deploy`")
    return str(found[0])


def write_reference(reference: Path, lake: Path) -> None:
    """Master data as Parquet beside the bronze files, ready to upload."""
    with duckdb.connect() as db:
        for table in REFERENCE_TABLES:
            folder = lake / f"ref_{table}"
            folder.mkdir(parents=True, exist_ok=True)
            db.execute(_reference_table(table), {"file": str(reference)})
            db.execute(f"COPY ref_{table} TO $path (FORMAT parquet)", {"path": str(folder / "all.parquet")})


def _reference_table(table: str) -> str:
    return (
        f"CREATE TABLE ref_{table} AS SELECT unnest(rows, recursive := true) FROM "  # noqa: S608
        f"(SELECT unnest({table}) AS rows FROM read_json($file, maximum_object_size = 50000000))"
    )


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
            db.execute(_reference_table(table), {"file": str(reference)})
        for sql in statements():
            db.execute(sql)
        bad = {}
        for x in EXPECTATIONS:
            row = db.execute(f"SELECT count(*) FROM {x.table} WHERE NOT coalesce({x.must_hold}, false)").fetchone()  # noqa: S608
            bad[x.name] = int(row[0]) if row else -1
    partial.replace(target)
    return bad
