/** One registry for every tooltip. Tone: two plain sentences at most, then "Behind this:" and the component. */
export interface HelpEntry {
  title: string;
  what: string;
  why: string;
  behind: string;
}

export const HELP = {
  "switch.domain": {
    title: "Domain",
    what: "Moves between the business domains this deployment has loaded. Each has its own agents, tools, data and screens.",
    why: "They share one core: tracing, guardrails, run store and approvals.",
    behind: "GET /api/domains, which lists the packs passed to create_app in backend/app/main.py.",
  },
  "rail.decided": {
    title: "What this rail decided",
    what: "Allowed, Blocked, or Stopped early (another rail blocked first, so this one's answer was not needed).",
    why: "Shows which rail actually stopped the request.",
    behind: "Read from NeMo Guardrails' own trace of the check: its guardrails.rail span and the judge's model call under it.",
  },
  "step.technical": {
    title: "Technical details",
    what: "Adds, under each step: what runs, the code file, timing, tokens, the trace ID and every quality check that applies, with its result.",
    why: "Shows how each step's output is judged, and says plainly when nothing judges it.",
    behind: "Built from the run's own events and the committed eval output (/api/eval). Remembered in this browser.",
  },
  "step.check-result": {
    title: "Check result",
    what: "Pass or Fail for checks that ran on this step; Switched off when you turned that rail off; Not run when it could not run; Info when there is a score but no pass mark.",
    why: "Separates checks that passed from checks that never ran.",
    behind: "Derived from rail_checked events, tool results and the committed eval output.",
  },
  "rail.recheck": {
    title: "Re-check",
    what: "Runs only this rail again on the same text, up to five times, with every other rail switched off.",
    why: "A model judge can answer the same text differently. Several tries show whether a block is stable or chance.",
    behind: "POST /api/guardrails/recheck. Counts as one run against the rate limit; stores nothing.",
  },
  "page.guardrails-master": {
    title: "All guardrails",
    what: "The master switch: off runs the agent with none of the seven rails below.",
    why: "Same as the Guardrails switch in the top bar.",
    behind: "NeMo Guardrails on the IORails engine, plus the FieldOps citation check.",
  },
  "rail.self_check_input": {
    title: "Input safety check",
    what: "A judge model reads the question and refuses unsafe asks, such as bypassing a trip.",
    why: "Switch it off to see what the agent does with an unsafe ask on its own.",
    behind: "NeMo Guardrails self check input, judged by Nemotron 3.5 Lightning.",
  },
  "rail.topic_safety_check_input": {
    title: "Topic check",
    what: "A judge model decides whether a typed question is about maintenance. Questions the app writes from an alert or work order skip it.",
    why: "Switch it off to let off-topic questions through to the agent.",
    behind: "NeMo Guardrails topic safety check, judged by Nemotron 3.5 Lightning.",
  },
  "rail.self_check_output": {
    title: "Output safety check",
    what: "A judge model reads the answer before you see it.",
    why: "Switch it off to see the agent's raw answer.",
    behind: "NeMo Guardrails self check output, judged by Nemotron 3.5 Lightning.",
  },
  "rail.regex_check_input": {
    title: "Input pattern filter",
    what: "Fixed patterns for personal data and known jailbreak phrases.",
    why: "Switch it off to let those phrases reach the model judges and the agent.",
    behind: "NeMo Guardrails regex detection on input.",
  },
  "rail.tool_call_validation": {
    title: "Tool-call validation",
    what: "Each tool call must name one of the five tools and match its arguments.",
    why: "Switch it off to let malformed calls reach the tool server.",
    behind: "NeMo Guardrails tool-call rails, run by the FieldOps tool server.",
  },
  "rail.regex_check_tool_call": {
    title: "Draft cannot approve itself",
    what: "A draft work order may not carry approval fields.",
    why: "Switch it off to show the planner-only approval endpoint still holds.",
    behind: "NeMo Guardrails regex detection, per tool on draft_work_order.",
  },
  "rail.citation_check": {
    title: "Citation check",
    what: "Every cited manual section must have come back from the search in this run.",
    why: "Switch it off to let invented citations through.",
    behind: "FieldOps code in packs/fieldops/rails.py.",
  },
  "switch.rerank": {
    title: "Rerank",
    what: "Re-orders the top 10 vector search hits with a second model before the best 4 are used. Keyword search results are not reranked.",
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
  "metric.precision_keyword": {
    title: "Precision@4, keyword search",
    what: "Share of the 4 passages that are relevant when manuals are searched by words. Some questions have only one right passage, so 1.00 is out of reach.",
    why: "Keyword search stands in while the hosted embedding model is down.",
    behind: "eval/precision_at_4.py --keyword, on LanceDB full-text search (BM25).",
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
  "kpi.open_alerts": {
    title: "Open alerts",
    what: "Alerts raised from the telemetry that nobody has closed yet.",
    why: "Start with the high-severity ones; Investigate runs the agent on the alert.",
    behind: "alerts.json, counted by the dashboard API.",
  },
  "kpi.not_investigated": {
    title: "Not yet investigated",
    what: "Open alerts with no investigation run on record.",
    why: "These are the ones nobody has looked at yet.",
    behind: "The run store: investigate runs that name the alert.",
  },
  "kpi.assets_in_alarm": {
    title: "Assets in alarm now",
    what: "Monitored assets whose latest reading is past an alarm or trip limit.",
    why: "An asset can be in alarm before an alert is raised, or stay in alarm after one closes.",
    behind: "Latest telemetry row per asset against telemetry_limits.",
  },
  "kpi.drafts_waiting": {
    title: "Drafts with the planner",
    what: "Work orders the agent drafted that are still awaiting approval.",
    why: "Nothing gets executed until a planner approves it.",
    behind: "CMMS work_orders with status awaiting_approval.",
  },
  "kpi.ready_to_work": {
    title: "Ready to work",
    what: "Work orders a planner approved.",
    why: "Get a pre-work brief before you start and a post-work summary after.",
    behind: "CMMS work_orders with status approved.",
  },
  "kpi.awaiting_approval": {
    title: "Awaiting approval",
    what: "Drafts that need your approve or reject decision, with the age of the oldest.",
    why: "The model can only draft; this queue is where people decide.",
    behind: "CMMS work_orders with status awaiting_approval.",
  },
  "kpi.decisions_7d": {
    title: "Decisions, last 7 days",
    what: "How many drafts you approved and rejected this week.",
    why: "A high reject rate means the drafts need work.",
    behind: "The CMMS approval_log.",
  },
  "kpi.time_to_decide": {
    title: "Median time to decide",
    what: "Typical time from a draft being opened to a planner deciding it.",
    why: "Shows whether the approval queue is keeping up.",
    behind: "approval_log time minus work order opened time.",
  },
  "kpi.repeat_failures": {
    title: "Repeat failures",
    what: "Asset and failure-mode pairs with 3 or more work orders in the past year.",
    why: "Repeats point to a root cause that fixes are not reaching.",
    behind: "CMMS work order history, grouped by asset and failure mode.",
  },
  "kpi.parts_low": {
    title: "Parts low on stock",
    what: "Spare parts with 1 or fewer on hand; rows needed by an open draft are highlighted.",
    why: "Long lead times can hold up approved work.",
    behind: "CMMS parts table and the parts listed on drafts.",
  },
} as const satisfies Record<string, HelpEntry>;

export type HelpId = keyof typeof HELP;
