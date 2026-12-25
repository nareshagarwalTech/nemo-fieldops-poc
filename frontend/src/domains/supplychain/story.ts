import { blockOf, type TraceRow } from "../../shell/lib/derive";
import type { Story } from "../../shell/lib/story";
import { ACTION, BASE, caseView, words } from "./lib";

const PHASE: Record<string, string> = {
  triage: "triage", planner: "plan", data_analyst: "evidence", policy_researcher: "evidence", logistics: "evidence", reviewer: "review", draft: "draft", apply: "apply", confirm: "apply",
};

export const story: Story = {
  headline: "Late orders, short stock and wrong prices, worked by a team of agents",
  problem:
    "A distributor handles thousands of orders. Some go wrong: a shipment is late, stock runs short, a customer pays less than the invoice. For each one somebody digs through orders, contracts and policies before anything can be decided.",
  answer:
    "Exception Desk finds these cases with plain rules. A team of AI agents gathers the evidence and proposes one action with its numbers. Code recomputes the numbers, a person with the right role decides, and only then does plain code book it.",
  steps: [
    { id: "event", title: "Exception found", actor: "system", who: "Rules, no AI", what: "A rule compares orders, shipments, invoices and payments, and raises a case when they do not match.", why: "Rules are cheaper and testable. AI starts only when there is something to judge.",
      tech: "The mock ERP publishes its changes as events. The detector reads them and gives each problem a fixed ID, so a repeated event is the same case.", nodes: ["erp", "log", "detector", "browser"], link: { to: "/supplychain", label: "Open the inbox" },
      example: (events) => { const s = events.find((e) => e.type === "run_started"); return s?.type === "run_started" ? s.question : null; } },
    { id: "triage", title: "Triage", actor: "ai", who: "Small AI model", what: "A small, fast model confirms what kind of case it is.", why: "Simple questions go to the cheap model.",
      tech: "One call to Nemotron 3.5 Lightning. If it disagrees with the rule that found the case, the rule stands.", nodes: ["triage", "small"], example: (events) => caseView(events).triage?.reason ?? null },
    { id: "plan", title: "Plan", actor: "ai", who: "Planner agent", what: "The planner writes a goal and gives each specialist a task.", why: "Only the work this case needs is done.",
      tech: "One call to the large model with a fixed output format. The result is saved as a checkpoint.", nodes: ["planner", "large", "store"], example: (events) => caseView(events).plan?.goal ?? null },
    { id: "evidence", title: "Gather evidence", actor: "tool", who: "Specialist agents, read only", what: "Specialists read the data and the contracts at the same time. Each finding carries the ID of its source row or section.", why: "Every claim can be opened and checked.",
      tech: "Each agent carries a signed token. The tool gateway checks which tools its role may use, and code withholds text in the data that tries to give the AI orders.", nodes: ["specialists", "large", "gateway", "mcp", "screen", "data", "documents"],
      example: (events) => { const f = caseView(events).findings; return f.length ? `${f.length} findings, for example: ${f[0]!.text}` : null; } },
    { id: "review", title: "Review", actor: "safety", who: "Reviewer agent, then code", what: "The reviewer proposes one action. Code recomputes the numbers and checks the evidence, and sends it back if anything is wrong.", why: "A model's sum is never trusted.",
      tech: "The checks are plain Python. The team gets at most two looks. After that the case goes to a person.", nodes: ["reviewer", "large", "checks"], link: { to: "/supplychain/evaluation", label: "How often it is right" },
      example: (events) => caseView(events).proposal?.summary ?? null },
    { id: "draft", title: "Draft", actor: "ai", who: "Drafter agent, inside fixed rules", what: "The drafter writes the reason and saves the accepted proposal as a draft action.", why: "The person decides on exactly what will be booked.",
      tech: "The model makes one draft call, and code refuses it if a number differs from the checked proposal. The call goes through the same gateway, with its own role. A pattern check refuses a draft that claims an approval.", nodes: ["draft", "large", "gateway", "mcp", "rails_tool", "store"],
      example: (events) => { const v = caseView(events); return v.draft && v.proposal ? ACTION[v.proposal.action] ?? words(v.proposal.action) : null; } },
    { id: "approve", title: "A person decides", actor: "person", who: "Operations manager, finance lead", what: "The right person approves or rejects. A credit above $2,000 needs a second one.", why: "Money moves only when a person says so.",
      tech: "The graph pauses and its state is saved, so it can wait for days. The API checks the role of whoever decides.", nodes: ["person", "browser", "api", "store"], link: { to: "/supplychain", label: "Decide on a case" } },
    { id: "apply", title: "Book and confirm", actor: "system", who: "Code", what: "The action is booked in the ERP once, and the case closes when the ERP confirms it.", why: "A crash or a retry can never book it twice.",
      tech: "The action ID makes a repeat harmless. The ERP writes the change and its event in one transaction, and the event is the confirmation.", nodes: ["apply", "erp", "log"],
      example: (events) => { const v = caseView(events); return v.applied?.document_id ? `Booked as ${v.applied.document_id}${v.confirmed ? " and confirmed" : ""}.` : null; } },
    { id: "close", title: "Closed without a draft", actor: "system", who: "Code", what: "Nothing needs booking, or the case goes to a person.", why: "The team may say that no action is right.", tech: "The graph ends after the review. No draft is saved.", nodes: ["checks", "store"] },
  ],
  people: [
    { name: "Agent team", actor: "ai", does: "Reads, compares and proposes one action.", cannot: "Approve or book anything." },
    { name: "Operations manager", actor: "person", does: "Approves or rejects each draft.", cannot: "Release a credit above $2,000 alone." },
    { name: "Finance lead", actor: "person", does: "Gives the second approval on large credits. The server waits for it.", cannot: "Approve a large credit alone." },
  ],
  example: { runId: "run-20261223-051301-b28fd9", title: "Order SO-100112, wrong price on line 3" },
  playAt: (run) => {
    const s = run.events[0];
    return s?.type === "run_started" ? `${BASE}/cases/${String(s.options.exception_id)}?replay=${run.run_id}` : BASE;
  },
  phaseOf: (rows: TraceRow[]) => {
    // The graph always ends with "close": after booking, after a rejection, or without any draft.
    const did = (name: string) => rows.some((r) => r.name === name);
    const end = did("apply") ? "apply" : did("draft") ? "approve" : "close";
    return rows.map((r) => {
      const node = r.agent ?? r.name;
      return r.kind === "approval" ? "approve" : node === "close" ? end : PHASE[node] ?? null;
    });
  },
  progress: (events) => {
    if (!events.length) return { steps: ["event", "triage", "plan", "evidence", "review", "draft", "approve", "apply"], done: [] };
    const v = caseView(events);
    const ended = v.outcome !== null;
    const start = ["event", "triage", "plan", "evidence", "review"];
    const noDraft = !v.draft && ended;
    return {
      steps: noDraft ? [...start, "close"] : [...start, "draft", "approve", ...(v.outcome === "rejected" ? [] : ["apply"])],
      done: ["event", ...(noDraft ? ["close"] : []), ...(v.confirmed ? ["apply"] : []), ...(v.outcome === "rejected" ? ["approve"] : [])],
      waiting: v.approvalId && !v.applied && !ended ? "approve" : undefined,
      stopped: v.error !== null || blockOf(events) !== null,
    };
  },
};
