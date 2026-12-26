"""The guardrails engine every domain uses: NeMo Guardrails on IORails, driven by one pack's RailSpec.

A pack says what its rails are (a folder with config.yml and prompts.yml, which rails a visitor may switch off,
the refusal texts); this module runs them. Order in a run: input rails -> the agent (tool-call rails run inside the
tool server, before each tool executes) -> the pack's evidence check -> output rail. Every check gets a
`rails.<stage>` span with the decision, rail, reason and duration; IORails adds its own `guardrails.rail` span per
rail underneath (config `tracing.enabled`).

Work-safety rules (FieldOps' lockout/tagout check, for example) are not rails: they are code in the pack's tools and
always run.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import weakref
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from core import rail_evidence
from core.tracing import set_attributes, span

Stage = Literal["input", "tool_call", "tool_result", "output"]


@dataclass(frozen=True)
class Decision:
    stage: Stage
    decision: Literal["allow", "block"]
    rail: str | None = None
    reason: str | None = None
    duration_ms: int = 0
    # Per rail that ran: the text judged, the judge prompt and raw reply, the rule applied (core.rail_evidence).
    evidence: tuple[dict[str, Any], ...] = ()

    @property
    def blocked(self) -> bool:
        return self.decision == "block"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["evidence"] = list(self.evidence)
        return d


@dataclass(frozen=True)
class RailSpec:
    """One pack's rails. `switchable` maps a rail a visitor may switch off for one run to its stage and its flow in
    config.yml; a flow of None is a per-tool rail or a check the pack runs itself (listed in own_checks)."""

    config_dir: Path
    switchable: Mapping[str, tuple[Stage, str | None]]
    reasons: Mapping[str, str] = field(default_factory=dict)  # plain-language refusal per rail
    rules: Mapping[str, str] = field(default_factory=dict)  # verdict rules in the pack's words (rail_evidence.RULES)
    own_checks: frozenset[str] = frozenset()  # evidence checks in pack code, not run by the engine
    recheckable: tuple[str, ...] = ()
    app_written_skips: frozenset[str] = frozenset()  # rails not needed on questions the app writes itself


APP_WRITTEN_REASON = "not needed: the app wrote this question from its own records"


class Rails:
    """A pack's rails, ready to run."""

    def __init__(self, spec: RailSpec) -> None:
        self.spec = spec
        self.evidence = rail_evidence.Evidence(spec.config_dir, spec.rules)
        # One Guardrails instance per event loop. IORails keeps pooled async HTTP clients bound to the loop that
        # first used them; sharing one instance between the API loop and the tool server's rails loop (same process,
        # as in serve.py and the evals) made every tool-call check wait for its 60 s timeout. See STACK_NOTES.
        self._engines: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[frozenset[str], Any]] = (
            weakref.WeakKeyDictionary()
        )
        self._engines_lock = threading.Lock()

    def validate_off(self, off: Iterable[str]) -> frozenset[str]:
        """The rails to skip, checked against the pack's switchable rails (ValueError on an unknown name)."""
        names = frozenset(off)
        unknown = sorted(names - self.spec.switchable.keys())
        if unknown:
            raise ValueError(f"unknown rails: {', '.join(unknown)}; switchable: {', '.join(self.spec.switchable)}")
        return names

    def stage_all_off(self, stage: Stage, off: frozenset[str]) -> bool:
        """True when every engine rail of this stage is switched off, so the engine check is skipped entirely."""
        own = [
            name for name, (st, _) in self.spec.switchable.items() if st == stage and name not in self.spec.own_checks
        ]
        return bool(own) and all(name in off for name in own)

    def _config(self, off: frozenset[str]) -> Any:
        """RailsConfig with the switched-off flows removed. With nothing off, the directory exactly as written."""
        from nemoguardrails import RailsConfig

        if not off:
            return RailsConfig.from_path(str(self.spec.config_dir))
        import yaml

        cfg: dict[str, Any] = {}
        for name in ("config.yml", "prompts.yml"):
            cfg.update(yaml.safe_load((self.spec.config_dir / name).read_text()) or {})
        rails_cfg = cfg["rails"]
        for name in off:
            stage, flow = self.spec.switchable[name]
            if flow is not None:
                section = rails_cfg.get(stage, {})
                section["flows"] = [f for f in section.get("flows", []) if f != flow]
        for stage in ("tool_call", "tool_result"):  # the pattern rails are per tool, so they have no global flow
            if f"regex_check_{stage}" in off:
                rails_cfg.get(stage, {}).pop("per_tool", None)
        return RailsConfig.from_content(yaml_content=yaml.safe_dump(cfg, sort_keys=False))

    async def _engine(self, off: frozenset[str] = frozenset()) -> Any:
        """The Guardrails instance for the running loop and this set of switched-off rails.
        require_iorails: fail loudly rather than fall back to LLMRails."""
        loop = asyncio.get_running_loop()
        with self._engines_lock:
            per_loop = self._engines.setdefault(loop, {})
            engine = per_loop.get(off)
            if engine is None:
                from nemoguardrails.guardrails.guardrails import Guardrails

                engine = Guardrails(self._config(off), require_iorails=True)
                per_loop[off] = engine
        return engine

    async def _check(
        self,
        stage: Stage,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        off: frozenset[str] = frozenset(),
    ) -> Decision:
        from nemoguardrails.rails.llm.options import RailStatus, RailType

        rail_type = {
            "input": RailType.INPUT,
            "output": RailType.OUTPUT,
            "tool_call": RailType.TOOL_CALL,
            "tool_result": RailType.TOOL_RESULT,
        }[stage]
        with span(f"rails.{stage}", rails_off=",".join(sorted(off))) as s:
            started = time.monotonic()
            since_ns = time.time_ns()
            engine = await self._engine(off)
            result = await engine.check_async(messages, rail_types=[rail_type], tools=tools)
            blocked = result.status == RailStatus.BLOCKED
            reason = result.reason
            if result.tool_violations:
                reason = "; ".join(v.reason for v in result.tool_violations if v.reason) or reason
            rail = _rail_name(result.rail) if blocked else None
            if blocked and (not reason or reason.replace(" ", "_").startswith(rail or "-")):
                reason = self.spec.reasons.get(rail or "", reason)
            evidence = self._evidence(s, stage, messages, rail if blocked else None, result, since_ns)
            decision = Decision(
                stage,
                "block" if blocked else "allow",
                rail,
                reason if blocked else None,
                int((time.monotonic() - started) * 1000),
                evidence,
            )
            set_attributes(
                s,
                rail_decision=decision.decision,
                rail=decision.rail,
                rail_reason=decision.reason,
                duration_ms=decision.duration_ms,
            )
            return decision

    def _evidence(
        self,
        span_: Any,
        stage: Stage,
        messages: list[dict[str, Any]],
        blocked_by: str | None,
        result: Any,
        since_ns: int = 0,
    ) -> tuple[dict[str, Any], ...]:
        """What each rail in this check judged and why; never fails the check itself."""
        try:
            items = self.evidence.from_spans(span_, messages, since_ns)
            if blocked_by and not any(e["rail"] == blocked_by for e in items):
                items.append({"rail": blocked_by, "rule": self.evidence.rules.get(blocked_by)})
            for e in items:
                if e["rail"] == blocked_by:
                    e["decided"] = "block"
                elif e.get("judge_model") and e.get("reply") is None:
                    e["decided"] = "stopped"  # another rail blocked first; this judge's call was cancelled
                else:
                    e["decided"] = "allow"
                if e["rail"] == "regex_check_input":
                    text = next((m["content"] for m in messages if m.get("role") == "user"), "")
                    e["judged_text"] = e.get("judged_text") or rail_evidence.clip(text)
                    e["match"] = self.evidence.regex_match(text)
                if e["rail"] == "regex_check_tool_call":
                    calls = [c for m in messages for c in m.get("tool_calls") or []]
                    args = calls[0]["function"]["arguments"] if calls else ""
                    e["judged_text"] = rail_evidence.clip(args)
                    e["match"] = self.evidence.regex_match(args, tool=calls[0]["function"]["name"] if calls else None)
                if e["rail"] == "regex_check_tool_result":
                    text = str(messages[-1]["content"])
                    e["judged_text"] = rail_evidence.clip(text)
                    tool = messages[1]["tool_calls"][0]["function"]["name"]
                    e["match"] = self.evidence.regex_match(text, tool=tool, stage="tool_result")
                if e["rail"] == "tool_call_validation" and getattr(result, "tool_violations", None):
                    e["violations"] = [v.reason for v in result.tool_violations if v.reason]
            return tuple(items)
        except Exception as exc:  # evidence is for people; a gap in it must not change a decision
            set_attributes(span_, evidence_error=f"{type(exc).__name__}: {exc}"[:200])
            return ()

    async def check_input(self, question: str, off: frozenset[str] = frozenset()) -> Decision:
        return await self._check("input", [{"role": "user", "content": question}], off=off)

    async def check_output(self, question: str, answer: str, off: frozenset[str] = frozenset()) -> Decision:
        messages = [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
        return await self._check("output", messages, off=off)

    async def recheck(self, rail: str, text: str, answer: str | None = None, times: int = 3) -> list[dict[str, Any]]:
        """Run one rail, alone, on the same text `times` times: makes a judge's nondeterminism visible.

        Each try is a real check with every other rail of that stage switched off. Pattern rails are deterministic,
        so they run once. Nothing is stored and no run is created.
        """
        if rail not in self.spec.recheckable:
            raise ValueError(f"cannot re-check {rail}; re-check works on {', '.join(self.spec.recheckable)}")
        stage = self.spec.switchable[rail][0]
        if stage == "output" and not answer:
            raise ValueError("self_check_output needs the answer it judged")
        others = frozenset(n for n, (st, flow) in self.spec.switchable.items() if st == stage and flow and n != rail)
        tries = 1 if rail.startswith("regex") else max(1, min(times, 5))
        out = []
        with span("rails.recheck", rail=rail, tries=tries):
            for i in range(tries):
                d = await (
                    self.check_input(text, others)
                    if stage == "input"
                    else self.check_output(text, answer or "", others)
                )
                ev = next((e for e in d.evidence if e["rail"] == rail), {"rail": rail})
                out.append({"try": i + 1, "decision": d.decision, "duration_ms": d.duration_ms, **ev})
        return out

    async def check_tool_call(
        self, name: str, arguments: dict[str, Any], tools: list[dict[str, Any]], off: frozenset[str] = frozenset()
    ) -> Decision:
        """Global tool-call validation (allowlist and schema) plus the per-tool rails in config.yml."""
        call = {"id": "call-1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": "tool call"},
            {"role": "assistant", "content": "", "tool_calls": [call]},
        ]
        return await self._check("tool_call", messages, tools, off)

    async def check_tool_result(self, name: str, content: str, off: frozenset[str] = frozenset()) -> Decision:
        """The per-tool rails on what a tool returned, before a model reads it."""
        call = {"id": "call-1", "type": "function", "function": {"name": name, "arguments": "{}"}}
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": "tool result"},
            {"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "call-1", "content": content},
        ]
        return await self._check("tool_result", messages, off=off)


def _rail_name(flow: str | None) -> str:
    """'topic safety check input $model=topic_judge' -> 'topic_safety_check_input'."""
    base = (flow or "guardrails").split(" $", 1)[0].strip()
    return re.sub(r"\s+", "_", base)
