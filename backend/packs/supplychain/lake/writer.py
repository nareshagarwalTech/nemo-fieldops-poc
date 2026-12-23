"""The lake writer: batches events from the log into bronze Parquet files.

A file is named after the exact messages in it, so writing the same batch twice gives one file. Different batches can
still overlap after a restart; the silver step drops repeated events.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb

from core.bus import Consumer, Message
from core.tracing import span
from packs.supplychain import events as ev
from packs.supplychain.detector import parse

EVENT_COLUMNS = "event_id VARCHAR, topic VARCHAR, tenant_id VARCHAR, event_ts TIMESTAMP, payload VARCHAR"
LINE_COLUMNS = "event_id VARCHAR, line_no INTEGER, line VARCHAR"


def write_events(lake: Path, events: list[ev.Event], name: str) -> None:
    """Write one bronze batch: whole payloads in one file, their lines in another."""
    whole, lines = [], []
    for e in events:
        ts = e.event_ts.strftime("%Y-%m-%d %H:%M:%S")
        whole.append((e.event_id, e.topic, e.tenant_id, ts, _json(e.payload)))
        lines += [(e.event_id, x["line_no"], _json(x)) for x in e.payload.get("lines", [])]
    _parquet(lake / "bronze_events" / f"{name}.parquet", EVENT_COLUMNS, whole)
    if lines:
        _parquet(lake / "bronze_lines" / f"{name}.parquet", LINE_COLUMNS, lines)


def write_batch(consumer: Consumer, lake: Path) -> int:
    """Read a batch, store it, then commit offsets. Bad messages are the detector's to dead-letter, so skip them."""
    batch = consumer.poll()
    if not batch:
        return 0
    with span("lake.write_batch", events=len(batch)):
        good = []
        for m in batch:
            try:
                good.append(parse(m))
            except (ValueError, KeyError):
                continue
        if good:
            write_events(lake, good, _name(batch))
        consumer.commit()
    return len(batch)


def _name(batch: list[Message]) -> str:
    ids = "|".join(f"{m.topic}/{m.partition}/{m.offset}" for m in batch)
    return f"batch-{hashlib.sha256(ids.encode()).hexdigest()[:16]}"


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _parquet(path: Path, columns: str, rows: list[tuple[Any, ...]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    with duckdb.connect() as db:
        db.execute(f"CREATE TABLE t ({columns})")
        marks = ",".join("?" * len(rows[0]))
        db.executemany(f"INSERT INTO t VALUES ({marks})", rows)  # noqa: S608 - only question marks
        db.execute("COPY t TO $path (FORMAT parquet)", {"path": str(partial)})
    partial.replace(path)  # readers never see half a file
