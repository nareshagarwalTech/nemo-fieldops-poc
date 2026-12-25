"""The checks every governed tool call passes before the tool runs, and the audit row it leaves behind.

Order: who is calling (a short-lived signed token for one run), what that agent role may do (a versioned YAML policy),
how much its tenant may do (rate and concurrency), then the tool itself, whose own rails still apply. A refusal is a
normal tool result with `status: rejected` and the rule's name, so the trace shows it and the agent can carry on.

The token is made by the API when a run starts. A model never sees it: it travels in a request header.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from core.access import Window, _b64, _key, _unb64
from core.store import SqlStore
from core.tracing import current_trace_id, set_attributes, span

TOKEN_HEADER = "x-desk-run-token"  # noqa: S105 - a header name
TOKEN_TTL_S = 15 * 60
_PURPOSE = "tool-run"  # signed into the token, so a browser session token can never pass as a run token


@dataclass(frozen=True)
class Caller:
    tenant_id: str
    agent_role: str
    run_id: str
    as_of: str | None = None  # the time the case is worked at; tools show nothing later


class RefusedError(Exception):
    def __init__(self, rule: str, reason: str) -> None:
        super().__init__(reason)
        self.rule, self.reason = rule, reason


def issue_run_token(caller: Caller, ttl_s: int = TOKEN_TTL_S) -> str:
    payload = {
        "use": _PURPOSE,
        "tenant": caller.tenant_id,
        "role": caller.agent_role,
        "run": caller.run_id,
        "as_of": caller.as_of,
        "exp": time.time() + ttl_s,
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{body}.{_b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())}"


def read_run_token(token: str | None) -> Caller:
    if not token:
        raise RefusedError("authentication", "this call carries no run token")
    try:
        body, sig = token.split(".", 1)
        good = hmac.new(_key(), body.encode(), hashlib.sha256).digest()
        payload = json.loads(_unb64(body)) if hmac.compare_digest(good, _unb64(sig)) else None
    except ValueError:
        payload = None
    if not isinstance(payload, dict) or payload.get("use") != _PURPOSE:
        raise RefusedError("authentication", "the run token is not valid")
    if payload["exp"] <= time.time():
        raise RefusedError("authentication", "the run token has expired")
    return Caller(payload["tenant"], payload["role"], payload["run"], payload["as_of"])


EVIDENCE_KEYS = frozenset({"evidence_id", "promotion_evidence_id", "chunk_id"})


def evidence_ids(value: Any) -> set[str]:
    """IDs of the rows and passages in a tool result. A past case has no such key: it is a hint, not evidence."""
    if isinstance(value, dict):
        own = {v for k, v in value.items() if k in EVIDENCE_KEYS and isinstance(v, str)}
        return own.union(*(evidence_ids(v) for v in value.values()))
    return set().union(*map(evidence_ids, value)) if isinstance(value, list) else set()


@dataclass(frozen=True)
class Policy:
    version: str
    roles: dict[str, frozenset[str]]  # agent role -> tools it may call
    maximum: dict[str, dict[str, float]] = field(default_factory=dict)  # tool -> argument -> largest value
    calls_per_minute: int = 0  # per tenant; 0 means no limit
    concurrent_calls: int = 0

    @classmethod
    def load(cls, path: Path) -> Policy:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if unknown := set(raw) - {"version", "roles", "maximum", "per_tenant"}:
            raise ValueError(f"unknown policy keys: {sorted(unknown)}")
        tenant = raw.get("per_tenant") or {}
        return cls(
            version=str(raw["version"]),
            roles={role: frozenset(tools or ()) for role, tools in raw["roles"].items()},
            maximum=raw.get("maximum") or {},
            calls_per_minute=int(tenant.get("calls_per_minute", 0)),
            concurrent_calls=int(tenant.get("concurrent_calls", 0)),
        )

    def check(self, role: str, tool: str, arguments: dict[str, Any]) -> None:
        if tool not in self.roles.get(role, frozenset()):
            raise RefusedError("role_tools", f"the {role} agent may not call {tool}")
        for name, limit in self.maximum.get(tool, {}).items():
            value = arguments.get(name)
            if value is None:
                continue
            # NaN compares false with everything, so ask for "within the limit" and refuse the rest.
            if isinstance(value, bool) or not isinstance(value, int | float) or not value <= limit:
                raise RefusedError("argument_limit", f"{tool}.{name} may be at most {limit:g}")


class Gateway:
    def __init__(self, domain: str, policy: Policy, store: Callable[[], SqlStore]) -> None:
        self.domain, self.policy, self._store = domain, policy, store
        self._rate = Window(policy.calls_per_minute, 60.0)
        self._running: Counter[str] = Counter()
        self._lock = threading.Lock()

    def call(
        self, token: str | None, tool: str, arguments: dict[str, Any], run: Callable[[Caller], dict[str, Any]]
    ) -> dict[str, Any]:
        """Check, run and audit one call. `run` gets the verified caller, never the caller's own claims."""
        started = time.monotonic()
        caller: Caller | None = None
        decision, rule, reason = "error", None, None
        found: set[str] = set()
        with span("gateway.call", tool=tool, policy_version=self.policy.version) as s:
            try:
                caller = read_run_token(token)
                self.policy.check(caller.agent_role, tool, arguments)
                self._enter(caller.tenant_id)
                try:
                    out = run(caller)
                finally:
                    self._leave(caller.tenant_id)
                rejected = out.get("status") == "rejected"
                decision = "rejected" if rejected else "allowed"
                rule, reason = (out.get("rail"), out.get("reason")) if rejected else (None, None)
                found = set() if rejected else evidence_ids(out)
                return out
            except RefusedError as exc:
                decision, rule, reason = "denied", exc.rule, exc.reason
                return {"status": "rejected", "rail": f"gateway.{exc.rule}", "reason": exc.reason}
            finally:
                set_attributes(s, decision=decision, rule=rule, agent_role=caller.agent_role if caller else None)
                self._audit(caller, tool, arguments, decision, rule, reason, found, started)

    def _enter(self, tenant: str) -> None:
        if self.policy.calls_per_minute and not self._rate.hit(tenant):
            raise RefusedError("tenant_rate", f"more than {self.policy.calls_per_minute} calls in a minute")
        with self._lock:
            if self.policy.concurrent_calls and self._running[tenant] >= self.policy.concurrent_calls:
                raise RefusedError("tenant_concurrency", f"{self.policy.concurrent_calls} calls are already running")
            self._running[tenant] += 1

    def _leave(self, tenant: str) -> None:
        with self._lock:
            self._running[tenant] -= 1

    def _audit(
        self,
        caller: Caller | None,
        tool: str,
        arguments: dict[str, Any],
        decision: str,
        rule: str | None,
        reason: str | None,
        found: set[str],
        started: float,
    ) -> None:
        canonical = json.dumps(arguments, sort_keys=True, default=str)
        self._store().record_tool_call(
            {
                "call_id": uuid.uuid4().hex,
                "at": time.time(),
                "domain": self.domain,
                "tenant": caller.tenant_id if caller else None,
                "run_id": caller.run_id if caller else None,
                "agent_role": caller.agent_role if caller else None,
                "tool": tool,
                "args_hash": hashlib.sha256(canonical.encode()).hexdigest(),
                "decision": decision,
                "rule": rule,
                "reason": reason,
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
                "trace_id": current_trace_id(),
                "policy_version": self.policy.version,
                "evidence": json.dumps(sorted(found)) if found else None,
            }
        )
