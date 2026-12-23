"""Load the seeded events into Databricks, build the tables there, and compare both data planes.

Needs `make lake-deploy` and a Databricks sign-in. Solves all 60 golden cases on the local mirror, repeats every named
query it asked on Databricks, and compares the rows. Also reads the pipeline's own record of its data expectations.

    backend/.venv/bin/python eval/desk_planes.py             # upload, build, compare
    backend/.venv/bin/python eval/desk_planes.py --compare   # compare only
Writes eval/results/desk_planes.json. Exits 1 on any difference or failed expectation.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from core.tracing import setup, span  # noqa: E402
from packs.supplychain.lake.catalogue import CATALOGUE  # noqa: E402
from packs.supplychain.lake.model import EXPECTATIONS  # noqa: E402
from packs.supplychain.lake.planes import Databricks, DatabricksError, Rows, write_reference  # noqa: E402
from tests.desk import make_desk  # noqa: E402
from tests.test_desk_lake import solve  # noqa: E402


class Recorder:
    """Passes queries to the local mirror and remembers each one with its answer."""

    def __init__(self, inner: Any) -> None:
        self.inner, self.seen = inner, {}

    def query(self, name: str, params: dict[str, Any], tenant_id: str, as_of: Any) -> Rows:
        rows = self.inner.query(name, params, tenant_id, as_of)
        self.seen[json.dumps([name, params, tenant_id, str(as_of)], default=str)] = (
            (name, params, tenant_id, as_of),
            rows,
        )
        return rows


def upload(lake: Databricks, folder: Path) -> int:
    """Replace the landing files. The Files API takes the raw bytes at the target path."""
    root = f"/Volumes/{lake.catalog}/{lake.schema}/landing"
    files = sorted(folder.rglob("*.parquet"))
    for table in sorted({f.parent.name for f in files}):
        listed = lake.http.get(f"/api/2.0/fs/directories{root}/{table}")
        keep = {f.name for f in files if f.parent.name == table}
        for old in listed.json().get("contents", []) if listed.status_code == 200 else []:
            if old["name"] not in keep:
                lake.http.delete(f"/api/2.0/fs/files{old['path']}").raise_for_status()
    for f in files:
        url = f"/api/2.0/fs/files{root}/{f.parent.name}/{f.name}"
        lake.http.put(url, params={"overwrite": "true"}, content=f.read_bytes()).raise_for_status()
    return len(files)


def run_pipeline(lake: Databricks) -> tuple[str, dict[str, dict[str, int]]]:
    """Run one full update and return its state with the passed and failed counts of each expectation."""
    found = lake.http.get("/api/2.0/pipelines", params={"filter": "name LIKE 'exceptiondesk'"}).json()["statuses"]
    pipeline = found[0]["pipeline_id"]
    started = lake.http.post(f"/api/2.0/pipelines/{pipeline}/updates", json={"full_refresh": True})
    started.raise_for_status()
    update = started.json()["update_id"]
    give_up = time.monotonic() + 1200
    while True:
        state = lake.http.get(f"/api/2.0/pipelines/{pipeline}/updates/{update}").json()["update"]["state"]
        if state in ("COMPLETED", "FAILED", "CANCELED"):
            break
        if time.monotonic() > give_up:
            lake.http.post(f"/api/2.0/pipelines/{pipeline}/stop")
            raise DatabricksError("the pipeline did not finish in 20 minutes, so it was told to stop")
        time.sleep(5)
    checks: dict[str, dict[str, int]] = {}
    query: dict[str, Any] = {"max_results": 250}
    while True:
        page = lake.http.get(f"/api/2.0/pipelines/{pipeline}/events", params=query).json()
        for e in page.get("events", []):
            if e.get("origin", {}).get("update_id") != update:
                continue
            if e.get("level") == "ERROR":
                print("ERROR", e.get("message", "")[:1500])
            quality = (e.get("details", {}).get("flow_progress") or {}).get("data_quality") or {}
            for x in quality.get("expectations", []):
                checks[x["name"]] = {"passed": x["passed_records"], "failed": x["failed_records"]}
        if not page.get("next_page_token"):
            return state, checks
        query = {"max_results": 250, "page_token": page["next_page_token"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compare", action="store_true", help="use the tables already in Databricks")
    args = ap.parse_args()
    setup("exceptiondesk-planes")
    lake = Databricks.from_env()
    result: dict[str, Any] = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with tempfile.TemporaryDirectory() as tmp, span("desk.compare_planes"):
        desk = make_desk(Path(tmp))
        if not args.compare:
            write_reference(desk.data / "reference.json", Path(tmp) / "lake")
            result["files_uploaded"] = upload(lake, Path(tmp) / "lake")
            begun = time.monotonic()
            result["pipeline_state"], result["expectations"] = run_pipeline(lake)
            result["pipeline_seconds"] = round(time.monotonic() - begun)
            if result["pipeline_state"] != "COMPLETED":
                print(json.dumps(result, indent=2))
                return 1
        recorder = Recorder(desk.mirror)
        desk.mirror = recorder  # type: ignore[assignment]
        for case in desk.cases:
            solve(desk, case)
        asked = list(recorder.seen.values())
        lake.query(*asked[0][0])  # start the warehouse once, not eight times at once
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda a: lake.query(*a[0]), asked))
    different = [
        {"query": a[0][0], "params": a[0][1], "local": a[1].rows[:3], "databricks": b.rows[:3]}
        for a, b in zip(asked, answers, strict=True)
        if a[1] != b
    ]
    result |= {
        "queries_compared": len(asked),
        "rows_compared": sum(len(a[1].rows) for a in asked),
        "by_query": dict(sorted(Counter(a[0][0] for a in asked).items())),
        "never_asked": sorted(set(CATALOGUE) - {a[0][0] for a in asked}),
        "different": len(different),
        "examples": different[:5],
    }
    unsure = {} if args.compare else {x.name for x in EXPECTATIONS} - set(result["expectations"])
    result["expectations_not_reported"] = sorted(unsure)
    failed = [k for k, v in result.get("expectations", {}).items() if v["failed"]]
    out = REPO / "eval" / "results" / "desk_planes.json"
    if not args.compare:
        out.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(json.dumps(result, indent=2, default=str))
    return int(bool(different or failed or unsure or result["never_asked"]))


if __name__ == "__main__":
    sys.exit(main())
