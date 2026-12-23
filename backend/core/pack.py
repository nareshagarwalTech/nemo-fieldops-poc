"""What a domain gives the platform. Each pack exports one `PACK` from packs/<name>/__init__.py.

Core code reads this object and never imports a pack; packs import core and never each other (tests/test_layers.py).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from fastapi import APIRouter

    from core.rails import Rails

Event = dict[str, Any]
# Starts one run: (question, options, run_id) -> the run's events (core.runner.run).
Agent = Callable[..., AsyncIterator[Event]]


@dataclass(frozen=True)
class ToolSpec:
    """One tool. `access` says what it can touch: a draft tool may only save something that waits for a person.

    There is no "approve" or "execute" kind on purpose: no model gets such a tool in any domain.
    """

    name: str
    function: Callable[..., dict[str, Any]]
    access: Literal["read", "draft"]
    agent_roles: tuple[str, ...] = ("agent",)  # which agents in the pack may call it


@dataclass(frozen=True)
class RailCatalog:
    """The controls the Guardrails page lists for this pack."""

    controls: Sequence[Mapping[str, Any]] = ()
    judge_model: str = ""
    aliases: Mapping[str, str] = field(default_factory=dict)  # rail name in a block event -> control ID


@dataclass(frozen=True)
class Pack:
    id: str
    title: str
    roles: tuple[str, ...]
    default_role: str
    approver_roles: tuple[str, ...]
    tools: tuple[ToolSpec, ...] = ()
    agents: Mapping[str, Agent] = field(default_factory=dict)
    rails: Rails | None = None
    rail_catalog: RailCatalog = RailCatalog()
    # The pack's own API routes, mounted under the pack's prefix. A callable, so listing packs imports no web code.
    router: Callable[[], APIRouter] | None = None
    audit_extra: Callable[[dict[str, Any]], dict[str, Any]] | None = None  # pack fields of the audit record
    health: Callable[[], tuple[bool, dict[str, Any]]] = lambda: (True, {})
    seed: Callable[[], Any] | None = None  # restores the pack's synthetic data
    evals: Mapping[str, Path] = field(default_factory=dict)  # name -> eval script
    eval_results: Path | None = None  # committed eval output the UI may show
    demo_runs: Path | None = None  # committed recorded runs for Replay

    def __post_init__(self) -> None:
        if not self.id.isidentifier() or self.id != self.id.lower():
            raise ValueError(f"pack id {self.id!r} must be a lower-case identifier")
        if self.default_role not in self.roles:
            raise ValueError(f"{self.id}: default role {self.default_role!r} is not one of {self.roles}")
        if unknown := set(self.approver_roles) - set(self.roles):
            raise ValueError(f"{self.id}: approver roles {sorted(unknown)} are not pack roles")
        if self.default_role in self.approver_roles:
            raise ValueError(f"{self.id}: the default role may not approve")
        names = [t.name for t in self.tools]
        if len(set(names)) != len(names):
            raise ValueError(f"{self.id}: duplicate tool names")
