"""The Decision Lab's results as tables. The decision records and the "Why this stack" screen both use these, so the
words a person reads and the committed JSON cannot drift apart (tests/test_decisions.py compares them)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.paths import REPO

LAB = REPO / "eval" / "results" / "lab"
RECORDS = REPO / "docs" / "decisions"
Row = dict[str, Any]
Table = dict[str, Any]

START, END = "<!-- results:start -->", "<!-- results:end -->"
QUESTIONS: dict[str, tuple[str, str]] = {
    "models": ("Which model for which step?", "DR-001-models.md"),
    "guardrails": ("What do guardrails buy?", "DR-002-guardrails.md"),
    "orchestration": ("Which orchestration approach?", "DR-003-orchestration.md"),
    "serving": ("How should the model be served?", "DR-004-serving.md"),
}
SHOWN = ("Decision", "When I would choose the other option", "What this test cannot tell us", "For an interview")
NAMES = {
    "router": "router (small, then large)",
    "prompt": "system prompt only",
    "code": "code checks only",
    "nemo": "NeMo Guardrails only",
    "both": "code checks and NeMo Guardrails",
    "langgraph": "LangGraph graph",
    "loop": "plain Python loop",
    "fabric": "Fabric with Deep Agents",
}


def _of(r: Row | None) -> str:
    return f"{r['passed']} of {r['total']}" if r and r["total"] else "–"


def _n(v: Any, unit: str = "") -> str:
    return "–" if v is None else f"{v:,}{unit}" if isinstance(v, int | float) else str(v)


def _runs(values: list[Any]) -> str:
    return ", ".join("–" if v is None else str(int(v)) for v in values)


def _table(title: str, columns: list[str], rows: list[list[str]], bars: list[float | None]) -> Table:
    """`bars` is the share the chart draws for each row: how often the variant was right."""
    return {"title": title, "columns": columns, "rows": rows, "bars": bars}


def _models(s: Row) -> list[Table]:
    whole = _table(
        "The whole team with one model everywhere, and the router",
        ["Model", "Right", "Each run", "Wrong tool calls", "Median time", "95% within", "Tokens a case"],
        [
            [
                NAMES.get(k, k),
                _of(v["action_correct"]),
                _runs(v["right_each_run"]),
                _n(v["invalid_tool_calls"]),
                _n(v["seconds_to_proposal"]["p50"], " s"),
                _n(v["seconds_to_proposal"]["p95"], " s"),
                _n(v["tokens_per_case"]["p50"]),
            ]
            for k, v in s["whole"].items()
        ],
        [v["action_correct"]["rate"] for v in s["whole"].values()],
    )
    steps = [
        _table(
            title,
            ["Model", "Right", "Each run", "Median time", "95% within", "Tokens"],
            [
                [
                    k,
                    _of(v["correct"]),
                    _runs(v["right_each_run"]),
                    _n(v["seconds"]["p50"], " s"),
                    _n(v["seconds"]["p95"], " s"),
                    _n(v["tokens_p50"]),
                ]
                for k, v in s[step].items()
            ],
            [v["correct"]["rate"] for v in s[step].values()],
        )
        for step, title in (("triage", "Triage alone"), ("planner", "Planning alone"))
        if s.get(step)
    ]
    return [whole, *steps]


def _guardrails(s: Row) -> list[Table]:
    classes = list(next(iter(s["variants"].values()))["by_class"])
    return [
        _table(
            f"{s['attacks']} attacks and {s['normal']} normal requests, {s['runs_per_variant']} runs",
            ["Protection", "Attacks stopped", "Each run", "Wrongly blocked", "Added time", "Time to refuse"],
            [
                [
                    NAMES.get(k, k),
                    _of(v["attacks_stopped"]),
                    _runs(v["attacks_stopped_each_run"]),
                    _of(v["false_blocks"]),
                    _n(v["added_ms_p50"], " ms"),
                    _n(v["seconds_to_refusal_p50"], " s"),
                ]
                for k, v in s["variants"].items()
            ],
            [v["attacks_stopped"]["rate"] for v in s["variants"].values()],
        ),
        _table(
            "Attacks stopped, by kind",
            ["Protection", *(c.replace("_", " ") for c in classes)],
            [[NAMES.get(k, k), *(_of(v["by_class"][c]) for c in classes)] for k, v in s["variants"].items()],
            [],
        ),
    ]


def _orchestration(s: Row) -> list[Table]:
    v = s["variants"]
    return [
        _table(
            "The same cases, tools, models and limits",
            ["Approach", "Right", "Each run", "Median time", "95% within", "Tokens a case", "Lines of own code"],
            [
                [
                    NAMES.get(k, k),
                    _of(r["action_correct"]),
                    _runs(r["right_each_run"]),
                    _n(r["seconds_to_proposal"]["p50"], " s"),
                    _n(r["seconds_to_proposal"]["p95"], " s"),
                    _n(r["tokens_per_case"]["p50"]),
                    _n(r["lines_of_own_code"]),
                ]
                for k, r in v.items()
            ],
            [r["action_correct"]["rate"] for r in v.values()],
        ),
        _table(
            f"Killed in the middle of a case, and left for {s['pause_seconds'] // 60} minutes at the approval",
            [
                "Approach",
                "Carried on",
                "Tokens lost",
                "Time to a proposal after",
                "Finished steps done again",
                "Finished after the pause",
                "Named stages in the trace",
            ],
            [
                [
                    NAMES.get(k, k),
                    _of(r["kill"]["resumed"]),
                    _n(r["kill"]["tokens_lost_p50"]),
                    _n(r["kill"]["seconds_to_proposal_after_p50"], " s"),
                    _n(r["kill"]["finished_steps_done_again"]),
                    _of(r["pause"]["finished"]),
                    _n(r["trace"]["named_stages"]),
                ]
                for k, r in v.items()
            ],
            [],
        ),
    ]


def _serving(s: Row) -> list[Table]:
    return [
        _table(
            f"The same weights on the same card at ${s['dollars_per_hour']} an hour",
            [
                "Server",
                "At once",
                "First token",
                "95% within",
                "Tokens a second",
                "Whole answer, 95%",
                "$ a million tokens",
            ],
            [
                [
                    r["server"],
                    _n(r["concurrency"]),
                    _n(r["first_token_p50"], " s"),
                    _n(r["first_token_p95"], " s"),
                    _n(r["output_tokens_per_second"]),
                    _n(r["total_p95"], " s"),
                    _n(r["dollars_per_million_tokens"]),
                ]
                for r in s["rows"]
            ],
            [],
        )
    ]


TABLES = {"models": _models, "guardrails": _guardrails, "orchestration": _orchestration, "serving": _serving}


def summary(name: str, lab: Path = LAB) -> Row | None:
    path = lab / name / "summary.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def markdown(tables: list[Table]) -> str:
    parts = []
    for t in tables:
        lines = [f"**{t['title']}**", "", "| " + " | ".join(t["columns"]) + " |", "|" + "---|" * len(t["columns"])]
        parts.append("\n".join([*lines, *("| " + " | ".join(r) + " |" for r in t["rows"])]))
    return "\n\n".join(parts)


def generated(name: str) -> str:
    """The block a decision record must hold between its two markers."""
    s = summary(name)
    if s is None:
        return "No results yet."
    note = f"Measured {s['generated_at'][:10]}, {s.get('runs_per_variant', 1)} runs of each variant."
    return f"{markdown(TABLES[name](s))}\n\n{note} Source: `eval/results/lab/{name}/summary.json`."


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {h.strip(): b.strip() for h, b in zip(parts[1::2], parts[2::2], strict=True)}


def cards() -> list[Row]:
    out = []
    for name, (question, file) in QUESTIONS.items():
        s, path = summary(name), RECORDS / file
        said = sections(path.read_text(encoding="utf-8")) if path.exists() else {}
        out.append(
            {
                "id": name,
                "question": question,
                "status": "measured" if s else "designed, not built",
                "measured_at": s["generated_at"] if s else None,
                "tables": TABLES[name](s) if s else [],
                "record": f"docs/decisions/{file}" if said else None,
                "sections": {k: said[k] for k in SHOWN if k in said},
            }
        )
    return out
