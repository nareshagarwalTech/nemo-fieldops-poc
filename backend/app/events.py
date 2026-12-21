"""The FieldOps event schema: the single source for docs/EVENTS.md and frontend/src/types/events.ts.

Run `make events` after changing it. tests/test_events.py checks that the runner's events match these models
and that the generated files are up to date.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(description="ID of the run; every event of one run shares it.")
    trace_id: str | None = Field(
        description="OpenTelemetry trace ID (32 hex chars) shared by the API, agent and tool spans."
    )
    ts: float = Field(description="Unix time in seconds when the server emitted the event.")


class RunStarted(_Base):
    """First event of every run."""

    type: Literal["run_started"]
    question: str
    options: dict[str, Any] = Field(description="rerank, guardrails, model, endpoint as used for this run.")


class StepStarted(_Base):
    """A model turn or a tool call began."""

    type: Literal["step_started"]
    step_id: str
    kind: Literal["llm", "tool"]
    name: str = Field(description="Tool name, or the model ID for llm steps.")
    input: dict[str, Any] | None = Field(description="Tool arguments; null for llm steps.")
    span_id: str | None = Field(default=None, description="OpenTelemetry span ID of this step (16 hex chars).")


class StepFinished(_Base):
    """A model turn or tool call ended. Tool steps carry the tool's JSON output."""

    type: Literal["step_finished"]
    step_id: str
    kind: Literal["llm", "tool"]
    name: str
    duration_ms: int | None
    is_error: bool
    output: Any = Field(default=None, description="Tool result (tool steps only).")
    tokens: dict[str, int] | None = Field(default=None, description="input, output, total tokens (llm steps).")
    span_id: str | None = Field(default=None, description="Same span ID as the matching step_started.")


class Token(_Base):
    """Text from one model turn. The Deep Agents adapter does not stream tokens, so this arrives per turn."""

    type: Literal["token"]
    text: str


class FinalAnswer(_Base):
    """Last event of a successful run."""

    type: Literal["final_answer"]
    text: str
    status: str
    citations: list[str] = Field(description="Chunk IDs cited in the answer, e.g. MAN-CX400-VIB#s4.")
    tools_called: list[str]
    work_order: dict[str, Any] | None = Field(description="Result of the last draft_work_order call, if any.")
    work_order_ids: list[str]
    usage: dict[str, Any] | None
    duration_ms: int


class Blocked(_Base):
    """A guardrail stopped the run (Phase 4). Last event of a blocked run."""

    type: Literal["blocked"]
    rail: str
    reason: str
    stage: Literal["input", "tool_call", "tool_result", "output"]


class Heartbeat(_Base):
    """Sent every 10 s while a step is running, so clients and proxies keep the stream open. Not stored."""

    type: Literal["heartbeat"]
    elapsed_ms: int


class Error(_Base):
    """The run failed. Last event of a failed run."""

    type: Literal["error"]
    message: str


EVENT_MODELS: list[type[_Base]] = [RunStarted, StepStarted, StepFinished, Token, FinalAnswer, Blocked, Heartbeat, Error]
BY_TYPE = {m.model_fields["type"].annotation.__args__[0]: m for m in EVENT_MODELS}  # type: ignore[union-attr]
