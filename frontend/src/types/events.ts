// Generated from backend/core/events.py by `make events`. Do not edit by hand.

export interface RunStartedEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "run_started";
  question: string;
  options: Record<string, unknown>;
}

export interface StepStartedEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "step_started";
  step_id: string;
  kind: "llm" | "tool";
  name: string;
  input: Record<string, unknown> | null;
  span_id?: string | null;
}

export interface StepFinishedEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "step_finished";
  step_id: string;
  kind: "llm" | "tool";
  name: string;
  duration_ms: number | null;
  is_error: boolean;
  output?: unknown;
  tokens?: Record<string, unknown> | null;
  span_id?: string | null;
}

export interface TokenEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "token";
  text: string;
}

export interface FinalAnswerEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "final_answer";
  text: string;
  status: string;
  citations: string[];
  tools_called: string[];
  work_order: Record<string, unknown> | null;
  work_order_ids: string[];
  usage: Record<string, unknown> | null;
  duration_ms: number;
}

export interface RailCheckedEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "rail_checked";
  stage: "input" | "tool_call" | "tool_result" | "output";
  rail: string;
  decision: "allow" | "block" | "skip";
  reason?: string | null;
  evidence?: Record<string, unknown>[] | null;
  duration_ms: number;
}

export interface BlockedEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "blocked";
  rail: string;
  reason: string;
  stage: "input" | "tool_call" | "tool_result" | "output";
  ends_run?: boolean;
  duration_ms?: number | null;
}

export interface HeartbeatEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "heartbeat";
  elapsed_ms: number;
}

export interface ErrorEvent {
  run_id: string;
  trace_id: string | null;
  ts: number;
  type: "error";
  message: string;
}

export type FieldOpsEvent = RunStartedEvent | StepStartedEvent | StepFinishedEvent | TokenEvent | FinalAnswerEvent | RailCheckedEvent | BlockedEvent | HeartbeatEvent | ErrorEvent;

export const EVENT_TYPES = ["run_started", "step_started", "step_finished", "token", "final_answer", "rail_checked", "blocked", "heartbeat", "error"] as const;
export type EventType = (typeof EVENT_TYPES)[number];
