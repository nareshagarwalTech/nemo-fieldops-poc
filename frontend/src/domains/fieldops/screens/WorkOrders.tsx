import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { StatusChip } from "../../../shell/components/StatusChip";
import { Button, Card, Empty, Input, Page, PageHeader, Select } from "../../../shell/components/ui";
import { getJson, postJson } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
import { useFieldOpsRuns } from "../runs";

interface WorkOrder {
  wo_id: string;
  asset_id: string;
  title: string;
  status: string;
  priority: number | null;
  opened: string | null;
  failure_mode: string | null;
  run_id?: string | null;
  trace_id?: string | null;
  procedure_steps?: Array<{ step: string; chunk_id?: string | null }> | null;
  loto_required?: number | null;
  permit?: string | null;
  estimated_hours?: number | null;
  approval_log?: Array<{ decision: string; actor: string; role: string; at: string; reason: string }>;
}

export function WorkOrders() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { switches } = useRun();
  const [resetMsg, setResetMsg] = useState<string | null>(null);
  const [rows, setRows] = useState<WorkOrder[] | null>(null);
  const [filter, setFilter] = useState("awaiting_approval");
  const load = useCallback(() => {
    getJson<WorkOrder[]>(`/api/work-orders?limit=100${filter ? `&status=${filter}` : ""}`).then(setRows, () => setRows([]));
  }, [filter]);
  useEffect(load, [load]);
  // The newest draft is what a planner came for, so it opens by itself. The address changes too, so it stays open once it is decided.
  const first = !id && filter === "awaiting_approval" ? rows?.[0]?.wo_id : undefined;
  useEffect(() => {
    if (first) navigate(`/work-orders/${first}`, { replace: true });
  }, [first, navigate]);
  return (
    <Page>
      <PageHeader title="Work orders">The agent drafts, a planner decides. Pick one to read it, and to approve or reject it as a planner.</PageHeader>
      <div className="grid gap-4 lg:grid-cols-[1fr_28rem]">
      <Card
        title="Work orders"
        right={
          <span className="flex items-center gap-2">
          {switches.role === "planner" && (
            <Button variant="ghost" data-testid="reset-cmms" onClick={async () => {
              if (!window.confirm("Restore the mock CMMS to its seeded state? Drafts and approvals are discarded.")) return;
              try {
                const r = await postJson<{ work_orders: number }>("/api/admin/reset-cmms", {}, "planner");
                setResetMsg(`Reset: ${r.work_orders} seeded work orders`);
                setRows(null); // the old list still names the deleted draft, and it would open again
                navigate("/work-orders");
                load();
              } catch (e) {
                setResetMsg((e as Error).message);
              }
            }}>Reset demo data</Button>
          )}
          <Select value={filter} onChange={(e) => setFilter(e.target.value)} data-testid="wo-filter">
            <option value="awaiting_approval">Awaiting approval</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="">All</option>
          </Select>
          </span>
        }
      >
        {resetMsg && <p className="mb-2 text-sm text-muted-foreground">{resetMsg}</p>}
        {!rows && <div className="h-24 animate-pulse rounded-lg bg-secondary-hover/70" />}
        {rows?.length === 0 && <Empty>No work orders with this status.{filter === "awaiting_approval" && <> <Link className="link" to="/copilot">Investigate an alert</Link> and the agent drafts one.</>}</Empty>}
        {Boolean(rows?.length) && <table className="w-full text-sm" data-testid="wo-table">
          <thead className="text-left text-xs text-muted-foreground"><tr><th className="pb-2 font-medium">Number</th><th className="pb-2 font-medium">Asset</th><th className="pb-2 font-medium">Work</th><th className="pb-2 text-right font-medium">Status</th></tr></thead>
          <tbody>
            {rows?.map((w) => (
              <tr key={w.wo_id} className={`border-t border-border ${w.wo_id === id ? "bg-muted" : ""}`}>
                <td className="whitespace-nowrap py-2 pr-4 font-mono">
                  <Link to={`/work-orders/${w.wo_id}`} className="link">{w.wo_id}</Link>
                </td>
                <td className="whitespace-nowrap pr-4">{w.asset_id}</td>
                <td className="pr-4">{w.title}</td>
                <td className="text-right"><StatusChip status={w.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>}
      </Card>
      {id ? <Detail key={id} id={id} onChange={load} /> : <Card title="Detail"><Empty>Select a work order.</Empty></Card>}
    </div>
    </Page>
  );
}

function Detail({ id, onChange }: { id: string; onChange: () => void }) {
  const { switches, setSwitch } = useRun();
  const { workOrderRun } = useFieldOpsRuns();
  const navigate = useNavigate();
  const [wo, setWo] = useState<WorkOrder | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const load = useCallback(() => {
    getJson<WorkOrder>(`/api/work-orders/${id}`).then(setWo, (e: Error) => setError(e.message));
  }, [id]);
  useEffect(load, [load]);

  async function decide(decision: "approve" | "reject") {
    setError(null);
    try {
      await postJson(`/api/work-orders/${id}/${decision}`, { reason, actor: "demo-planner" }, switches.role);
      load();
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!wo) return <Card title={id}>{error ? <p className="text-destructive">{error}</p> : <div className="h-24 animate-pulse rounded-lg bg-secondary-hover/70" />}</Card>;
  const planner = switches.role === "planner";
  return (
    <Card title={<span className="font-mono">{wo.wo_id}</span>} right={<span data-testid="wo-status"><StatusChip status={wo.status} /></span>}>
      <div className="space-y-2 text-sm" data-testid="wo-detail">
        <p className="text-base font-medium">{wo.title}</p>
        <p>Asset {wo.asset_id} · priority {wo.priority ?? "–"} · {wo.estimated_hours ?? "–"} h · permit {wo.permit ?? "none"}</p>
        {wo.run_id && (
          <p>
            Drafted by run <Link className="link" to={`/traces/${wo.run_id}`}>{wo.run_id}</Link>
          </p>
        )}
        {wo.status === "awaiting_approval" && (
          <div className="space-y-2 rounded-md border p-2">
            <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (optional)" />
            <div className="flex gap-2">
              <Button onClick={() => decide("approve")} disabled={!planner} data-testid="approve">Approve</Button>
              <Button variant="danger" onClick={() => decide("reject")} disabled={!planner} data-testid="reject">Reject</Button>
            </div>
            {!planner && <p className="flex flex-wrap items-center gap-2 text-muted-foreground">Only a planner can decide. <Button size="sm" variant="ghost" onClick={() => setSwitch("role", "planner")} data-testid="be-planner">Switch to Planner</Button></p>}
          </div>
        )}
        {!!wo.approval_log?.length && (
          <div>
            <p className="font-semibold">Approval log</p>
            <ul data-testid="approval-log">
              {wo.approval_log.map((a, i) => (
                <li key={i}>{a.at}: {a.decision} by {a.actor} ({a.role}){a.reason && `, "${a.reason}"`}</li>
              ))}
            </ul>
          </div>
        )}
        {wo.procedure_steps && (
          <ol className="list-decimal pl-5">
            {wo.procedure_steps.map((s, i) => (
              <li key={i}>{s.step}{s.chunk_id && <span className="ml-1 font-mono text-xs text-muted-foreground">[{s.chunk_id}]</span>}</li>
            ))}
          </ol>
        )}
        {wo.status !== "rejected" && (
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" data-testid="wo-brief" onClick={() => { void workOrderRun(wo.wo_id, "brief", `Pre-work brief for ${wo.wo_id}`); navigate("/copilot"); }}>
              Pre-work brief
            </Button>
            <Button variant="ghost" data-testid="wo-summary" onClick={() => { void workOrderRun(wo.wo_id, "summary", `Post-work summary for ${wo.wo_id}`); navigate("/copilot"); }}>
              Post-work summary
            </Button>
          </div>
        )}
        {error && <p className="text-destructive" data-testid="wo-error">{error}</p>}
      </div>
    </Card>
  );
}
