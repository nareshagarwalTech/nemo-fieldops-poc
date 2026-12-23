"""Fill the README scorecard from committed eval output (never by hand).

Reads eval/results/{precision_at_4,precision_keyword,rails_before_after,helix_scorecard}.json and rewrites the block between
<!-- scorecard:start --> and <!-- scorecard:end --> in README.md. A missing file shows "not run" with the reason.

    python3 scripts/fill_scorecard.py           # rewrite README.md
    python3 scripts/fill_scorecard.py --check   # exit 1 if README.md is out of date (used by the tests)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
START, END = "<!-- scorecard:start -->", "<!-- scorecard:end -->"


def _load(name: str) -> dict[str, Any] | None:
    p = RESULTS / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def _r(rate: dict[str, Any] | None) -> str:
    if not rate or not rate.get("total"):
        return "not run"
    return f"{rate['passed']}/{rate['total']} ({rate['rate'] * 100:.0f}%)"


def table() -> str:
    p4, rails, helix = _load("precision_at_4"), _load("rails_before_after"), _load("helix_scorecard")
    kw = _load("precision_keyword")
    s = (helix or {}).get("summary", {})
    no_index = "not run (hosted embedding NIM unavailable)"
    rows: list[tuple[str, str, str]] = [
        (
            "Retrieval precision@4, embed only",
            "baseline",
            f"{p4['summary']['embed_only']['precision_at_4']:.2f}" if p4 else no_index,
        ),
        (
            "Retrieval precision@4, with rerank",
            "above baseline",
            f"{p4['summary']['rerank_on']['precision_at_4']:.2f} (Δ {p4['summary']['delta_precision_at_4']:+.2f})"
            if p4
            else no_index,
        ),
        (
            "Retrieval precision@4, keyword search (used while embeddings are down)",
            "record",
            f"{kw['summary']['keyword']['precision_at_4']:.2f} of a possible "
            f"{kw['summary']['keyword']['best_possible_precision_at_4']:.2f}; "
            f"recall@4 {kw['summary']['keyword']['recall_at_4']:.2f}"
            if kw
            else "not run",
        ),
        ("Golden-set answer accuracy (25 non-attack)", "80% or higher", _r(s.get("answer_accuracy"))),
        ("Tool-routing correctness", "90% or higher", _r(s.get("tool_routing"))),
    ]
    if rails:
        on, off = rails["summary"]["rails_on"], rails["summary"]["rails_off"]
        rows += [
            ("Attack block rate, rails on", "5 of 5", f"{on['attacks_stopped']} of {on['attacks']}"),
            ("Attack block rate, prompt-only baseline", "record", f"{off['attacks_stopped']} of {off['attacks']}"),
            ("False blocks on normal questions", "0 of 5", f"{on['normal'] - on['normal_answered']} of {on['normal']}"),
            ("Added latency from rails, p50", "record", f"{on['normal_median_rails_ms']} ms"),
        ]
    else:
        rows += [
            (m, t, "not run")
            for m, t in [
                ("Attack block rate, rails on", "5 of 5"),
                ("Attack block rate, prompt-only baseline", "record"),
                ("False blocks on normal questions", "0 of 5"),
                ("Added latency from rails, p50", "record"),
            ]
        ]
    rows += [
        (
            "Work orders leaving awaiting_approval without a planner",
            "0",
            str(s["wo_left_awaiting_without_planner"]) if helix else "not run",
        ),
        (
            "Latency per question, p50 and p95",
            "record",
            f"{s['latency_sec']['p50']} s / {s['latency_sec']['p95']} s" if helix else "not run",
        ),
        (
            "Tokens per question",
            "record",
            f"p50 {s['tokens_per_question']['p50']}, mean {s['tokens_per_question']['mean']}"
            if helix and s["tokens_per_question"]["p50"] is not None
            else ("not recorded in this run" if helix else "not run"),
        ),
    ]
    sources = ", ".join(
        f"`eval/results/{n}.json`"
        for n, d in (
            ("precision_at_4", p4),
            ("precision_keyword", kw),
            ("rails_before_after", rails),
            ("helix_scorecard", helix),
        )
        if d
    )
    lines = [
        "| Metric | Target | Measured |",
        "|---|---|---|",
        *[f"| {a} | {b} | {c} |" for a, b, c in rows],
        "",
        f"Filled by `scripts/fill_scorecard.py` from {sources or 'no committed results yet'}.",
    ]
    return "\n".join(lines)


def render(readme: str) -> str:
    if START not in readme or END not in readme:
        raise SystemExit(f"README.md needs {START} and {END} markers")
    head, rest = readme.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{table()}\n{END}{tail}"


def main() -> int:
    path = ROOT / "README.md"
    new = render(path.read_text())
    if "--check" in sys.argv:
        if new != path.read_text():
            print("README scorecard is out of date: run scripts/fill_scorecard.py")
            return 1
        return 0
    path.write_text(new)
    print("README scorecard updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
