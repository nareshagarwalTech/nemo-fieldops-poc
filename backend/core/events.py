"""The event schema every domain streams: the single source for docs/EVENTS.md and frontend/src/types/events.ts.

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
    input: dict[str, Any] | None = Field(
        description=(
            "Tool steps: the arguments. llm steps: {message_count, new_messages[role, content, tool_calls]}, "
            "the messages added since the previous model call, secrets redacted."
        )
    )
    span_id: str | None = Field(default=None, description="OpenTelemetry span ID of this step (16 hex chars).")


class StepFinished(_Base):
    """A model turn or tool call ended. Tool steps carry the tool's JSON output."""

    type: Literal["step_finished"]
    step_id: str
    kind: Literal["llm", "tool"]
    name: str
    duration_ms: int | None
    is_error: bool
    output: Any = Field(
        default=None,
        description="Tool steps: the result. llm steps: {text, tool_calls}, the model reply, secrets redacted.",
    )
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
    """A guardrail blocked something. With ends_run it is the last event of the run (input, citation and output
    rails); a tool-call rejection (ends_run false) means the tool refused that call and the agent continues."""

    type: Literal["blocked"]
    rail: str
    reason: str
    stage: Literal["input", "tool_call", "tool_result", "output"]
    ends_run: bool = True
    duration_ms: int | None = Field(default=None, description="Run time until the block (ends_run only).")


class RailChecked(_Base):
    """A guardrail check finished (input rails, citation check, output rail). Draws a row in the trace panel."""

    type: Literal["rail_checked"]
    stage: Literal["input", "tool_call", "tool_result", "output"]
    rail: str = Field(
        description="input_rails, citation_check or output_rails, the rail that blocked, or a skipped rail."
    )
    decision: Literal["allow", "block", "skip"] = Field(description="skip: the rail did not run; reason says why.")
    reason: str | None = None
    evidence: list[dict[str, Any]] | None = Field(
        default=None,
        description="Per rail that ran: text judged, judge model, prompt and raw reply, the rule applied, and for "
        "pattern rails the pattern that matched. Redacted.",
    )
    duration_ms: int


class Heartbeat(_Base):
    """Sent every 10 s while a step is running, so clients and proxies keep the stream open. Not stored."""

    type: Literal["heartbeat"]
    elapsed_ms: int


class Error(_Base):
    """The run failed. Last event of a failed run."""

    type: Literal["error"]
    message: str


class NodeStarted(_Base):
    """One node of an agent graph began (domains whose agent is a graph of roles)."""

    type: Literal["node_started"]
    step_id: str
    node: str = Field(description="Node name in the graph, e.g. planner.")
    attempt: int = Field(default=1, description="Above 1 when the graph came back to this node.")
    span_id: str | None = None


class NodeFinished(_Base):
    """A node ended. Its model and tool calls stream as step events between the two."""

    type: Literal["node_finished"]
    step_id: str
    node: str
    duration_ms: int
    is_error: bool = False
    output: Any = Field(default=None, description="What the node added to the shared state. Redacted.")
    span_id: str | None = None


class AwaitingApproval(_Base):
    """The run saved its state and stopped to wait for a person. Last event of the stream until someone decides."""

    type: Literal["awaiting_approval"]
    approval_id: str
    action: str = Field(description="What would be done, by type, e.g. expedite_po.")
    payload: dict[str, Any] = Field(description="The exact action the person approves or rejects.")
    roles: list[str] = Field(description="Roles that may decide.")


class ActionApplied(_Base):
    """An approved action was sent to the target system by the platform, never by a model."""

    type: Literal["action_applied"]
    approval_id: str
    action_id: str = Field(description="Idempotency key: the same approval can never apply twice.")
    action: str
    result: dict[str, Any]


class ActionConfirmed(_Base):
    """The target system was read back after the action."""

    type: Literal["action_confirmed"]
    action_id: str
    confirmed: bool
    evidence: dict[str, Any] = Field(description="What the read-back returned.")


EVENT_MODELS: list[type[_Base]] = [
    RunStarted,
    StepStarted,
    StepFinished,
    Token,
    FinalAnswer,
    RailChecked,
    Blocked,
    Heartbeat,
    Error,
    NodeStarted,
    NodeFinished,
    AwaitingApproval,
    ActionApplied,
    ActionConfirmed,
]
BY_TYPE = {m.model_fields["type"].annotation.__args__[0]: m for m in EVENT_MODELS}  # type: ignore[union-attr]
