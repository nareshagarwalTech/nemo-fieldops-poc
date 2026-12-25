import type { FieldOpsEvent } from "../../types/events";
import type { Actor } from "./actors";
import { traceRows, type TraceRow } from "./derive";

export interface StoryStep {
  id: string;
  title: string;
  actor: Actor;
  /** Who does it, in the business's words. */
  who: string;
  /** What happens, for someone who has never seen the app. */
  what: string;
  /** Why the step exists. */
  why: string;
  /** What runs behind it. */
  tech: string;
  /** Architecture nodes it uses. */
  nodes: readonly string[];
  /** Where to do or see this step in the app. */
  link?: { to: string; label: string };
  /** What this step looked like in the run shown, in one line. */
  example?: (events: FieldOpsEvent[], rows: TraceRow[]) => string | null;
}

export interface Persona { name: string; actor: Actor; does: string; cannot: string }

export interface Story {
  headline: string;
  problem: string;
  answer: string;
  steps: readonly StoryStep[];
  people: readonly Persona[];
  /** The recorded run the story is told with. */
  example: { runId: string; title: string };
  /** The page that plays a recorded run. A path with `replay=` starts the recording itself. */
  playAt: (run: { run_id: string; events: FieldOpsEvent[] }) => string;
  /** The step a trace row belongs to. Rows come in order. */
  phaseOf: (rows: TraceRow[]) => (string | null)[];
  /** Which steps apply to this run, and which of them it has completed besides the ones with trace rows. */
  progress: (events: FieldOpsEvent[]) => { steps: readonly string[]; done: readonly string[]; waiting?: string; stopped?: boolean };
}

export type JourneyState = "done" | "now" | "waiting" | "stopped" | "todo";
export interface JourneyStep { step: StoryStep; state: JourneyState; rows: TraceRow[]; ms: number | null }

/** Where a run is in the business flow, worked out from its events alone, so live runs and replays look the same. */
export function journey(story: Story, events: FieldOpsEvent[], running: boolean): JourneyStep[] {
  const rows = traceRows(events);
  const phases = story.phaseOf(rows);
  const { steps, done, waiting, stopped } = story.progress(events);
  const shown = story.steps.filter((s) => steps.includes(s.id));
  const reached = Math.max(-1, ...shown.map((s, i) => (done.includes(s.id) || phases.includes(s.id) ? i : -1)));
  return shown.map((step, i) => {
    const mine = rows.filter((_, r) => phases[r] === step.id);
    const start = Math.min(...mine.map((r) => r.startMs));
    const end = Math.max(...mine.map((r) => r.startMs + (r.durationMs ?? 0)));
    let state: JourneyState = i <= reached ? "done" : "todo";
    if (step.id === waiting) state = "waiting";
    else if (i === reached && stopped) state = "stopped";
    else if (i === reached && running && !done.includes(step.id)) state = "now";
    else if (i === reached + 1 && running && done.includes(shown[reached]?.id ?? "")) state = "now";
    return { step, state, rows: mine, ms: mine.length ? end - start : null };
  });
}
