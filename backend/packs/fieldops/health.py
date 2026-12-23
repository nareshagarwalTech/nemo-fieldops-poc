"""Is FieldOps' data in place, and how to put it back to its seeded state."""

from __future__ import annotations

import shutil
from typing import Any

from packs.fieldops import cmms
from packs.fieldops.paths import cmms_path, data_dir, index_dir


def _work_orders() -> int:
    with cmms.connect() as con:
        return int(con.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0])


def health() -> tuple[bool, dict[str, Any]]:
    checks: dict[str, Any] = {}
    try:
        checks["cmms"] = _work_orders()
    except Exception as exc:  # health reports, never raises
        checks["cmms"] = f"error: {type(exc).__name__}"
    try:
        import lancedb

        from packs.fieldops.index import TABLE

        checks["index_chunks"] = lancedb.connect(str(index_dir())).open_table(TABLE).count_rows()
    except Exception as exc:
        checks["index_chunks"] = f"missing: {type(exc).__name__}"
    checks["manual_search"] = "vector" if isinstance(checks["index_chunks"], int) else "keyword"
    try:
        from packs.fieldops.keyword import keyword_table

        checks["keyword_passages"] = keyword_table(data_dir() / "manuals").count_rows()
    except Exception as exc:
        checks["keyword_passages"] = f"error: {type(exc).__name__}"
    return isinstance(checks["cmms"], int), checks


def reset_cmms() -> int:
    """Restore the mock CMMS to its seed (drafts and approvals are discarded). Returns the work-order count."""
    shutil.copyfile(data_dir() / "cmms.sqlite", cmms_path())
    return _work_orders()
