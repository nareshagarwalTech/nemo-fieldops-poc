import { Play, Workflow } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Journey } from "../components/Journey";
import { SpanTree } from "../components/SpanTree";
import { Waterfall } from "../components/TracePanel";
import { Button, Card, Chip, Empty, Page, PageHeader, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "../components/ui";
import { getJson } from "../lib/api";
import { useRun } from "../lib/run-context";
import { journey } from "../lib/story";
import { cn, ms } from "../lib/utils";
import type { FieldOpsEvent } from "../../types/events";
import { useBase, useDomain } from "../domain";

export interface DemoRun {
  run_id: string;
  scene: number;
  title: string;
  exception_id?: string | null;
}

interface RunSummary {
  run_id: string;
  kind: string;
  question: string;
  status: string;
  trace_id: string | null;
  started_at: number;
  finished_at: number | null;
}
export interface RunDetail extends RunSummary {
  events: FieldOpsEvent[];
  audit: Record<string, unknown> | null;
}

/** `playAt` is the page that shows a replayed run. `api` is where the domain's runs are served. */
export function Traces({ api = "/api", playAt }: { api?: string; playAt: (run: RunDetail) => string }) {
  const base = useBase();
  const { id } = useParams();
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [demo, setDemo] = useState<DemoRun[]>([]);
  useEffect(() => {
    getJson<RunSummary[]>(`${api}/runs?limit=50`).then(setRuns, () => setRuns([]));
    getJson<DemoRun[]>(`${api}/demo-runs`).then(setDemo, () => setDemo([]));
  }, [api]);
  const row = (on: boolean) => cn("block rounded-md px-2.5 py-2 text-sm hover:bg-accent", on && "bg-accent");
  return (
    <Page>
      <PageHeader title="Traces">Every run leaves a complete record: each model call, tool call and check, with its input, output, time and tokens.</PageHeader>
      <div className="grid items-start gap-5 lg:grid-cols-[21rem_minmax(0,1fr)]">
        <div className="space-y-5">
          <Card title="Recorded runs" description="Saved with the code, for the demo.">
            <ul className="-mx-2.5 space-y-0.5" data-testid="demo-list">
              {demo.map((d) => <li key={d.run_id}><Link className={row(id === `demo:${d.run_id}`)} to={`${base}/traces/demo:${d.run_id}`}>{d.title}</Link></li>)}
            </ul>
          </Card>
          <Card title="Runs on this server">
            {!runs && <Skeleton className="h-24" />}
            {runs?.length === 0 && <Empty>No runs yet. Start one, and it is listed here.</Empty>}
            <ul className="-mx-2.5 max-h-[32rem] space-y-0.5 overflow-auto" data-testid="runs">
              {runs?.map((r) => (
                <li key={r.run_id}>
                  <Link to={`${base}/traces/${r.run_id}`} className={row(id === r.run_id)}>
                    <span className="line-clamp-2">{r.question}</span>
                    <span className="mt-1 flex items-center justify-between gap-2 text-xs text-muted-foreground"><span>{new Date(r.started_at * 1000).toLocaleString()}</span><Chip tone={r.status === "succeeded" ? "green" : r.status === "blocked" ? "red" : "slate"}>{r.status.replaceAll("_", " ")}</Chip></span>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        </div>
        {id ? <RunView key={id} id={id} api={api} playAt={playAt} /> : <Card title="Pick a run"><Empty>Choose a run on the left to see its steps on a time axis.</Empty></Card>}
      </div>
    </Page>
  );
}

function RunView({ id, api, playAt }: { id: string; api: string; playAt: (run: RunDetail) => string }) {
  const { replay } = useRun();
  const domain = useDomain();
  const nav = useNavigate();
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recorded = id.startsWith("demo:");
  useEffect(() => {
    getJson<RunDetail>(recorded ? `${api}/demo-runs/${id.slice(5)}` : `${api}/runs/${id}`).then(setRun, (e: Error) => {
      // The run on screen may be a recording, which lives at its own address.
      if (recorded) return setError(e.message);
      getJson<RunDetail>(`${api}/demo-runs/${id}`).then(() => nav(`${domain?.base ?? ""}/traces/demo:${id}`, { replace: true }), () => setError(e.message));
    });
  }, [id, api, recorded, nav, domain]);
  const steps = useMemo(() => (domain && run ? journey(domain.story, run.events, false) : []), [domain, run]);
  if (error) return <Card title={id}><p className="text-destructive">{error}</p></Card>;
  if (!run) return <Card title={id}><Skeleton className="h-40" /></Card>;
  const dur = run.finished_at && run.started_at ? (run.finished_at - run.started_at) * 1000 : null;
  return (
    <Card
      title={<span className="line-clamp-3 text-pretty">{run.question}</span>}
      description={<span className="break-all"><span className="font-mono text-xs">trace {run.trace_id}</span> · {ms(dur)} · {run.events.length} events</span>}
      right={
        <div className="flex gap-2">
          <Button variant="ghost" asChild><Link to={`${domain?.base ?? ""}/architecture?run=${id}`}><Workflow aria-hidden /> In the architecture</Link></Button>
          <Button
            onClick={() => {
              const to = playAt(run);
              // A page with `replay=` in its address starts a saved recording itself; other runs are played from here.
              const selfPlaying = recorded && to.includes("replay=");
              if (!selfPlaying) void replay(run.events, `Replay: ${run.question}`);
              void nav(selfPlaying ? to : to.split("?")[0]!);
            }}
            data-testid="replay-button"
          >
            <Play aria-hidden /> Replay
          </Button>
        </div>
      }
    >
      <div className="mb-5 rounded-lg border p-3"><Journey steps={steps} /></div>
      <Tabs defaultValue="steps">
        <TabsList className="mb-3">
          <TabsTrigger value="steps">Steps</TabsTrigger>
          <TabsTrigger value="spans" data-testid="tab-spans">Spans</TabsTrigger>
          <TabsTrigger value="raw" data-testid="tab-raw">Raw events</TabsTrigger>
        </TabsList>
        <TabsContent value="steps"><Waterfall events={run.events} /></TabsContent>
        <TabsContent value="spans"><SpanTree path={recorded ? null : `${api}/runs/${id}/trace`} /></TabsContent>
        <TabsContent value="raw">
          <pre className="max-h-[60vh] overflow-auto rounded-md bg-foreground p-3 text-xs text-background" data-testid="raw-events">{run.events.map((e) => JSON.stringify(e)).join("\n")}</pre>
        </TabsContent>
      </Tabs>
    </Card>
  );
}
