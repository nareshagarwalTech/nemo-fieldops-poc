"""Generate docs/EVENTS.md and frontend/src/types/events.ts from backend/core/events.py.

Run from the repo root: backend/.venv/bin/python scripts/gen_events.py [--check]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from core.events import BY_TYPE, EVENT_MODELS  # noqa: E402

MD, TS = ROOT / "docs" / "EVENTS.md", ROOT / "frontend" / "src" / "types" / "events.ts"


def _ts(schema: dict[str, Any]) -> str:
    if "const" in schema:
        return f'"{schema["const"]}"'
    if "enum" in schema:
        return " | ".join(f'"{v}"' for v in schema["enum"])
    if "anyOf" in schema:
        return " | ".join(_ts(s) for s in schema["anyOf"])
    t = schema.get("type")
    if t == "string":
        return "string"
    if t in ("number", "integer"):
        return "number"
    if t == "boolean":
        return "boolean"
    if t == "null":
        return "null"
    if t == "array":
        return f"{_ts(schema.get('items', {}))}[]"
    if t == "object":
        return "Record<string, unknown>"
    return "unknown"


def render() -> tuple[str, str]:
    md = [
        "# FieldOps event schema",
        "",
        "Generated from `backend/core/events.py` by `make events`. Do not edit by hand.",
        "",
        "Streaming endpoints (`POST /api/ask`, `/api/alerts/{id}/investigate`, `/api/work-orders/{id}/brief`, "
        "`/summary`) send server-sent events. Each SSE message has `event: <type>`, `id: <run_id>:<seq>` and a "
        "JSON `data` payload below. A run ends with exactly one of `final_answer`, `blocked` or `error`.",
        "",
    ]
    ts = ["// Generated from backend/core/events.py by `make events`. Do not edit by hand.", ""]
    for model in EVENT_MODELS:
        schema = model.model_json_schema()
        etype = schema["properties"]["type"]["const"]
        md += [f"## `{etype}`", "", (model.__doc__ or "").strip(), "", "| field | type | notes |", "|---|---|---|"]
        name = model.__name__ + "Event"
        ts.append(f"export interface {name} {{")
        required = set(schema.get("required", []))
        for field, prop in schema["properties"].items():
            t = _ts(prop)
            md.append(f"| `{field}` | `{t.replace('|', '\\|')}` | {prop.get('description', '')} |")
            ts.append(f"  {field}{'' if field in required else '?'}: {t};")
        ts += ["}", ""]
        md.append("")
    union = " | ".join(m.__name__ + "Event" for m in EVENT_MODELS)
    ts += [
        f"export type FieldOpsEvent = {union};",
        "",
        f"export const EVENT_TYPES = [{', '.join(repr(t).replace(chr(39), chr(34)) for t in BY_TYPE)}] as const;",
        "export type EventType = (typeof EVENT_TYPES)[number];",
        "",
    ]
    return "\n".join(md), "\n".join(ts)


def main() -> int:
    md, ts = render()
    if "--check" in sys.argv:
        stale = [p for p, text in ((MD, md), (TS, ts)) if not p.exists() or p.read_text() != text]
        for p in stale:
            print(f"stale: {p.relative_to(ROOT)} (run make events)")
        return 1 if stale else 0
    TS.parent.mkdir(parents=True, exist_ok=True)
    MD.write_text(md)
    TS.write_text(ts)
    print(f"wrote {MD.relative_to(ROOT)} and {TS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
