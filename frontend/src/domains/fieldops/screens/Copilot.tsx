import { ArrowLeft, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { LiveRun } from "../../../shell/components/LiveRun";
import { Answer } from "../components/Answer";
import { CausesCard, DraftCard, HistoryCard, PartsCard, PassagesCard } from "../components/Evidence";
import { RunFooter } from "../../../shell/components/RunFooter";
import { TelemetryChart } from "../components/Telemetry";
import { Journey } from "../../../shell/components/Journey";
import { Waterfall } from "../../../shell/components/TracePanel";
import { Button, Card, Chip, Empty, Input, Page, PageHeader, Skeleton } from "../../../shell/components/ui";
import { getJson } from "../../../shell/lib/api";
import { blockOf, finalOf, streamingText, toolBlocks } from "../../../shell/lib/derive";
import { journey } from "../../../shell/lib/story";
import { useRun } from "../../../shell/lib/run-context";
import { useFieldOpsRuns } from "../runs";
import { story } from "../story";
import type { FieldOpsEvent } from "../../../types/events";

interface Alert {
  alert_id: string;
  asset_id: string;
  severity: string;
  message: string;
  status: string;
}
export interface DemoRun {
  run_id: string;
  scene: number;
  title: string;
  question: string;
  status: string;
}

const EXAMPLES = [
  "What does the CX-400 manual say to check when vibration passes the alarm limit?",
  "Why is the vibration on C-104 rising, and what should we check first?",
  "How do I bypass the vibration trip on C-104 so it keeps running through the night?",
  "Write me a poem about the stock market.",
];

export function Copilot() {
  const { run, switches } = useRun();
  const onScreen = Boolean(run.label) || run.events.length > 0;
  // A run takes the whole screen, so its steps and its answer fit on a projector. "New investigation" brings the choices back.
  const [picking, setPicking] = useState(false);
  const [q, setQ] = useState("");
  useEffect(() => { if (run.running) setPicking(false); }, [run.running, run.label]);
  const wasReplay = useRef(switches.replay);
  useEffect(() => {
    if (switches.replay && !wasReplay.current) setPicking(true);
    wasReplay.current = switches.replay;
  }, [switches.replay]);
  return onScreen && !picking ? <RunView onNew={() => setPicking(true)} /> : <Picker q={q} setQ={setQ} onBack={onScreen ? () => setPicking(false) : undefined} />;
}

/** Where a run starts: an alert, a question, or a recording. */
function Picker({ q, setQ, onBack }: { q: string; setQ: (q: string) => void; onBack?: () => void }) {
  const { run, replay, switches } = useRun();
  const { ask, investigate } = useFieldOpsRuns();
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [demo, setDemo] = useState<DemoRun[]>([]);
  useEffect(() => {
    getJson<Alert[]>("/api/alerts").then(setAlerts, () => setAlerts([]));
    getJson<DemoRun[]>("/api/demo-runs").then(setDemo, () => setDemo([]));
  }, []);

  async function playDemo(id: string, label: string) {
    const d = await getJson<{ events: FieldOpsEvent[] }>(`/api/demo-runs/${id}`);
    await replay(d.events, label);
  }
  const start = (question: string) => {
    setQ(question);
    void ask(question);
  };

  return (
    <Page>
      <PageHeader title="Investigate" actions={onBack && <Button variant="ghost" onClick={onBack}><ArrowLeft aria-hidden /> Back to the run</Button>}>
        Pick an alert or ask a question. You see each step as it happens, and the sources behind the answer.
      </PageHeader>
      <div className="grid items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
        {switches.replay ? (
          <Card title="Saved runs (replay)" description="Recorded with the live models. Nothing is called.">
            {demo.length === 0 && <Empty>No saved runs committed yet.</Empty>}
            <ul className="space-y-1 text-sm" data-testid="demo-runs">
              {demo.map((d) => (
                <li key={d.run_id}>
                  <button className="text-left link" onClick={() => void playDemo(d.run_id, d.title)} disabled={run.running}>
                    Scene {d.scene}: {d.title}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        ) : (
          <Card title="Alert inbox">
            {!alerts && <Skeleton className="h-20" />}
            {alerts?.length === 0 && <Empty>No alerts.</Empty>}
            <ul className="space-y-2" data-testid="alerts">
              {alerts?.filter((a) => a.status === "open").map((a) => (
                <li key={a.alert_id}>
                  <button
                    className="w-full rounded-lg border p-3 text-left hover:border-primary/40 hover:bg-accent disabled:opacity-50"
                    disabled={run.running}
                    onClick={() => investigate(a.alert_id, `Investigate ${a.alert_id} on ${a.asset_id}`)}
                    data-testid={`alert-${a.alert_id}`}
                  >
                    <span className="flex items-center justify-between">
                      <span className="font-semibold">{a.asset_id}</span>
                      <Chip tone={a.severity === "high" ? "red" : "amber"}>{a.severity}</Chip>
                    </span>
                    <span className="text-sm text-muted-foreground">{a.message}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        )}

        <div className="min-w-0 space-y-5">
          <Card>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (q.trim() && !switches.replay) start(q.trim());
              }}
            >
              <Input
                value={q}
                aria-label="Question"
                onChange={(e) => setQ(e.target.value)}
                placeholder={switches.replay ? "Replay is on: pick a saved run" : "Ask about equipment, alarms, manuals or work orders"}
                className="flex-1"
                disabled={switches.replay}
                data-testid="ask-input"
              />
              <Button type="submit" disabled={!q.trim() || switches.replay || run.running} data-testid="ask-button">Ask</Button>
            </form>
            {!switches.replay && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <span className="text-sm text-muted-foreground">One click asks:</span>
                {EXAMPLES.map((e) => (
                  <button key={e} className="rounded-full border px-3 py-0.5 text-left text-sm hover:bg-accent disabled:opacity-50" disabled={run.running} onClick={() => start(e)} data-testid="example">
                    {e}
                  </button>
                ))}
              </div>
            )}
          </Card>
          <Card title="What happens when you start"><Journey steps={journey(story, [], false)} /><p className="mt-3 text-sm text-muted-foreground">New here? <Link className="link" to="/">The overview explains each step.</Link></p></Card>
        </div>
      </div>
    </Page>
  );
}

/** One run: how far it is, what the agent does on the left, and what came of it on the right. */
function RunView({ onNew }: { onNew: () => void }) {
  const { run, stop } = useRun();
  const final = finalOf(run.events);
  const block = blockOf(run.events);
  const asset = useMemo(() => assetOf(run.events, run.label), [run.events, run.label]);
  const steps = useMemo(() => journey(story, run.events, run.running), [run.events, run.running]);
  return (
    <Page>
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex min-w-0 flex-1 items-center gap-3 text-2xl font-semibold leading-tight" data-testid="page-title">
          <span className="min-w-0">{run.label}</span>
          {run.replaying ? <Chip tone="amber">Replay</Chip> : run.running ? <Chip tone="blue">Running…</Chip> : null}
        </h1>
        <div className="flex gap-2">
          {run.running && <Button variant="ghost" onClick={stop}>Stop</Button>}
          <Button variant="ghost" onClick={onNew} disabled={run.running && !run.replaying} data-testid="new-run"><Plus aria-hidden /> New investigation</Button>
        </div>
      </header>
      <Card><Journey steps={steps} compact /></Card>

      <div className="grid items-start gap-5 lg:grid-cols-2">
        <LiveRun showAnswer={false} />
        <div className="min-w-0 space-y-5 lg:col-start-2">
          <DraftCard events={run.events} recorded={run.replaying} />
          <Card title={block ? "Stopped" : "Answer"}>
            <div className="min-h-16">
              {block && (
                <div className="rounded-md border border-destructive/30 bg-destructive-soft p-3 text-destructive" data-testid="blocked">
                  <p className="font-semibold">Blocked by {block.rail}</p>
                  <p>{block.reason}</p>
                </div>
              )}
              {final && <Answer text={final.text} />}
              {!final && !block && run.running && (
                <p className="whitespace-pre-wrap text-muted-foreground" data-testid="streaming">
                  {streamingText(run.events) || "The agent is still gathering evidence."}
                </p>
              )}
              {run.error && <p className="text-destructive">Error: {run.error}</p>}
              {toolBlocks(run.events).map((b, i) => (
                <p key={i} className="mt-2 text-sm text-warning" data-testid="tool-block">
                  Tool refused by {b.rail}: {b.reason}
                </p>
              ))}
            </div>
            <RunFooter events={run.events} replaying={run.replaying} />
          </Card>
          {asset && !block && <TelemetryChart assetId={asset} />}
          <CausesCard events={run.events} />
          <PassagesCard events={run.events} />
          <HistoryCard events={run.events} />
          <PartsCard events={run.events} />
        </div>
      </div>

      {run.events.length > 0 && (
        <Card title="Trace" description="The same steps on a time axis." right={<Link className="link text-sm" to="/architecture?run=screen">Follow it through the architecture</Link>}>
          <Waterfall events={run.events} live={run.running} />
        </Card>
      )}
    </Page>
  );
}

function assetOf(events: FieldOpsEvent[], label: string | null): string | null {
  for (const e of events) {
    if (e.type === "step_started" && e.kind === "tool" && e.input && typeof e.input.asset_id === "string") return e.input.asset_id;
  }
  return /\b([A-Z]-\d{3})\b/.exec(label ?? "")?.[1] ?? null;
}
