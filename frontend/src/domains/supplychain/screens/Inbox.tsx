import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Button, Card, Chip, Empty, Page, PageHeader, Select } from "../../../shell/components/ui";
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
    <Page>
      
      <PageHeader title="Exception inbox">
        Rules find the exceptions in the event stream. Pick one, and a team of agents gathers evidence and drafts an action. A person decides.
      </PageHeader>
        <div className="flex flex-wrap gap-2">
          {Object.entries(STATE).filter(([id]) => data?.states[id]).map(([id, s]) => (
            <HelpTip key={id} id="desk.tile">
              <button className={cn("min-w-28 rounded-lg border bg-card px-4 py-2.5 text-left shadow-sm hover:bg-accent", state === id && "border-primary ring-2 ring-ring/20")} onClick={() => setState(state === id ? "" : id)} aria-pressed={state === id}>
                <span className="block text-2xl font-semibold leading-none tabular-nums">{data?.states[id]}</span>
                <span className="text-xs">{s.label}</span>
              </button>
            </HelpTip>
          ))}
        </div>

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
            <Select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} data-testid="filter-kind">
              <option value="">All kinds</option>
              {Object.entries(KIND).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </Select>
            <Select aria-label="Company" value={tenant} onChange={(e) => setTenant(e.target.value)}>
              <option value="">Both companies</option>
              {tenants.map((t) => <option key={t} value={t}>{t}</option>)}
            </Select>
          </span>
        }
      >
        {error && <p className="text-destructive">{error}</p>}
        {!data && !error && <div className="h-40 animate-pulse rounded-lg bg-secondary-hover/70" />}
        {data && rows.length === 0 && <Empty>No exception matches these filters.</Empty>}
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm" data-testid="inbox">
              <thead className="text-xs text-muted-foreground">
                <tr><th className="py-1">Kind</th><th>Subject</th><th>Customer</th><th>Company</th><th className="text-right">Size</th><th className="pl-4">Severity</th><th>Found</th><th>State</th></tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((x) => (
                  <tr key={x.exception_id} className="hover:bg-accent">
                    <td className="py-1.5"><Link className="font-medium link" to={`${BASE}/cases/${x.exception_id}`}>{KIND[x.kind] ?? x.kind}</Link></td>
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
    </Page>
  );
}
