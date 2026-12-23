import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Waterfall } from "../../../shell/components/TracePanel";
import { Button, Card, Chip, Empty } from "../../../shell/components/ui";
import { getJson } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
import { ms } from "../../../shell/lib/utils";
import type { FieldOpsEvent } from "../../../types/events";
import type { DemoRun } from "./Copilot";

interface RunSummary {
  run_id: string;
  kind: string;
  question: string;
  status: string;
  trace_id: string | null;
  started_at: number;
  finished_at: number | null;
}
interface RunDetail extends RunSummary {
  events: FieldOpsEvent[];
  audit: Record<string, unknown> | null;
}

export function Traces() {
  const { id } = useParams();
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [demo, setDemo] = useState<DemoRun[]>([]);
  useEffect(() => {
    getJson<RunSummary[]>("/api/runs?limit=50").then(setRuns, () => setRuns([]));
    getJson<DemoRun[]>("/api/demo-runs").then(setDemo, () => setDemo([]));
  }, []);
  return (
    <div className="grid gap-4 lg:grid-cols-[24rem_1fr]">
      <div className="space-y-4">
        <Card title="Runs">
          {!runs && <div className="h-24 animate-pulse rounded bg-slate-100" />}
          {runs?.length === 0 && <Empty>No runs on this server yet.</Empty>}
          <ul className="space-y-1 text-sm" data-testid="runs">
            {runs?.map((r) => (
              <li key={r.run_id}>
                <Link to={`/traces/${r.run_id}`} className="block rounded p-1 hover:bg-slate-100">
                  <span className="flex justify-between"><span className="font-mono text-xs">{r.run_id}</span><Chip tone={r.status === "succeeded" ? "green" : r.status === "blocked" ? "red" : "slate"}>{r.status}</Chip></span>
                  <span className="line-clamp-1">{r.question}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Saved demo runs">
          <ul className="space-y-1 text-sm">
            {demo.map((d) => (
              <li key={d.run_id}><Link className="text-sky-700 underline" to={`/traces/demo:${d.run_id}`}>Scene {d.scene}: {d.title}</Link></li>
            ))}
          </ul>
        </Card>
      </div>
      {id ? <RunView id={id} /> : <Card title="Trace"><Empty>Select a run.</Empty></Card>}
    </div>
  );
}

function RunView({ id }: { id: string }) {
  const { replay } = useRun();
  const nav = useNavigate();
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [raw, setRaw] = useState(false);
  useEffect(() => {
    setRun(null);
    const path = id.startsWith("demo:") ? `/api/demo-runs/${id.slice(5)}` : `/api/runs/${id}`;
    getJson<RunDetail>(path).then(setRun, (e: Error) => setError(e.message));
  }, [id]);
  if (error) return <Card title={id}><p className="text-red-700">{error}</p></Card>;
  if (!run) return <Card title={id}><div className="h-40 animate-pulse rounded bg-slate-100" /></Card>;
  const dur = run.finished_at && run.started_at ? (run.finished_at - run.started_at) * 1000 : null;
  return (
    <Card
      title={<span className="font-mono text-sm">{run.run_id}</span>}
      right={
        <div className="flex gap-2">
          <Button variant="ghost" onClick={() => setRaw(!raw)}>{raw ? "Waterfall" : "Raw events"}</Button>
          <Button
            onClick={() => {
              void replay(run.events, `Replay: ${run.question}`);
              nav("/");
            }}
            data-testid="replay-button"
          >
            Replay
          </Button>
        </div>
      }
    >
      <p className="mb-1">{run.question}</p>
      <p className="mb-3 text-sm text-slate-500">trace {run.trace_id} · {ms(dur)} · {run.events.length} events</p>
      {raw ? (
        <pre className="max-h-[60vh] overflow-auto rounded bg-slate-900 p-2 text-xs text-slate-100" data-testid="raw-events">
          {run.events.map((e) => JSON.stringify(e)).join("\n")}
        </pre>
      ) : (
        <Waterfall events={run.events} />
      )}
    </Card>
  );
}
