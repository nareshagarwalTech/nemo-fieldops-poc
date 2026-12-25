import { ArrowRight, Clock, History, Loader2, Package, ShieldCheck, Sparkles, Wrench } from "lucide-react";
import { Fragment, useCallback, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { LiveRun } from "../../../shell/components/LiveRun";
import { StatusChip } from "../../../shell/components/StatusChip";
import { Bar, pctTone, Ring, Sparkline } from "../../../shell/components/viz";
import type { HelpId } from "../../../help/help-content";
import { getJson } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
import { useFieldOpsRuns } from "../runs";
import { cn } from "../../../shell/lib/utils";

interface Wo {
  wo_id: string;
  asset_id: string;
  title: string;
  priority: string | null;
  status: string;
  opened: string;
  failure_mode: string | null;
  run_id: string | null;
  approved_by: string | null;
  age_hours: number | null;
}
interface Alert {
  alert_id: string;
  asset_id: string;
  signal: string;
  severity: string;
  message: string;
  raised_at: string;
  investigations: number;
  last_run_id: string | null;
}
interface Focus {
  signal: string;
  unit: string;
  latest: number;
  alarm: number;
  trip: number;
  pct_of_alarm: number;
  points: number[];
}
interface AssetState {
  asset_id: string;
  name: string;
  state: "ok" | "alarm" | "trip";
  crossed: Array<{ signal: string; value: number; limit: number; level: string }>;
  as_of: string;
  focus: Focus | null;
}
interface TechDash {
  role: "technician";
  kpis: { open_alerts: number; high_alerts: number; not_investigated: number; assets_in_alarm: number; assets: number; drafts_waiting: number; ready_to_work: number };
  alerts: Alert[];
  assets: AssetState[];
  ready: Wo[];
  drafts: Wo[];
}
interface PlannerDash {
  role: "planner";
  kpis: {
    awaiting_approval: number;
    oldest_draft_hours: number | null;
    approved_7d: number;
    rejected_7d: number;
    median_hours_to_decide: number | null;
    repeat_failures: number;
    parts_low: number;
  };
  awaiting: Wo[];
  decisions: Array<{ wo_id: string; decision: string; actor: string; at: string; reason: string | null }>;
  repeat_failures: Array<{ asset_id: string; name: string; failure_mode: string; count: number }>;
  parts_low: Array<{ part_no: string; description: string; stock: number; lead_time_days: number; location: string; needed_by_draft: boolean }>;
  repeat_window_days: number;
  low_stock_at: number;
}

const age = (h: number | null) => (h === null ? "–" : h < 48 ? `${Math.round(h)} h` : `${Math.round(h / 24)} d`);
const when = (s: string) => s.slice(0, 16).replace("T", " ");
const human = (s: string | null) => (s ?? "–").replaceAll("_", " ");
const dataLink = (sql: string) => `/data?sql=${encodeURIComponent(sql)}`;

/* ---------- shared pieces ---------- */

function Hero({ eyebrow, title, accent, children, aside }: { eyebrow: string; title: string; accent: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="hero-grid overflow-hidden rounded-2xl px-6 pb-6 pt-5 text-white shadow-lg" data-testid="dash-hero">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-ember">{eyebrow}</p>
          <h1 className="font-display text-4xl font-bold uppercase leading-none tracking-tight" data-testid="dash-title">
            {title} <span className="text-ember">{accent}</span>
          </h1>
        </div>
        {aside}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">{children}</div>
    </section>
  );
}

function Tile({ help, label, value, sub, tone, testId }: { help: HelpId; label: string; value: ReactNode; sub?: ReactNode; tone?: "warn" | "ok" | "alert"; testId?: string }) {
  const dot = tone === "alert" ? "bg-red-500" : tone === "warn" ? "bg-ember" : tone === "ok" ? "bg-emerald-400" : "bg-slate-500";
  return (
    <HelpTip id={help}>
      <div className="h-full w-full rounded-xl border border-white/10 bg-white/[0.06] p-3 backdrop-blur" data-testid={testId}>
        <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
          <span className={cn("h-1.5 w-1.5 rounded-full", dot)} />
          {label}
        </p>
        <p className="mt-1 font-display text-4xl font-bold leading-none">{value}</p>
        {sub && <p className="mt-1 text-xs text-slate-400">{sub}</p>}
      </div>
    </HelpTip>
  );
}

function Section({ title, hint, children, right }: { title: string; hint?: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-display text-xl font-bold uppercase tracking-wide text-ink">{title}</h2>
        {right ?? (hint && <span className="text-sm text-slate-500">{hint}</span>)}
      </div>
      {children}
    </section>
  );
}

function AiButton({ children, onClick, disabled, busy, title, testId }: { children: ReactNode; onClick: () => void; disabled?: boolean; busy?: boolean; title?: string; testId?: string }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      title={title}
      data-testid={testId}
      className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-ai to-indigo-500 px-3 py-1.5 text-sm font-semibold text-white shadow-sm transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40 aria-busy:opacity-100 aria-busy:cursor-progress"
    >
      {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Sparkles className="h-4 w-4" aria-hidden />}
      {children}
    </button>
  );
}

const SEV: Record<string, string> = { high: "bg-red-500", medium: "bg-ember", low: "bg-slate-400" };
const SEV_TEXT: Record<string, string> = { high: "text-red-600", medium: "text-ember-dark", low: "text-slate-500" };

/* ---------- technician ---------- */

function AssetCard({ a }: { a: AssetState }) {
  const f = a.focus;
  const tone = f ? pctTone(f.pct_of_alarm) : "green";
  return (
    <div className="flex flex-col rounded-xl border border-slate-200 bg-gradient-to-b from-white to-slate-50 p-4" data-testid={`asset-card-${a.asset_id}`}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <Link to={`/equipment/${a.asset_id}`} className="font-display text-lg font-bold leading-tight text-ink hover:underline">{a.asset_id}</Link>
          <p className="text-xs text-slate-500">{a.name.replace(a.asset_id, "").trim()}</p>
        </div>
        <span className={cn(
          "rounded-full px-2 py-0.5 text-[11px] font-bold uppercase tracking-wider",
          a.state === "ok" ? "bg-emerald-50 text-emerald-700" : a.state === "trip" ? "bg-red-600 text-white" : "bg-red-50 text-red-700",
        )}>
          {a.state === "ok" ? "healthy" : a.state}
        </span>
      </div>
      {f ? (
        <>
          <div className="mt-2 flex items-center gap-3">
            <Ring pct={f.pct_of_alarm} label={`${a.asset_id} ${f.signal} at ${f.pct_of_alarm}% of its alarm limit`} />
            <div className="text-sm">
              <p className="text-xs uppercase tracking-wider text-slate-500">{f.signal}</p>
              <p className="font-display text-2xl font-bold text-ink">{f.latest} <span className="text-sm font-normal text-slate-500">{f.unit}</span></p>
              <p className="text-xs text-slate-500">alarm {f.alarm} · trip {f.trip}</p>
            </div>
          </div>
          <Sparkline points={f.points} limit={f.alarm} tone={tone} label={`${a.asset_id} ${f.signal}, last 72 hours`} className="mt-2" />
          <p className="text-[11px] text-slate-400">last 72 h · dashed line = alarm</p>
        </>
      ) : <p className="mt-3 text-sm text-slate-500">No telemetry.</p>}
    </div>
  );
}

const BUSY_TITLE = "Another AI run is in progress. Its live steps are shown on this page.";

function Technician({ d }: { d: TechDash }) {
  const { run } = useRun();
  const { investigate, workOrderRun } = useFieldOpsRuns();
  // The alert whose investigation this page started: its live steps open right under that alert.
  const [activeAlert, setActiveAlert] = useState<string | null>(null);
  const scrollTo = (id: string) => setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 60);
  const toLive = () => { setActiveAlert(null); scrollTo("live-run"); };
  const k = d.kpis;
  return (
    <div className="space-y-5">
      <Hero
        eyebrow="Technician · site overview"
        title="Site health,"
        accent="live"
        aside={<p className="text-right text-xs text-slate-400">Latest reading {d.assets[0] ? when(d.assets[0].as_of) : "–"} UTC<br />Synthetic data</p>}
      >
        <Tile help="kpi.open_alerts" label="Open alerts" value={k.open_alerts} sub={`${k.high_alerts} high severity`} tone={k.high_alerts ? "alert" : "ok"} testId="kpi-open-alerts" />
        <Tile help="kpi.not_investigated" label="Not investigated" value={k.not_investigated} sub="no AI run on record" tone={k.not_investigated ? "warn" : "ok"} />
        <Tile help="kpi.assets_in_alarm" label="Assets in alarm" value={`${k.assets_in_alarm}/${k.assets}`} sub="latest reading vs limits" tone={k.assets_in_alarm ? "alert" : "ok"} />
        <Tile help="kpi.drafts_waiting" label="With the planner" value={k.drafts_waiting} sub="drafts awaiting approval" />
        <Tile help="kpi.ready_to_work" label="Ready to work" value={k.ready_to_work} sub="approved work orders" tone={k.ready_to_work ? "ok" : undefined} />
      </Hero>

      {!activeAlert && <div id="live-run"><LiveRun /></div>}

      <Section title="Needs attention" hint="open alerts, highest severity first">
        {d.alerts.length === 0 ? <p className="text-sm text-slate-500">No open alerts.</p> : (
          <ul className="grid gap-3 lg:grid-cols-2" data-testid="dash-alerts">
            {d.alerts.map((a) => (
              <Fragment key={a.alert_id}>
              <li className={cn("relative flex overflow-hidden rounded-xl border bg-white", activeAlert === a.alert_id ? "border-ai ring-2 ring-ai/30" : "border-slate-200")}>
                <span className={cn("w-1.5 shrink-0", SEV[a.severity] ?? "bg-slate-400")} aria-hidden />
                <div className="flex flex-1 flex-col gap-2 p-4">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="font-display text-lg font-bold text-ink">
                      {a.asset_id} <span className="font-sans text-xs font-normal text-slate-500">{a.alert_id}</span>
                    </p>
                    <span className={cn("text-xs font-bold uppercase tracking-wider", SEV_TEXT[a.severity])}>{a.severity}</span>
                  </div>
                  <p className="text-sm text-slate-700">{a.message}</p>
                  <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-slate-500">
                    <span className="inline-flex items-center gap-1"><Clock className="h-3.5 w-3.5" aria-hidden />{when(a.raised_at)}</span>
                    <span>
                      {a.investigations ? (
                        <>Investigated {a.investigations}× {a.last_run_id && <Link className="text-ai underline" to={`/traces/${a.last_run_id}`}>trace</Link>}</>
                      ) : <span className="font-semibold text-ember-dark">Not investigated</span>}
                    </span>
                    <AiButton
                      busy={run.running && activeAlert === a.alert_id}
                      disabled={run.running}
                      title={run.running && activeAlert !== a.alert_id ? BUSY_TITLE : undefined}
                      testId={`dash-investigate-${a.alert_id}`}
                      onClick={() => {
                        setActiveAlert(a.alert_id);
                        void investigate(a.alert_id, `Investigate ${a.alert_id} on ${a.asset_id}`);
                        scrollTo(`live-${a.alert_id}`);
                      }}
                    >
                      {run.running && activeAlert === a.alert_id ? "Investigating…" : "Investigate"}
                    </AiButton>
                  </div>
                </div>
              </li>
              {activeAlert === a.alert_id && (
                <li id={`live-${a.alert_id}`} className="scroll-mt-4 lg:col-span-2" data-testid={`dash-live-${a.alert_id}`}>
                  <LiveRun className="border-ai/40" />
                </li>
              )}
              </Fragment>
            ))}
          </ul>
        )}
      </Section>

      <Section title="Asset health" hint="each asset's signal closest to its alarm limit">
        <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(16rem,1fr))]" data-testid="dash-assets">
          {d.assets.map((a) => <AssetCard key={a.asset_id} a={a} />)}
        </div>
      </Section>

      <div className="grid gap-5 xl:grid-cols-2">
        <Section title="Ready to work" hint="brief before, summary after">
          {d.ready.length === 0 ? <p className="text-sm text-slate-500">No approved work orders yet. They appear here once a planner approves a draft.</p> : (
            <ul className="divide-y divide-slate-100">
              {d.ready.map((w) => (
                <li key={w.wo_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <Link className="font-mono text-sm font-semibold text-ink underline decoration-slate-300" to={`/work-orders/${w.wo_id}`}>{w.wo_id}</Link>
                    <span className="ml-2 text-xs text-slate-500">{w.asset_id} · approved by {w.approved_by ?? "–"}</span>
                    <p className="truncate text-sm text-slate-700">{w.title}</p>
                  </div>
                  <div className="flex gap-2">
                    <AiButton disabled={run.running} title={run.running ? BUSY_TITLE : undefined} onClick={() => { void workOrderRun(w.wo_id, "brief", `Pre-work brief for ${w.wo_id}`); toLive(); }}>Brief</AiButton>
                    <AiButton disabled={run.running} title={run.running ? BUSY_TITLE : undefined} onClick={() => { void workOrderRun(w.wo_id, "summary", `Post-work summary for ${w.wo_id}`); toLive(); }}>Summary</AiButton>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="With the planner" hint="drafts awaiting approval">
          {d.drafts.length === 0 ? <p className="text-sm text-slate-500">None.</p> : (
            <ul className="divide-y divide-slate-100">
              {d.drafts.slice(0, 6).map((w) => (
                <li key={w.wo_id} className="flex items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <Link className="font-mono text-sm font-semibold text-ink underline decoration-slate-300" to={`/work-orders/${w.wo_id}`}>{w.wo_id}</Link>
                    <span className="ml-2 text-xs text-slate-500">{w.asset_id} · waiting {age(w.age_hours)}</span>
                    <p className="truncate text-sm text-slate-700">{w.title}</p>
                  </div>
                  <StatusChip status={w.status} />
                </li>
              ))}
              {d.drafts.length > 6 && <li className="pt-2 text-xs text-slate-500">and {d.drafts.length - 6} more</li>}
            </ul>
          )}
        </Section>
      </div>
    </div>
  );
}

/* ---------- planner ---------- */

function Planner({ d }: { d: PlannerDash }) {
  const k = d.kpis;
  const [allQueue, setAllQueue] = useState(false);
  const queue = allQueue ? d.awaiting : d.awaiting.slice(0, 6);
  const maxRepeat = Math.max(1, ...d.repeat_failures.map((r) => r.count));
  const maxLead = Math.max(1, ...d.parts_low.map((p) => p.lead_time_days));
  const needed = d.parts_low.filter((p) => p.needed_by_draft).length;
  const parts = [...d.parts_low].sort((a, b) => Number(b.needed_by_draft) - Number(a.needed_by_draft) || b.lead_time_days - a.lead_time_days).slice(0, 8);
  return (
    <div className="space-y-5">
      <Hero
        eyebrow="Planner · approval desk"
        title="Decide what"
        accent="gets done"
        aside={<p className="text-right text-xs text-slate-400">The model drafts. You approve.<br />Synthetic data</p>}
      >
        <Tile help="kpi.awaiting_approval" label="Awaiting approval" value={k.awaiting_approval} sub={k.oldest_draft_hours !== null ? `oldest ${age(k.oldest_draft_hours)}` : "queue empty"} tone={k.awaiting_approval ? "warn" : "ok"} testId="kpi-awaiting" />
        <Tile help="kpi.decisions_7d" label="Decided, 7 days" value={`${k.approved_7d}/${k.rejected_7d}`} sub="approved / rejected" />
        <Tile help="kpi.time_to_decide" label="Time to decide" value={k.median_hours_to_decide === null ? "–" : age(k.median_hours_to_decide)} sub="median, draft to decision" />
        <Tile help="kpi.repeat_failures" label="Repeat failures" value={k.repeat_failures} sub={`3+ times in ${d.repeat_window_days} days`} tone={k.repeat_failures ? "warn" : "ok"} />
        <Tile help="kpi.parts_low" label="Parts low" value={k.parts_low} sub={`${needed} needed by a draft`} tone={needed ? "alert" : undefined} />
      </Hero>

      <div id="live-run"><LiveRun /></div>

      <Section title="Approval queue" hint="oldest first; open one to approve or reject">
        {d.awaiting.length === 0 ? <p className="text-sm text-slate-500">Nothing waiting.</p> : (
          <ul className="grid gap-3 lg:grid-cols-2" data-testid="dash-awaiting">
            {queue.map((w) => (
              <li key={w.wo_id} className="flex flex-col gap-2 rounded-xl border border-slate-200 p-4">
                <div className="flex items-baseline justify-between gap-2">
                  <p className="font-mono text-sm font-semibold text-ink">{w.wo_id} <span className="font-sans text-xs font-normal text-slate-500">{w.asset_id}</span></p>
                  <span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", (w.age_hours ?? 0) > 24 ? "bg-ember/15 text-ember-dark" : "bg-slate-100 text-slate-600")}>
                    waiting {age(w.age_hours)}
                  </span>
                </div>
                <p className="text-sm text-slate-700">{w.title}</p>
                <div className="mt-auto flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <span>{human(w.failure_mode)} · priority {w.priority ?? "–"} {w.run_id && <>· <Link className="text-ai underline" to={`/traces/${w.run_id}`}>how the AI got here</Link></>}</span>
                  <Link
                    to={`/work-orders/${w.wo_id}`}
                    data-testid={`dash-review-${w.wo_id}`}
                    className="inline-flex items-center gap-1 rounded-lg bg-ink px-3 py-1.5 text-sm font-semibold text-white hover:bg-slate-800"
                  >
                    Review <ArrowRight className="h-4 w-4" aria-hidden />
                  </Link>
                </div>
              </li>
            ))}
          </ul>
        )}
        {d.awaiting.length > 6 && (
          <button className="mt-3 text-sm font-semibold text-ai underline" onClick={() => setAllQueue(!allQueue)} data-testid="dash-queue-toggle">
            {allQueue ? "Show the oldest 6" : `Show all ${d.awaiting.length}`}
          </button>
        )}
      </Section>

      <div className="grid gap-5 xl:grid-cols-2">
        <Section title="Repeat failures" hint="candidates for a root-cause review">
          {d.repeat_failures.length === 0 ? <p className="text-sm text-slate-500">None.</p> : (
            <ul className="space-y-3">
              {d.repeat_failures.map((r) => (
                <li key={`${r.asset_id}-${r.failure_mode}`}>
                  <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
                    <span><span className="font-display text-base font-bold text-ink">{r.asset_id}</span> <span className="text-slate-600">{human(r.failure_mode)}</span></span>
                    <span className="flex items-center gap-3">
                      <span className="font-display text-lg font-bold text-ink">{r.count}×</span>
                      <Link className="inline-flex items-center gap-1 text-xs text-ai underline" to={dataLink(`SELECT wo_id, opened, closed, title, cause_code, labour_hours\nFROM work_orders\nWHERE asset_id = '${r.asset_id}' AND failure_mode = '${r.failure_mode}'\nORDER BY opened DESC`)}>
                        <History className="h-3.5 w-3.5" aria-hidden />history
                      </Link>
                    </span>
                  </div>
                  <Bar value={r.count} max={maxRepeat} />
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="Parts to reorder" hint={`stock at or below ${d.low_stock_at}`}>
          {d.parts_low.length === 0 ? <p className="text-sm text-slate-500">Stock is fine.</p> : (
            <ul className="space-y-3">
              {parts.map((p) => (
                <li key={p.part_no} className={cn("rounded-lg p-2", p.needed_by_draft && "bg-ember/10 ring-1 ring-ember/40")}>
                  <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
                    <span className="min-w-0">
                      <Package className="mr-1 inline h-3.5 w-3.5 text-slate-400" aria-hidden />
                      <span className="font-mono text-xs font-semibold">{p.part_no}</span>
                      <span className="ml-1 text-slate-600">{p.description}</span>
                    </span>
                    <span className="shrink-0 text-xs text-slate-500">
                      {p.stock} on hand · {p.lead_time_days} d lead{p.needed_by_draft && <span className="ml-1 font-bold text-ember-dark">needed</span>}
                    </span>
                  </div>
                  <Bar value={p.lead_time_days} max={maxLead} tone={p.needed_by_draft ? "ember" : "slate"} />
                </li>
              ))}
              {d.parts_low.length > parts.length && (
                <li className="text-xs text-slate-500">
                  and {d.parts_low.length - parts.length} more ·{" "}
                  <Link className="text-ai underline" to={dataLink(`SELECT part_no, description, stock, lead_time_days, location\nFROM parts WHERE stock <= ${d.low_stock_at}\nORDER BY lead_time_days DESC`)}>see all</Link>
                </li>
              )}
            </ul>
          )}
        </Section>
      </div>

      <Section title="Recent decisions">
        {d.decisions.length === 0 ? <p className="text-sm text-slate-500">No decisions yet.</p> : (
          <ol className="relative space-y-3 border-l border-slate-200 pl-5">
            {d.decisions.map((r) => (
              <li key={`${r.wo_id}-${r.at}`} className="relative">
                <span className={cn("absolute -left-[1.6rem] top-1 flex h-4 w-4 items-center justify-center rounded-full", r.decision === "approved" ? "bg-emerald-500" : "bg-red-500")}>
                  {r.decision === "approved" ? <ShieldCheck className="h-3 w-3 text-white" aria-hidden /> : <Wrench className="h-3 w-3 text-white" aria-hidden />}
                </span>
                <p className="text-sm">
                  <Link className="font-mono font-semibold text-ink underline decoration-slate-300" to={`/work-orders/${r.wo_id}`}>{r.wo_id}</Link>{" "}
                  <StatusChip status={r.decision} /> <span className="text-slate-500">by {r.actor} · {when(r.at)} UTC</span>
                </p>
                {r.reason && <p className="text-xs text-slate-600">{r.reason}</p>}
              </li>
            ))}
          </ol>
        )}
      </Section>
    </div>
  );
}

export function Dashboard() {
  const { switches, run } = useRun();
  const [data, setData] = useState<TechDash | PlannerDash | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    getJson<TechDash | PlannerDash>("/api/dashboard", switches.role)
      .then((d) => { setData(d); setError(null); })
      .catch((e: unknown) => setError(String(e)));
  }, [switches.role]);

  useEffect(() => {
    setData(null);
    load();
  }, [load]);
  useEffect(() => {
    if (!run.running) load();
  }, [run.running, load]);

  return (
    <div className="mx-auto max-w-[1600px] space-y-3">
      {error && <p className="text-red-700">{error}</p>}
      {!data && !error && <div className="hero-grid h-48 animate-pulse rounded-2xl" />}
      {data?.role === "technician" && switches.role === "technician" && <Technician d={data} />}
      {data?.role === "planner" && switches.role === "planner" && <Planner d={data} />}
      <p className="text-center text-xs text-slate-400">Switch the role at the top to see the other dashboard.</p>
    </div>
  );
}
