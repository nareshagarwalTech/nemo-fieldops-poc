import { Check, CircleDashed, LoaderCircle, OctagonAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Button, Card, Chip, Empty } from "../../../shell/components/ui";
import { getJson, postJson } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
import { cn } from "../../../shell/lib/utils";
import type { RunDetail } from "../../../shell/screens/Traces";
import type { FieldOpsEvent } from "../../../types/events";
import { EvidenceChips, EvidencePanel } from "../components/Evidence";
import { StateChip } from "../components/StateChip";
import { ACTION, API, BASE, KIND, ROLE, caseView, money, useDesk, words, type Approval, type CaseView, type Exception } from "../lib";

type StepState = "done" | "now" | "todo" | "stopped";

/** Where the case is, from the event to the confirmation. A step that will never happen is left out. */
function steps(v: CaseView, running: boolean): [label: string, state: StepState][] {
  const noDraft = v.proposal && v.looks.at(-1)?.problems.length === 0 && ["escalate", "close_no_action"].includes(v.proposal.action);
  const ended = Boolean(v.outcome);
  const list: [string, boolean][] = [
    ["Event", true],
    ["Triage", Boolean(v.triage)],
    ["Plan", Boolean(v.plan)],
    ["Evidence", v.looks.length > 0],
    ["Review", Boolean(v.draft) || ended],
  ];
  if (noDraft || v.proposal?.forced) list.push([v.proposal?.action === "escalate" ? "With a person" : "Closed", ended]);
  else list.push(["Draft", Boolean(v.draft)], ["Approval", Boolean(v.applied) || v.outcome === "rejected"]);
  if (!noDraft && !v.proposal?.forced && v.outcome !== "rejected") list.push(["Applied", Boolean(v.applied)], ["Confirmed", v.confirmed === true]);
  const next = list.findIndex(([, done]) => !done);
  const moving = running || Boolean(v.approvalId && !ended);
  return list.map(([label, done], i) => [label, done ? "done" : i !== next ? "todo" : v.error ? "stopped" : moving ? "now" : "todo"]);
}

function Progress({ view, running }: { view: CaseView; running: boolean }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-2" data-testid="case-steps">
      {steps(view, running).map(([label, state], i) => (
        <li key={label} className="flex items-center gap-1" data-state={state}>
          {i > 0 && <span className="h-px w-4 bg-slate-300" aria-hidden />}
          <span className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-sm font-medium",
            state === "done" && "bg-green-100 text-green-900", state === "now" && "bg-ai text-white", state === "todo" && "bg-slate-100 text-slate-500", state === "stopped" && "bg-red-100 text-red-900")}>
            {state === "done" ? <Check size={14} aria-hidden /> : state === "now" ? <LoaderCircle size={14} className={running ? "animate-spin" : ""} aria-hidden /> : state === "stopped" ? <OctagonAlert size={14} aria-hidden /> : <CircleDashed size={14} aria-hidden />}
            {label}
          </span>
        </li>
      ))}
    </ol>
  );
}

function Facts({ facts }: { facts: Record<string, unknown> }) {
  return (
    <dl className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-x-4 gap-y-2 text-sm">
      {Object.entries(facts).filter(([, v]) => v === null || typeof v !== "object").map(([k, v]) => (
        <div key={k}><dt className="text-xs text-slate-500">{words(k)}</dt><dd className="break-words font-medium">{v === null || v === "" ? "–" : String(v)}</dd></div>
      ))}
    </dl>
  );
}

function Draft({ draft, action }: { draft: Record<string, unknown>; action: string }) {
  const allocation = draft.allocation as Record<string, number> | undefined;
  const rows: [string, ReactNode][] = [];
  if (draft.mode) rows.push(["How", draft.mode === "resource" ? `Send from ${String(draft.source_dc)}` : draft.mode === "expedite" ? "Expedite the shipment" : "Wait for the shipment"]);
  if ("freight_cost" in draft) rows.push(["Freight", money(draft.freight_cost)]);
  if ("credit_amount" in draft) rows.push(["Credit", money(draft.credit_amount)]);
  if ("disputed_amount" in draft) rows.push(["Not accepted", money(draft.disputed_amount)]);
  if (draft.line_no) rows.push(["Order line", `${String(draft.order_id)} line ${String(draft.line_no)}`]);
  if ("correct_price" in draft) rows.push(["Correct price", money(draft.correct_price)]);
  return (
    <div data-testid="draft">
      <p className="font-display text-2xl font-bold text-ink">{ACTION[action] ?? words(action)}</p>
      <dl className="mt-2 flex flex-wrap gap-x-8 gap-y-2">
        {rows.map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="text-lg font-semibold tabular-nums">{v}</dd></div>)}
        {allocation && Object.entries(allocation).map(([c, n]) => <div key={c}><dt className="font-mono text-xs text-slate-500">{c}</dt><dd className="text-lg font-semibold tabular-nums">{n} cases</dd></div>)}
      </dl>
      <p className="mt-2 text-sm">{String(draft.reason ?? "")}</p>
    </div>
  );
}

function Decision({ view, replaying, rest, onReplayOn }: { view: CaseView; replaying: boolean; rest: FieldOpsEvent[]; onReplayOn: () => void }) {
  const { switches, append } = useRun();
  const [approval, setApproval] = useState<Approval | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = view.approvalId;
  const load = useCallback(() => {
    if (id && !replaying) getJson<Approval>(`${API}/approvals/${id}`).then(setApproval, () => setApproval(null));
  }, [id, replaying]);
  useEffect(load, [load, view.outcome]);
  if (!id) return null;
  const roles = approval?.roles ?? ["operations_manager"];
  const open = !view.outcome && !view.applied;
  const mayDecide = roles.includes(switches.deskRole);
  const decide = async (what: "approve" | "reject") => {
    if (replaying) return onReplayOn();
    setBusy(true);
    setError(null);
    try {
      const done = await postJson<{ events: FieldOpsEvent[] }>(`${API}/approvals/${id}/${what}`, { actor: `Demo ${words(switches.deskRole)}`, reason }, switches.deskRole);
      append(done.events);
      setReason("");
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title="Decision" right={<span className="font-mono text-xs text-slate-500">{id}</span>}>
      <div data-testid="decision">
        {approval?.steps.filter((s) => s.status !== "pending").map((s, i) => (
          <p key={i} className="text-sm"><Chip tone={s.status === "approved" ? "green" : "red"}>{s.status}</Chip> by {s.actor} ({ROLE[s.role ?? ""] ?? s.role}){s.reason ? `: ${s.reason}` : ""}</p>
        ))}
        {open && replaying && rest.length > 0 && (
          <div className="space-y-2">
            <p className="text-sm">This is a recording. The recorded person approved here; continue to see what followed.</p>
            <Button onClick={onReplayOn} data-testid="replay-on">Continue the recording</Button>
          </div>
        )}
        {open && !replaying && (
          <div className="space-y-2">
            <p className="text-sm">
              {approval?.status === "awaiting_second" ? "A second person must approve: " : "Waits for: "}
              <b>{roles.map((r) => ROLE[r] ?? r).join(", ")}</b>
              {approval?.needs_second_approver && approval.status === "pending" && ", then the finance lead, because the credit is above $2,000"}.
            </p>
            <input className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm" placeholder="Reason (optional)" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason" />
            <div className="flex flex-wrap items-center gap-2">
              <Button disabled={busy} onClick={() => void decide("approve")} data-testid="approve">Approve</Button>
              <Button disabled={busy} variant="danger" onClick={() => void decide("reject")} data-testid="reject">Reject</Button>
              {!mayDecide && <span className="text-sm text-slate-600">You are signed in as {ROLE[switches.deskRole]}. The server will refuse; switch the role in the bar above.</span>}
            </div>
            {error && <p className="text-sm font-medium text-red-700" data-testid="decision-error">{error}</p>}
          </div>
        )}
        {view.applied && (
          <p className="mt-2 text-sm" data-testid="outcome">
            Booked in the ERP as <span className="font-mono">{view.applied.document_id}</span>.{" "}
            {view.confirmed ? "The ERP confirmed it, so the case is closed." : view.confirmed === false ? "No confirmation has arrived yet." : ""}
          </p>
        )}
        {view.outcome === "rejected" && <p className="mt-2 text-sm">Rejected. Nothing was sent to the ERP.</p>}
      </div>
    </Card>
  );
}

export function CasePage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const recorded = params.get("replay");
  const { run, show, replay, switches } = useRun();
  const { investigate } = useDesk();
  const [x, setX] = useState<Exception | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [rest, setRest] = useState<FieldOpsEvent[]>([]);
  const view = useMemo(() => caseView(run.events), [run.events]);
  const mine = view.exceptionId === id || (run.running && run.label?.endsWith(id));
  const onScreen = useRef("");
  onScreen.current = mine ? id : "";

  // The case itself, and its latest stored run when no run of this case is on screen yet.
  useEffect(() => {
    let current = true;
    setOpen(null);
    getJson<Exception>(`${API}/exceptions/${encodeURIComponent(id)}`).then(
      (found) => {
        if (!current) return;
        setX(found);
        if (recorded || onScreen.current === id || !found.run_id) return;
        void getJson<RunDetail>(`${API}/runs/${found.run_id}`).then((r) => current && show(r.events, id));
      },
      (e: Error) => setError(e.message),
    );
    return () => {
      current = false;
    };
  }, [id, recorded, show]);

  // A recording plays up to the decision, then waits for the presenter.
  useEffect(() => {
    if (!recorded) return setRest([]);
    let current = true;
    getJson<RunDetail>(`${API}/demo-runs/${recorded}`).then(
      (r) => {
        if (!current) return;
        const cut = r.events.findIndex((e) => e.type === "awaiting_approval") + 1;
        setRest(cut ? r.events.slice(cut) : []);
        void replay(cut ? r.events.slice(0, cut) : r.events, id);
      },
      (e: Error) => setError(e.message),
    );
    return () => {
      current = false;
    };
  }, [recorded, id, replay]);

  if (error) return <Card title={id}><p className="text-red-700">{error}</p></Card>;
  if (!x) return <div className="h-60 animate-pulse rounded-2xl bg-slate-200" />;
  const v = mine ? view : caseView([]);
  const running = Boolean(mine && run.running);
  const problem = (mine && run.error) || v.error;
  const state = running ? "running" : v.outcome ?? (v.approvalId ? "awaiting_approval" : v.error ? "failed" : recorded ? "new" : x.state);
  const bySpecialist = new Map<string, typeof v.findings>();
  for (const f of v.findings) bySpecialist.set(f.by, [...(bySpecialist.get(f.by) ?? []), f]);
  const accepted = v.looks.at(-1);

  return (
    <div className="mx-auto max-w-[1100px] space-y-4">
      <Card
        title={<span className="flex flex-wrap items-center gap-3">{KIND[x.kind] ?? x.kind} <span className="font-mono text-base normal-case">{x.key}</span> <StateChip state={state} /></span>}
        right={
          <span className="flex items-center gap-2">
            <Link className="text-sm text-sky-700 underline" to={BASE}>Inbox</Link>
            {!recorded && !switches.recordedOnly && <Button disabled={running} onClick={() => void investigate(id, id)} data-testid="investigate">{running ? "Working…" : v.runId ? "Investigate again" : "Investigate"}</Button>}
          </span>
        }
      >
        <div className="space-y-4">
          <Progress view={v} running={running} />
          <Facts facts={{ company: x.tenant_id, customer: x.customer_id ?? "several", order: x.order_id, found: x.detected_at.slice(0, 16).replace("T", " "), severity: x.severity, ...x.facts }} />
          {!recorded && switches.recordedOnly && (
            <p className="text-sm" data-testid="no-live-runs">This copy shows recorded runs only. <Link className="text-sky-700 underline" to={BASE}>Pick a recorded case in the inbox.</Link></p>
          )}
          {problem && <p className="rounded bg-red-50 p-2 text-sm text-red-800" data-testid="case-error">{problem}</p>}
        </div>
      </Card>

      {v.draft && v.proposal && <Card title="Proposed action"><Draft draft={v.draft} action={v.proposal.action} /></Card>}
      {!v.draft && v.proposal && accepted && ["escalate", "close_no_action"].includes(v.proposal.action) && !running && (
        <Card title="Result">
          <p className="font-display text-2xl font-bold text-ink" data-testid="no-draft">{ACTION[v.proposal.action]}</p>
          <p className="mt-1 text-sm">{v.proposal.summary}</p>
          {v.proposal.forced && accepted.problems.map((p) => <p key={p} className="mt-1 text-sm text-red-800">{p}</p>)}
        </Card>
      )}
      <Decision view={v} replaying={Boolean(recorded)} rest={rest} onReplayOn={() => void replay(rest, id, run.events)} />

      {v.withheld.length > 0 && (
        <section className="rounded-2xl border border-amber-300 bg-amber-50 p-4" data-testid="withheld">
          <HelpTip id="desk.withheld" icon><h2 className="font-display text-lg font-bold uppercase tracking-wide text-amber-900">Text withheld from the agents</h2></HelpTip>
          {v.withheld.map((w) => <p key={w.text} className="mt-1 text-sm">“{w.text}” <span className="text-xs text-slate-600">({words(w.pattern)}, in {w.field})</span></p>)}
        </section>
      )}

      {v.looks.length > 0 && (
        <Card title="Review">
          <ol className="space-y-3" data-testid="review">
            {v.looks.map((look, i) => (
              <li key={i} className={cn("rounded-lg border p-3", look.problems.length ? "border-red-200 bg-red-50/50" : "border-green-200 bg-green-50/50")}>
                <p className="flex items-center gap-2 text-sm font-semibold">
                  <Chip tone={look.problems.length ? "red" : "green"}>{look.problems.length ? "Sent back by the checks" : "Passed the checks"}</Chip>
                  {ACTION[look.proposal.action ?? ""] ?? "No valid proposal"}
                </p>
                {look.problems.map((p) => <p key={p} className="mt-1 text-sm text-red-800">{p}</p>)}
                {i === v.looks.length - 1 && (
                  <>
                    <p className="mt-2 text-sm">{look.proposal.summary}</p>
                    <ul className="mt-2 space-y-2">
                      {look.proposal.claims?.map((c) => <li key={c.text} className="text-sm">{c.text}<EvidenceChips ids={c.evidence_ids} open={open} onOpen={setOpen} /></li>)}
                    </ul>
                    {look.proposal.dropped_claims?.map((c) => <p key={c.text} className="mt-1 text-sm text-slate-500"><Chip tone="amber">Removed: no evidence</Chip> <s>{c.text}</s></p>)}
                  </>
                )}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {(v.plan || v.triage) && (
        <Card title="Investigation">
          <div className="space-y-4">
            {v.triage && <p className="text-sm"><b>Triage:</b> {v.triage.reason} <Chip tone={v.triage.agrees_with_rule ? "green" : "amber"}>{v.triage.agrees_with_rule ? "agrees with the rule that found it" : "differs from the rule; the rule stands"}</Chip></p>}
            {v.plan && <p className="text-sm"><b>Goal:</b> {v.plan.goal}</p>}
            {v.options.length > 0 && (
              <table className="text-sm tabular-nums" data-testid="options">
                <thead className="text-xs uppercase text-slate-500"><tr><th className="pr-6 text-left">Option</th><th className="pr-6 text-right">Freight</th><th className="pr-6 text-right">Late penalty left</th><th className="text-right">Total</th></tr></thead>
                <tbody>{v.options.map((o, i) => <tr key={i} className={i === 0 ? "font-semibold" : ""}><td className="pr-6">{o.mode === "resource" ? `Send from ${o.source_dc}` : o.mode === "expedite" ? "Expedite" : "Wait"}</td><td className="pr-6 text-right">{money(o.freight_cost)}</td><td className="pr-6 text-right">{money(o.penalty)}</td><td className="text-right">{money(o.total)}</td></tr>)}</tbody>
              </table>
            )}
            {v.plan?.tasks.map((t) => (
              <div key={t.specialist} className="border-l-2 border-ai/40 pl-3">
                <p className="text-sm font-semibold">{words(t.specialist)} {v.working.includes(t.specialist) && <span className="animate-pulse font-normal text-ai">is working…</span>}</p>
                <p className="text-xs text-slate-500">{t.task}</p>
                <ul className="mt-1 space-y-2">
                  {bySpecialist.get(t.specialist)?.map((f, i) => (
                    <li key={i} className="text-sm">{f.round > 1 && <Chip tone="blue" className="mr-1">second look</Chip>}{f.text}<EvidenceChips ids={f.evidence_ids} open={open} onOpen={setOpen} /></li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </Card>
      )}
      {!v.runId && !running && <Card><Empty>No agent has looked at this case yet. Press Investigate; it takes about a minute.</Empty></Card>}
      {open && <EvidencePanel id={open} row={v.evidence.get(open)} onClose={() => setOpen(null)} />}
    </div>
  );
}
