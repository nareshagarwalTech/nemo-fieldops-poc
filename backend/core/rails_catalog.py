"""The Guardrails page's data for one pack: every control, whether it switches off, and how often it blocked."""

from __future__ import annotations

from typing import Any

import yaml

from core import store
from core.pack import Pack
from core.tracing import redact, set_attributes, span


def _prompts(pack: Pack) -> dict[str, str]:
    if pack.rails is None:
        return {}
    data = yaml.safe_load((pack.rails.spec.config_dir / "prompts.yml").read_text()) or {}
    return {p["task"]: p["content"] for p in data.get("prompts", [])}


def block_counts(pack: Pack) -> tuple[dict[str, int], int]:
    """How many times each control blocked, across the pack's stored runs, and how many runs were read."""
    counts: dict[str, int] = {}
    runs = store.for_domain(pack.id)
    for _, ev in runs.events_like('%"type": "blocked"%', domain=pack.id):
        rail = pack.rail_catalog.aliases.get(ev.get("rail", ""), ev.get("rail", ""))
        counts[rail] = counts.get(rail, 0) + 1
    return counts, runs.count_runs(pack.id)


def recent_blocks(pack: Pack, limit: int = 10) -> list[dict[str, Any]]:
    """The latest blocked runs: what was asked, which rail blocked, and the evidence the rail check recorded."""
    blocks = store.for_domain(pack.id).events_like(
        '%"decision": "block"%', '%"type": "rail_checked"%', domain=pack.id, limit=limit
    )
    return [
        {
            "run_id": run["run_id"],
            "kind": run["kind"],
            "question": redact(run["question"] or ""),
            "started_at": run["started_at"],
            "stage": ev.get("stage"),
            "rail": ev.get("rail"),
            "reason": ev.get("reason"),
            "evidence": ev.get("evidence") or [],
        }
        for run, ev in blocks
    ]


def catalog(pack: Pack) -> dict[str, Any]:
    with span("guardrails.catalog", domain=pack.id) as s:
        prompts = _prompts(pack)
        counts, runs = block_counts(pack)
        switchable = pack.rails.spec.switchable if pack.rails else {}
        controls = []
        for c in pack.rail_catalog.controls:
            item = {**c, "switchable": c["id"] in switchable, "blocks": counts.get(c["id"], 0)}
            task = item.pop("prompt_task", None)
            if task:
                item["judge_model"] = pack.rail_catalog.judge_model
                item["prompt"] = prompts.get(task, "")
            controls.append(item)
        set_attributes(s, controls=len(controls), runs=runs)
        recent = recent_blocks(pack)
        set_attributes(s, recent_blocks=len(recent))
        return {"controls": controls, "runs_counted": runs, "recent_blocks": recent}
