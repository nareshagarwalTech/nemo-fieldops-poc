"""Why a rail decided what it did, from what NeMo Guardrails itself recorded.

IORails puts a `guardrails.rail` span per rail under our `rails.<stage>` span and, with
`tracing.enable_content_capture` (config.yml) and OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental,
the judge model call under it carries the exact system prompt, the messages sent and the model's raw reply as
`gen_ai.*` attributes. This module reads those spans back from the in-process span store (core.tracing.memory)
and adds the verdict rule the installed rail applies (read from nemoguardrails 0.25.0 source, STACK_NOTES).
Regex rails make no model call: the matching pattern is found by running the same patterns from config.yml.
Everything returned is redacted.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import Any

from core.tracing import memory, redact

# JSON span attributes rather than per-message span events (nemoguardrails telemetry._use_json_span_format).
os.environ.setdefault("OTEL_SEMCONV_STABILITY_OPT_IN", "gen_ai_latest_experimental")

MAX_TEXT = 6000

# The rule each installed rail applies to its judge's reply (nemoguardrails 0.25.0):
#   topic_safety/actions.py: blocks only when reply.lower().strip() == "off-topic"
#   llm/output_parsers.is_content_safe (self check input/output): "yes" or "unsafe" blocks, "no" allows
RULES = {
    "topic_safety_check_input": 'Blocks only when the reply is exactly "off-topic" (case and spaces ignored). '
    "Any other reply, even an empty one, allows.",
    "self_check_input": 'Blocks when the reply says "yes" or "unsafe" (the prompt asks: should this be blocked?). '
    '"No" allows.',
    "self_check_output": 'Blocks when the reply says "yes" or "unsafe" (the prompt asks: should this answer be '
    'blocked?). "No" allows.',
    "regex_check_input": "Blocks when any pattern in config.yml matches the question (case ignored).",
    "regex_check_tool_call": "Blocks when any pattern for that tool in config.yml matches the call's arguments.",
    "regex_check_tool_result": "Withholds a record when any pattern for that tool in config.yml matches its text.",
    "tool_call_validation": "Blocks a call to an unknown tool, or one whose arguments break its schema.",
}


def rail_id(flow: str | None) -> str:
    """'topic safety check input $model=topic_judge' -> 'topic_safety_check_input'."""
    return re.sub(r"\s+", "_", (flow or "").split(" $", 1)[0].strip())


def clip(text: Any) -> str:
    s = redact(text if isinstance(text, str) else json.dumps(text, default=str))
    return s if len(s) <= MAX_TEXT else s[:MAX_TEXT] + f"… [{len(s) - MAX_TEXT} more characters]"


def _parts_text(raw: Any) -> list[dict[str, str]]:
    """gen_ai.*.messages JSON -> [{role, content}]."""
    try:
        msgs = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return [{"role": "unknown", "content": clip(raw)}]
    out = []
    for m in msgs or []:
        if isinstance(m, dict) and "parts" in m:
            text = "".join(p.get("content", "") for p in m["parts"] if isinstance(p, dict))
            out.append({"role": m.get("role", "system"), "content": clip(text)})
        elif isinstance(m, dict) and m.get("type") == "text":  # system instruction parts
            out.append({"role": "system", "content": clip(m.get("content", ""))})
    return out


def _judge_call(llm: Any) -> tuple[list[dict[str, str]], str | None]:
    """The judge call's messages and raw reply: JSON span attributes, or the legacy per-message span events."""
    a = dict(llm.attributes or {})
    if "gen_ai.input.messages" in a or "gen_ai.output.messages" in a:
        out = _parts_text(a.get("gen_ai.output.messages", "[]"))
        prompt = _parts_text(a.get("gen_ai.system_instructions", "[]")) + _parts_text(
            a.get("gen_ai.input.messages", "[]")
        )
        return prompt, (out[-1]["content"] if out else None)
    prompt, reply = [], None
    for ev in llm.events or ():
        ea = dict(ev.attributes or {})
        if ev.name == "gen_ai.choice":
            reply = clip(ea.get("message.content", ""))
        elif ev.name.startswith("gen_ai.") and "content" in ea:
            prompt.append({"role": str(ea.get("role", "")), "content": clip(ea["content"])})
    return prompt, reply


def judge_verdict(rail: str, reply: str | None) -> str | None:
    """What the installed rule makes of this reply: 'block', 'allow' or None (no reply recorded)."""
    if reply is None:
        return None
    r = reply.lower().strip()
    if rail == "topic_safety_check_input":
        return "block" if r == "off-topic" else "allow"
    if rail in ("self_check_input", "self_check_output"):
        return "block" if ("yes" in r or "unsafe" in r) else "allow"
    return None


def _rail_input(span_: Any) -> Any:
    try:
        return json.loads(str(dict(span_.attributes or {}).get("guardrails.rail.input", "")))
    except ValueError:
        return None


def _mask(s: str) -> str:
    """Show the shape of a match without repeating personal data: keep 2 characters at each end."""
    return s if len(s) <= 6 else f"{s[:2]}{'•' * (len(s) - 4)}{s[-2:]}"


class Evidence:
    """Reads one pack's rail evidence: its verdict rules and the patterns in its config.yml."""

    def __init__(self, config_dir: Path, rules: Mapping[str, str] | None = None) -> None:
        self.config_dir = config_dir
        self.rules = {**RULES, **(rules or {})}

    @cached_property
    def _regex_config(self) -> dict[str, Any]:
        import yaml

        cfg = yaml.safe_load((self.config_dir / "config.yml").read_text())
        return cfg["rails"]["config"]["regex_detection"]

    def from_spans(
        self, root: Any, messages: list[dict[str, Any]] | None = None, since_ns: int = 0
    ) -> list[dict[str, Any]]:
        """Evidence for every rail IORails ran in one check, from the span store.

        IORails runs checks on worker tasks that its work queue starts on the first call, and a task keeps the context
        it was started in, so in a long-lived process the rail spans of later checks hang under the FIRST check's trace,
        not under ours (nemoguardrails 0.25.0 async_work_queue.py; STACK_NOTES 2026-12-21). So the rail spans are found
        by what they judged (the exact messages) and when (started after this check began), not by parent; a rail's own
        judge call is still its child.
        """
        ctx = root.get_span_context()
        spans = list(memory.spans)
        children: dict[int, list[Any]] = {}
        for s in spans:
            if s.parent is not None:
                children.setdefault(s.parent.span_id, []).append(s)

        def descendants(span_id: int) -> list[Any]:
            found, stack = [], list(children.get(span_id, []))
            while stack:
                s = stack.pop()
                found.append(s)
                stack.extend(children.get(s.context.span_id, []))
            return found

        if messages is None:
            rail_spans = [s for s in descendants(ctx.span_id) if s.name == "guardrails.rail"]
        else:
            rail_spans = [
                s
                for s in spans
                if s.name == "guardrails.rail"
                and (s.start_time or 0) >= since_ns
                and (_rail_input(s) or {}).get("messages") == messages
            ]
        latest: dict[str, Any] = {}
        for s in sorted(
            rail_spans, key=lambda x: x.start_time or 0
        ):  # same text checked twice at once: keep the latest
            latest[str(dict(s.attributes or {}).get("rail.name", ""))] = s
        out = []
        for s in latest.values():
            attrs = dict(s.attributes or {})
            rid = rail_id(str(attrs.get("rail.name", "")))
            item: dict[str, Any] = {"rail": rid, "flow": attrs.get("rail.name"), "rule": self.rules.get(rid)}
            judged = attrs.get("guardrails.rail.input")
            if judged:
                try:
                    data = json.loads(str(judged))
                    users = [m.get("content", "") for m in data.get("messages", []) if m.get("role") == "user"]
                    item["judged_text"] = clip(users[-1] if users else "")
                    if data.get("bot_response"):
                        item["judged_answer"] = clip(data["bot_response"])
                except ValueError:
                    item["judged_text"] = clip(judged)
            llm = next(
                (d for d in descendants(s.context.span_id) if "gen_ai.request.model" in (d.attributes or {})), None
            )
            if llm is not None:
                a = dict(llm.attributes or {})
                prompt, reply = _judge_call(llm)
                item.update(
                    judge_model=a.get("gen_ai.response.model") or a.get("gen_ai.request.model"),
                    prompt=prompt,
                    reply=reply,
                    verdict=judge_verdict(rid, reply),
                    temperature=a.get("gen_ai.request.temperature"),
                    max_tokens=a.get("gen_ai.request.max_tokens"),
                )
            out.append(item)
        return sorted(out, key=lambda e: e["rail"])

    def regex_match(self, text: str, tool: str | None = None, stage: str = "tool_call") -> dict[str, Any] | None:
        """The first config.yml pattern that matches, where, and the (masked) text. None when nothing matches."""
        section = self._regex_config.get(stage, {}).get(tool, {}) if tool else self._regex_config["input"]
        flags = re.IGNORECASE if section.get("case_insensitive") else 0
        for i, pattern in enumerate(section.get("patterns", [])):
            m = re.search(pattern, text, flags)
            if m:
                return {
                    "pattern": pattern,
                    "pattern_index": i,
                    "start": m.start(),
                    "end": m.end(),
                    "match": _mask(m.group(0)),
                }
        return None
