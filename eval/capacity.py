"""How many workers, model requests and GPUs for N exceptions an hour, from measured inputs only.

    cd backend && .venv/bin/python ../eval/capacity.py            # prints the tables
    cd backend && .venv/bin/python ../eval/capacity.py --write    # and puts them into docs/CAPACITY.md

An input that was not measured is shown as "not measured", and nothing is worked out from it.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "eval" / "results"
DOC = REPO / "docs" / "CAPACITY.md"
START, END = "<!-- capacity:start -->", "<!-- capacity:end -->"
PER_HOUR = (60, 600, 6000)
SPARE = 0.7  # plan to use 70% of what was measured
HOSTED_PER_MINUTE = 40  # reported by users of the free key, not measured by us


def read(path: str) -> dict[str, Any] | None:
    file = RESULTS / path
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


def inputs() -> dict[str, Any]:
    desk, limit, serving = read("desk/scorecard.json"), read("scale/limit.json"), read("lab/serving/summary.json")
    if desk is None or limit is None:
        raise SystemExit("run the evaluation and the limit experiment first")
    good = [s for s in limit["result"]["steps"] if s["kept_up"]][-1]
    best = max((r for r in serving["rows"] if r["server"] != "hosted"), key=lambda r: r["output_tokens_per_second"]) if serving else None  # fmt: skip
    return {
        "calls_per_case": desk["summary"]["model_calls_mean"],
        "input_tokens": desk["summary"]["tokens_per_case"]["input_mean"],
        "output_tokens": desk["summary"]["tokens_per_case"]["output_mean"],
        "cases_per_worker_minute": round(good["finished_per_minute"] / good["workers"], 2),
        "measured_at": {"cases_per_minute": good["finished_per_minute"], "workers": good["workers"]},
        "cpu_millis_per_worker": round(good["cpu_millis"].get("worker", 0) / good["workers"]) or None,
        "output_tokens_per_gpu_second": best["output_tokens_per_second"] if best else None,
    }


def plan(per_hour: float, m: dict[str, Any]) -> dict[str, Any]:
    per_minute = per_hour / 60
    rate, gpu = m["cases_per_worker_minute"], m["output_tokens_per_gpu_second"]
    requests = per_minute * m["calls_per_case"]
    return {
        "per_hour": per_hour,
        "workers": math.ceil(per_minute / (rate * SPARE)),
        "requests_per_minute": round(requests, 1),
        "input_tokens_per_minute": round(per_minute * m["input_tokens"]),
        "output_tokens_per_minute": round(per_minute * m["output_tokens"]),
        "gpus": math.ceil(per_minute * m["output_tokens"] / 60 / (gpu * SPARE)) if gpu else None,
        "times_the_free_key": round(requests / HOSTED_PER_MINUTE, 1),
    }


def text(m: dict[str, Any]) -> str:
    at = m["measured_at"]
    rows = [
        ("Model calls for one case", f"{m['calls_per_case']:,}", "`eval/results/desk/scorecard.json`"),
        ("Tokens for one case, in and out", f"{m['input_tokens']:,} and {m['output_tokens']:,}", "the same file"),
        (
            "Cases one worker finishes in a minute",
            f"{m['cases_per_worker_minute']} ({at['cases_per_minute']} a minute with {at['workers']} workers)",
            "`eval/results/scale/limit.json`",
        ),
        ("Processor use of one worker", f"{m['cpu_millis_per_worker'] or 'not measured'} thousandths of a core", "the same file"),
        (
            "Output tokens a second from one GPU",
            f"{m['output_tokens_per_gpu_second'] or 'not measured'}",
            "the GPU session (`docs/GPU_SESSION.md`)",
        ),
    ]  # fmt: skip
    lines = ["| Measured input | Value | From |", "|---|---|---|", *(f"| {a} | {b} | {c} |" for a, b, c in rows), ""]
    lines += ["| Exceptions an hour | Workers | Model requests a minute | Tokens in and out a minute | GPUs | Times the free key |",
              "|---|---|---|---|---|---|"]  # fmt: skip
    for p in (plan(n, m) for n in PER_HOUR):
        lines.append(
            f"| {p['per_hour']:,} | {p['workers']} | {p['requests_per_minute']:,} | {p['input_tokens_per_minute']:,} and "
            f"{p['output_tokens_per_minute']:,} | {p['gpus'] or 'not measured'} | {p['times_the_free_key']} |"
        )
    first = HOSTED_PER_MINUTE / m["calls_per_case"] * 60
    lines += ["", f"**What gives first:** the model's request limit. At about {HOSTED_PER_MINUTE} requests a minute, the free "
              f"key is full at {first:,.0f} exceptions an hour, which {plan(first, m)['workers']} worker(s) can carry."]  # fmt: skip
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    made = text(inputs())
    print(made)
    if ap.parse_args().write:
        old = DOC.read_text(encoding="utf-8")
        DOC.write_text(re.sub(re.escape(START) + ".*?" + re.escape(END), lambda _: f"{START}\n{made}\n{END}", old, flags=re.S))
