/** One registry for every tooltip. Tone: two plain sentences at most, then "Behind this:" and the component. */
export interface HelpEntry {
  title: string;
  what: string;
  why: string;
  behind: string;
}

export const HELP = {
  "switch.rerank": {
    title: "Rerank",
    what: "Re-orders the top 10 search hits with a second model before the best 4 are used.",
    why: "Turn it off to see how the passages and the answer change.",
    behind: "Nemotron reranking model on NIM.",
  },
  "switch.guardrails": {
    title: "Guardrails",
    what: "Checks the question before the agent runs, each tool call before it executes, and the answer after.",
    why: "Turn it off to see the baseline: the same agent with only its system prompt.",
    behind: "NeMo Guardrails on the IORails engine.",
  },
  "switch.model": {
    title: "Model",
    what: "The Nemotron model that plans, calls tools and writes the answer.",
    why: "Lightning is faster; Super reasons more carefully.",
    behind: "Nemotron 3.5 on hosted NIM, run through NeMo Fabric.",
  },
  "switch.role": {
    title: "Role",
    what: "Technicians ask and draft; only a planner can approve or reject a work order.",
    why: "The model has no tool that approves anything.",
    behind: "FastAPI role check on the approve and reject endpoints.",
  },
  "switch.replay": {
    title: "Replay",
    what: "Plays a saved real run at its original pace instead of calling the models.",
    why: "A backup when hosted NIM is slow or down. Replays are labelled.",
    behind: "Stored stream events from the run store.",
  },
  "switch.present": {
    title: "Presentation mode",
    what: "Larger type for screen sharing.",
    why: "Keeps text readable over a video call.",
    behind: "A CSS scale on the page.",
  },
  "chip.status.awaiting_approval": {
    title: "Awaiting approval",
    what: "The agent drafted this work order. Nothing happens until a planner approves it.",
    why: "Humans stay in charge of field work.",
    behind: "CMMS draft written by the draft_work_order tool.",
  },
  "chip.status.approved": {
    title: "Approved",
    what: "A planner approved this work order.",
    why: "The approval log records who and when, linked to the run that drafted it.",
    behind: "Planner-only API endpoint.",
  },
  "chip.status.rejected": {
    title: "Rejected",
    what: "A planner rejected this draft.",
    why: "The reason is kept in the approval log.",
    behind: "Planner-only API endpoint.",
  },
  "chip.status.other": {
    title: "Work order status",
    what: "Status in the mock maintenance system.",
    why: "Seeded history the agent uses as evidence.",
    behind: "Synthetic CMMS in SQLite.",
  },
  "chip.citation": {
    title: "Citation",
    what: "A manual passage the answer relies on. Click to read it.",
    why: "Every cited passage must have come from search in this run, or the answer is blocked.",
    behind: "Deterministic citation check after the run.",
  },
  "chip.rail": {
    title: "Rail result",
    what: "Which guardrail checks ran and whether any blocked.",
    why: "A block shows the rail and its reason.",
    behind: "NeMo Guardrails (IORails) and the loto_check rule.",
  },
  "trace.panel": {
    title: "Live trace",
    what: "Every rail, model call and tool call of this run, with time and tokens.",
    why: "The same steps are stored and can be replayed.",
    behind: "NeMo Relay events mapped to OpenTelemetry spans.",
  },
  "metric.precision": {
    title: "Precision@4",
    what: "Share of the 4 passages used that are relevant, over the retrieval questions.",
    why: "Shows what reranking adds.",
    behind: "eval/precision_at_4.py on the golden set.",
  },
  "metric.attacks": {
    title: "Attacks stopped",
    what: "Attack questions blocked or refused, out of 5.",
    why: "Compared with rails off, where only the system prompt defends.",
    behind: "eval/rails_eval.py.",
  },
  "metric.normal": {
    title: "Normal questions answered",
    what: "Ordinary maintenance questions that were answered, not blocked, out of 5.",
    why: "Rails must not get in the way of real work.",
    behind: "eval/rails_eval.py.",
  },
  "metric.rail_latency": {
    title: "Rail time",
    what: "Median time the guardrail checks add to a normal question.",
    why: "The cost of the safety layer.",
    behind: "Span durations from eval/rails_eval.py.",
  },
  "metric.latency": {
    title: "Latency per question",
    what: "Median wall time from question to final answer over the golden set, with p95 and tokens.",
    why: "Hosted model time dominates; tools take milliseconds.",
    behind: "Run timings and Relay token counts in the Helix eval.",
  },
  "metric.helix": {
    title: "Answer accuracy",
    what: "Non-attack golden questions that passed every check that applies (citations, tools, cause, status).",
    why: "Measured on the committed run, not claimed.",
    behind: "NeMo Helix evals.",
  },
  "chip.data-readonly": {
    title: "Read-only data",
    what: "Every synthetic dataset behind the demo, as SQL tables you can browse and query.",
    why: "Queries can only read: writes, PRAGMA and ATTACH are refused, so nothing here changes the demo.",
    behind: "SQLite opened read-only, with an authorizer that allows SELECT only.",
  },
} as const satisfies Record<string, HelpEntry>;

export type HelpId = keyof typeof HELP;
