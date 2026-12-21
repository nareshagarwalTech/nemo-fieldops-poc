import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { HelpTip } from "../components/HelpTip";
import { LiveRun } from "../components/LiveRun";
import { StatusChip } from "../components/StatusChip";
import { Button, Card, Chip, Empty } from "../components/ui";
import type { HelpId } from "../help/help-content";
import { getJson } from "../lib/api";
import { useRun } from "../lib/run-context";
import { cn } from "../lib/utils";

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
interface AssetState {
  asset_id: string;
  name: string;
  state: "ok" | "alarm" | "trip";
  crossed: Array<{ signal: string; value: number; limit: number; level: string }>;
  as_of: string;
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
const sevTone = (s: string) => (s === "high" ? "red" : s === "medium" ? "amber" : "slate") as "red" | "amber" | "slate";

function Tile({ help, label, value, sub, tone, testId }: { help: HelpId; label: string; value: ReactNode; sub?: ReactNode; tone?: "warn" | "ok"; testId?: string }) {
  return (
    <HelpTip id={help}>
      <div
        className={cn("min-w-36 rounded-lg border bg-white p-3 shadow-sm", tone === "warn" ? "border-amber-300" : "border-slate-200")}
        data-testid={testId}
      >
        <p className="text-sm text-slate-600">{label}</p>
        <p className={cn("text-2xl font-semibold", tone === "warn" && "text-amber-700")}>{value}</p>
        {sub && <p className="text-xs text-slate-500">{sub}</p>}
      </div>
    </HelpTip>
  );
}

function Table({ head, children, testId }: { head: string[]; children: ReactNode; testId?: string }) {
  return (
    <div className="overflow-auto">
      <table className="w-full border-collapse text-sm" data-testid={testId}>
        <thead>
          <tr>{head.map((h) => <th key={h} className="border-b px-2 py-1 text-left font-semibold">{h}</th>)}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
const td = "border-b px-2 py-1 align-top";
const dataLink = (sql: string) => `/data?sql=${encodeURIComponent(sql)}`;

function Technician({ d }: { d: TechDash }) {
  const { investigate, workOrderRun, run } = useRun();
  const toLive = () => requestAnimationFrame(() => document.getElementById("live-run")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  const k = d.kpis;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-3">
        <Tile help="kpi.open_alerts" label="Open alerts" value={k.open_alerts} sub={`${k.high_alerts} high severity`} tone={k.high_alerts ? "warn" : undefined} testId="kpi-open-alerts" />
        <Tile help="kpi.not_investigated" label="Not yet investigated" value={k.not_investigated} tone={k.not_investigated ? "warn" : "ok"} />
        <Tile help="kpi.assets_in_alarm" label="Assets in alarm now" value={`${k.assets_in_alarm}/${k.assets}`} sub="latest reading vs limits" tone={k.assets_in_alarm ? "warn" : "ok"} />
        <Tile help="kpi.drafts_waiting" label="Drafts with the planner" value={k.drafts_waiting} />
        <Tile help="kpi.ready_to_work" label="Approved, ready to work" value={k.ready_to_work} />
      </div>

      <Card title="Your actions: open alerts" right={<span className="text-sm text-slate-500">highest severity first</span>}>
        {d.alerts.length === 0 ? <Empty>No open alerts.</Empty> : (
          <Table head={["Severity", "Alert", "What happened", "Raised", "Investigated", "Action"]} testId="dash-alerts">
            {d.alerts.map((a) => (
              <tr key={a.alert_id}>
                <td className={td}><Chip tone={sevTone(a.severity)}>{a.severity}</Chip></td>
                <td className={cn(td, "font-mono")}>{a.alert_id}<br /><span className="text-slate-500">{a.asset_id}</span></td>
                <td className={td}>{a.message}</td>
                <td className={cn(td, "whitespace-nowrap")}>{a.raised_at.slice(0, 16).replace("T", " ")}</td>
                <td className={td}>
                  {a.investigations ? (
                    <>{a.investigations}× {a.last_run_id && <Link className="text-sky-700 underline" to={`/traces/${a.last_run_id}`}>last trace</Link>}</>
                  ) : <span className="text-amber-700">not yet</span>}
                </td>
                <td className={td}>
                  <Button
                    disabled={run.running}
                    data-testid={`dash-investigate-${a.alert_id}`}
                    onClick={() => { void investigate(a.alert_id, `Investigate ${a.alert_id} on ${a.asset_id}`); toLive(); }}
                  >
                    Investigate
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Approved work: get a brief before, a summary after">
          {d.ready.length === 0 ? <Empty>No approved work orders yet. They appear here once a planner approves a draft.</Empty> : (
            <Table head={["Work order", "Asset", "Approved by", "Action"]}>
              {d.ready.map((w) => (
                <tr key={w.wo_id}>
                  <td className={td}><Link className="font-mono text-sky-700 underline" to={`/work-orders/${w.wo_id}`}>{w.wo_id}</Link><br />{w.title}</td>
                  <td className={td}>{w.asset_id}</td>
                  <td className={td}>{w.approved_by ?? "–"}</td>
                  <td className={cn(td, "space-x-1 whitespace-nowrap")}>
                    <Button variant="ghost" disabled={run.running} onClick={() => { void workOrderRun(w.wo_id, "brief", `Pre-work brief for ${w.wo_id}`); toLive(); }}>Brief</Button>
                    <Button variant="ghost" disabled={run.running} onClick={() => { void workOrderRun(w.wo_id, "summary", `Post-work summary for ${w.wo_id}`); toLive(); }}>Summary</Button>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Card>

        <Card title="Asset health now">
          <Table head={["Asset", "State", "Signals over limit"]} testId="dash-assets">
            {d.assets.map((a) => (
              <tr key={a.asset_id}>
                <td className={td}><span className="font-mono">{a.asset_id}</span> {a.name}</td>
                <td className={td}><Chip tone={a.state === "ok" ? "green" : a.state === "trip" ? "red" : "amber"}>{a.state}</Chip></td>
                <td className={td}>{a.crossed.map((c) => `${c.signal} ${c.value} (limit ${c.limit})`).join(", ") || "–"}</td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-slate-500">Latest reading {d.assets[0]?.as_of.slice(0, 16).replace("T", " ")} UTC.</p>
        </Card>
      </div>

      <Card title="Drafts waiting for a planner">
        {d.drafts.length === 0 ? <Empty>None.</Empty> : (
          <Table head={["Work order", "Asset", "Waiting", "Status"]}>
            {d.drafts.slice(0, 8).map((w) => (
              <tr key={w.wo_id}>
                <td className={td}><Link className="font-mono text-sky-700 underline" to={`/work-orders/${w.wo_id}`}>{w.wo_id}</Link> {w.title}</td>
                <td className={td}>{w.asset_id}</td>
                <td className={td}>{age(w.age_hours)}</td>
                <td className={td}><StatusChip status={w.status} /></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

function Planner({ d }: { d: PlannerDash }) {
  const k = d.kpis;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-3">
        <Tile help="kpi.awaiting_approval" label="Awaiting your approval" value={k.awaiting_approval} sub={k.oldest_draft_hours !== null ? `oldest ${age(k.oldest_draft_hours)}` : undefined} tone={k.awaiting_approval ? "warn" : "ok"} testId="kpi-awaiting" />
        <Tile help="kpi.decisions_7d" label="Decisions, last 7 days" value={`${k.approved_7d} / ${k.rejected_7d}`} sub="approved / rejected" />
        <Tile help="kpi.time_to_decide" label="Median time to decide" value={k.median_hours_to_decide === null ? "–" : age(k.median_hours_to_decide)} sub="draft opened to decision" />
        <Tile help="kpi.repeat_failures" label="Repeat failures" value={k.repeat_failures} sub={`same mode 3+ times, ${d.repeat_window_days} days`} tone={k.repeat_failures ? "warn" : undefined} />
        <Tile help="kpi.parts_low" label="Parts at or below stock 1" value={k.parts_low} sub={`${d.parts_low.filter((p) => p.needed_by_draft).length} needed by a draft`} tone={d.parts_low.some((p) => p.needed_by_draft) ? "warn" : undefined} />
      </div>

      <Card title="Your actions: drafts to approve or reject" right={<span className="text-sm text-slate-500">oldest first</span>}>
        {d.awaiting.length === 0 ? <Empty>Nothing waiting.</Empty> : (
          <Table head={["Work order", "Asset", "Failure mode", "Priority", "Waiting", "Drafted by run", "Action"]} testId="dash-awaiting">
            {d.awaiting.map((w) => (
              <tr key={w.wo_id}>
                <td className={td}><span className="font-mono">{w.wo_id}</span><br />{w.title}</td>
                <td className={td}>{w.asset_id}</td>
                <td className={td}>{w.failure_mode ?? "–"}</td>
                <td className={td}>{w.priority ?? "–"}</td>
                <td className={cn(td, (w.age_hours ?? 0) > 24 && "font-semibold text-amber-700")}>{age(w.age_hours)}</td>
                <td className={td}>{w.run_id ? <Link className="text-sky-700 underline" to={`/traces/${w.run_id}`}>trace</Link> : "–"}</td>
                <td className={td}><Link to={`/work-orders/${w.wo_id}`} data-testid={`dash-review-${w.wo_id}`}><Button>Review</Button></Link></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Repeat failures: candidates for a root-cause review">
          {d.repeat_failures.length === 0 ? <Empty>None.</Empty> : (
            <Table head={["Asset", "Failure mode", "Work orders", "Action"]}>
              {d.repeat_failures.map((r) => (
                <tr key={`${r.asset_id}-${r.failure_mode}`}>
                  <td className={td}><span className="font-mono">{r.asset_id}</span> {r.name}</td>
                  <td className={td}>{r.failure_mode}</td>
                  <td className={td}>{r.count}</td>
                  <td className={td}>
                    <Link className="text-sky-700 underline" to={dataLink(`SELECT wo_id, opened, closed, title, cause_code, labour_hours\nFROM work_orders\nWHERE asset_id = '${r.asset_id}' AND failure_mode = '${r.failure_mode}'\nORDER BY opened DESC`)}>
                      See history
                    </Link>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Card>

        <Card title="Parts to reorder">
          {d.parts_low.length === 0 ? <Empty>Stock is fine.</Empty> : (
            <Table head={["Part", "On hand", "Lead time", "Needed by a draft"]}>
              {d.parts_low.map((p) => (
                <tr key={p.part_no} className={cn(p.needed_by_draft && "bg-amber-50")}>
                  <td className={td}><span className="font-mono">{p.part_no}</span><br />{p.description}</td>
                  <td className={td}>{p.stock}</td>
                  <td className={td}>{p.lead_time_days} d</td>
                  <td className={td}>{p.needed_by_draft ? <span className="font-semibold text-amber-700">yes</span> : "–"}</td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>

      <Card title="Recent decisions">
        {d.decisions.length === 0 ? <Empty>No decisions yet.</Empty> : (
          <Table head={["When (UTC)", "Work order", "Decision", "By", "Reason"]}>
            {d.decisions.map((r) => (
              <tr key={`${r.wo_id}-${r.at}`}>
                <td className={td}>{r.at.slice(0, 16).replace("T", " ")}</td>
                <td className={td}><Link className="font-mono text-sky-700 underline" to={`/work-orders/${r.wo_id}`}>{r.wo_id}</Link></td>
                <td className={td}><StatusChip status={r.decision} /></td>
                <td className={td}>{r.actor}</td>
                <td className={td}>{r.reason || "–"}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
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

  const title = switches.role === "planner" ? "Planner dashboard" : "Technician dashboard";
  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between gap-2">
        <h1 className="text-xl font-semibold" data-testid="dash-title">{title}</h1>
        <span className="text-sm text-slate-500">Switch the role at the top to see the other view.</span>
      </div>
      <div id="live-run"><LiveRun /></div>
      {error && <p className="text-red-700">{error}</p>}
      {!data && !error && <div className="h-24 animate-pulse rounded bg-slate-100" />}
      {data?.role === "technician" && switches.role === "technician" && <Technician d={data} />}
      {data?.role === "planner" && switches.role === "planner" && <Planner d={data} />}
    </div>
  );
}
