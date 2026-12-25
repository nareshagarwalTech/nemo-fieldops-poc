import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Button, Card, Chip, Empty } from "../../../shell/components/ui";
import { getJson } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
import { cn } from "../../../shell/lib/utils";
import type { DemoRun } from "../../../shell/screens/Traces";
import { StateChip } from "../components/StateChip";
import { API, BASE, KIND, money, STATE, type Exception } from "../lib";

interface InboxData {
  exceptions: Exception[];
  states: Record<string, number>;
  data_plane: string;
}
const SEVERITY = { high: "red", medium: "amber", low: "slate" } as const;

export function Inbox() {
  const { switches } = useRun();
  const [data, setData] = useState<InboxData | null>(null);
  const [demo, setDemo] = useState<DemoRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState("");
  const [tenant, setTenant] = useState("");
  const [state, setState] = useState("");
  useEffect(() => {
    getJson<InboxData>(`${API}/exceptions`).then(setData, (e: Error) => setError(e.message));
    getJson<DemoRun[]>(`${API}/demo-runs`).then(setDemo, () => setDemo([]));
  }, []);
  const rows = useMemo(
    () =>
      (data?.exceptions ?? [])
        .filter((x) => (!kind || x.kind === kind) && (!tenant || x.tenant_id === tenant) && (!state || x.state === state))
        .sort((a, b) => a.detected_at.localeCompare(b.detected_at)),
    [data, kind, tenant, state],
  );
  const tenants = [...new Set(data?.exceptions.map((x) => x.tenant_id))].sort();
  return (
    <div className="mx-auto max-w-[1500px] space-y-4">
      <section className="hero-grid rounded-2xl px-6 py-5 text-white shadow-lg">
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-ember">Supply chain and order to cash</p>
        <h1 className="font-display text-4xl font-bold uppercase leading-none">Exception inbox</h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-300">
          Rules find the exceptions in the event stream. Pick one, and a team of agents gathers evidence and drafts an action. A person decides.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          {Object.entries(STATE).filter(([id]) => data?.states[id]).map(([id, s]) => (
            <HelpTip key={id} id="desk.tile">
              <button className={cn("rounded-xl px-4 py-2 text-left", state === id ? "bg-ember text-white" : "bg-white/10 hover:bg-white/20")} onClick={() => setState(state === id ? "" : id)} aria-pressed={state === id}>
                <span className="block font-display text-2xl font-bold leading-none">{data?.states[id]}</span>
                <span className="text-xs">{s.label}</span>
              </button>
            </HelpTip>
          ))}
        </div>
      </section>

      {(switches.replay || switches.recordedOnly) && (
        <Card title="Recorded cases">
          {demo.length === 0 && <Empty>No recorded cases yet.</Empty>}
          <div className="flex flex-wrap gap-2">
            {demo.map((d) => (
              <Link key={d.run_id} to={`${BASE}/cases/${d.exception_id}?replay=${d.run_id}`}><Button variant="ghost">{d.title}</Button></Link>
            ))}
          </div>
        </Card>
      )}

      <Card
        title="Exceptions"
        right={
          <span className="flex flex-wrap items-center gap-2 text-sm">
            <select aria-label="Kind" className="rounded border border-slate-300 px-2 py-1" value={kind} onChange={(e) => setKind(e.target.value)} data-testid="filter-kind">
              <option value="">All kinds</option>
              {Object.entries(KIND).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
            <select aria-label="Company" className="rounded border border-slate-300 px-2 py-1" value={tenant} onChange={(e) => setTenant(e.target.value)}>
              <option value="">Both companies</option>
              {tenants.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </span>
        }
      >
        {error && <p className="text-red-700">{error}</p>}
        {!data && !error && <div className="h-40 animate-pulse rounded bg-slate-100" />}
        {data && rows.length === 0 && <Empty>No exception matches these filters.</Empty>}
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm" data-testid="inbox">
              <thead className="text-xs uppercase text-slate-500">
                <tr><th className="py-1">Kind</th><th>Subject</th><th>Customer</th><th>Company</th><th className="text-right">Size</th><th className="pl-4">Severity</th><th>Found</th><th>State</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((x) => (
                  <tr key={x.exception_id} className="hover:bg-slate-50">
                    <td className="py-1.5"><Link className="font-medium text-sky-700 underline" to={`${BASE}/cases/${x.exception_id}`}>{KIND[x.kind] ?? x.kind}</Link></td>
                    <td className="font-mono text-xs">{x.key}</td>
                    <td className="font-mono text-xs">{x.customer_id ?? "several"}</td>
                    <td>{x.tenant_id}</td>
                    <td className="text-right tabular-nums">{money(x.amount)}</td>
                    <td className="pl-4"><Chip tone={SEVERITY[x.severity as keyof typeof SEVERITY] ?? "slate"}>{x.severity}</Chip></td>
                    <td className="whitespace-nowrap">{x.detected_at.slice(0, 10)}</td>
                    <td><StateChip state={x.state} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
