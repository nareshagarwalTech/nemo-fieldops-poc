import type { ReactElement } from "react";
import type { FieldOpsEvent } from "../../types/events";
import type { Actor } from "./actors";
import { traceRows, type TraceRow } from "./derive";

/** The parts of /api/health the architecture page reads, so it never claims more than what is running. */
export interface Health { checks?: { manual_search?: "vector" | "keyword"; index_chunks?: number | string; supplychain?: { data_plane?: string } } }

export type NodeStatus = "used" | "standby" | "optional";
export interface ArchNode {
  id: string;
  label: string;
  sub: string;
  actor: Actor;
  /** Grid column (0 to 4) and row. `span` is the width in columns. */
  col: number;
  row: number;
  span?: number;
  /** What it does for the business. */
  why: string;
  /** How it works. */
  how: string;
  version?: string;
  code?: string;
  /** Left out means it is always in use. */
  status?: (h: Health | null) => { status: NodeStatus; note: string };
}
export interface ArchLane { title: string; row: number; rows?: number; col?: number; span?: number }
export type ArchEdge = readonly [from: string, to: string, label?: string];

export interface Place { title: string; tag: string; summary: string; boxes: readonly { title: string; items: readonly string[]; inside?: readonly { title: string; note: string }[] }[]; note: string }

export interface ArchModel {
  lanes: readonly ArchLane[];
  nodes: readonly ArchNode[];
  edges: readonly ArchEdge[];
  /** The nodes a trace step touches, in the order the request reaches them. */
  locate: (row: TraceRow) => readonly string[];
  first: { title: string; says: string; path: readonly string[] };
  /** What follows the run: the result, or the wait for a person. */
  last: (events: FieldOpsEvent[]) => { title: string; says: string; path: readonly string[] };
  places: readonly Place[];
  /** Further sections only this domain has. */
  extra?: ReactElement;
}

export interface ArchStep { id: string; title: string; says: string; path: readonly string[]; row: TraceRow | null }

/** A run as steps through the architecture: the request arrives, every trace step, then what happens to the result. */
export function archSteps(model: ArchModel, events: FieldOpsEvent[], say: (row: TraceRow, llm: number) => string, result: (row: TraceRow) => string | null): ArchStep[] {
  if (!events.length) return [];
  let llm = 0;
  const steps = traceRows(events).map((row): ArchStep => {
    if (row.kind === "llm") llm += 1;
    return { id: row.id, title: say(row, llm), says: result(row) ?? "", path: model.locate(row), row };
  });
  return [{ id: "request", row: null, ...model.first }, ...steps, { id: "result", row: null, ...model.last(events) }];
}

/** The model's edges that join two nodes of a path, whichever way they were drawn. */
export function edgesOn(model: ArchModel, path: readonly string[]): Set<string> {
  const on = new Set<string>();
  for (const [a, b] of model.edges) if (path.includes(a) && path.includes(b)) on.add(`${a}-${b}`);
  return on;
}
