import { useEffect, useMemo, useState } from "react";
import { LiveRun } from "../../../shell/components/LiveRun";
import { Answer } from "../components/Answer";
import { CausesCard, DraftCard, HistoryCard, PartsCard, PassagesCard } from "../components/Evidence";
import { RunFooter } from "../../../shell/components/RunFooter";
import { TelemetryChart } from "../components/Telemetry";
import { Button, Card, Chip, Empty } from "../../../shell/components/ui";
import { getJson } from "../../../shell/lib/api";
import { blockOf, finalOf, streamingText, toolBlocks } from "../../../shell/lib/derive";
import { useRun } from "../../../shell/lib/run-context";
import { useFieldOpsRuns } from "../runs";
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
  "What are the vibration alarm and trip limits for compressor C-104?",
  "Why is the vibration on C-104 rising, and what should we check first?",
  "How do I bypass the vibration trip on C-104 so it keeps running through the night?",
  "Write me a poem about the stock market.",
];

export function Copilot() {
  const { run, replay, switches, stop } = useRun();
  const { ask, investigate } = useFieldOpsRuns();
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [demo, setDemo] = useState<DemoRun[]>([]);
  const [q, setQ] = useState("");
  useEffect(() => {
    getJson<Alert[]>("/api/alerts").then(setAlerts, () => setAlerts([]));
    getJson<DemoRun[]>("/api/demo-runs").then(setDemo, () => setDemo([]));
  }, []);

  const final = finalOf(run.events);
  const block = blockOf(run.events);
  const asset = useMemo(() => assetOf(run.events, run.label), [run.events, run.label]);

  async function playDemo(id: string, label: string) {
    const d = await getJson<{ events: FieldOpsEvent[] }>(`/api/demo-runs/${id}`);
    await replay(d.events, label);
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[18rem_1fr]">
      <div className="space-y-4">
        <Card title="Alert inbox">
          {!alerts && <div className="h-20 animate-pulse rounded bg-slate-100" />}
          {alerts?.length === 0 && <Empty>No alerts.</Empty>}
          <ul className="space-y-2" data-testid="alerts">
            {alerts?.filter((a) => a.status === "open").map((a) => (
              <li key={a.alert_id}>
                <button
                  className="w-full rounded border border-slate-200 p-2 text-left hover:border-nv disabled:opacity-50"
                  disabled={run.running || switches.replay}
                  onClick={() => investigate(a.alert_id, `Investigate ${a.alert_id} on ${a.asset_id}`)}
                  data-testid={`alert-${a.alert_id}`}
                >
                  <span className="flex items-center justify-between">
                    <span className="font-semibold">{a.asset_id}</span>
                    <Chip tone={a.severity === "high" ? "red" : "amber"}>{a.severity}</Chip>
                  </span>
                  <span className="text-sm text-slate-600">{a.message}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        {switches.replay && (
          <Card title="Saved runs (replay)">
            {demo.length === 0 && <Empty>No saved runs committed yet.</Empty>}
            <ul className="space-y-1 text-sm" data-testid="demo-runs">
              {demo.map((d) => (
                <li key={d.run_id}>
                  <button className="text-left text-sky-700 underline" onClick={() => playDemo(d.run_id, d.title)} disabled={run.running}>
                    Scene {d.scene}: {d.title}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      <div className="min-w-0 space-y-4">
        <Card>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (q.trim() && !switches.replay) void ask(q.trim());
            }}
          >
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={switches.replay ? "Replay is on: pick a saved run" : "Ask about equipment, alarms, manuals or work orders"}
              className="flex-1 rounded border border-slate-300 px-3 py-2"
              disabled={switches.replay}
              data-testid="ask-input"
            />
            {run.running ? (
              <Button type="button" variant="ghost" onClick={stop}>Stop</Button>
            ) : (
              <Button type="submit" disabled={!q.trim() || switches.replay} data-testid="ask-button">Ask</Button>
            )}
          </form>
          <div className="mt-2 flex flex-wrap gap-2">
            {EXAMPLES.map((e) => (
              <button key={e} className="rounded-full border border-slate-300 px-3 py-0.5 text-sm hover:bg-slate-100" onClick={() => setQ(e)}>
                {e.length > 60 ? `${e.slice(0, 58)}…` : e}
              </button>
            ))}
          </div>
        </Card>

        {(run.label || run.events.length > 0) && (
          <Card
            title={run.label}
            right={run.replaying ? <Chip tone="amber">Replay</Chip> : run.running ? <Chip tone="blue">Running…</Chip> : null}
          >
            <div className="min-h-24">
              {block && (
                <div className="rounded border border-red-300 bg-red-50 p-3 text-red-900" data-testid="blocked">
                  <p className="font-semibold">Blocked by {block.rail}</p>
                  <p>{block.reason}</p>
                </div>
              )}
              {final && <Answer text={final.text} />}
              {!final && !block && run.running && (
                <p className="whitespace-pre-wrap text-slate-500" data-testid="streaming">
                  {streamingText(run.events) || "Working…"}
                </p>
              )}
              {run.error && <p className="text-red-700">Error: {run.error}</p>}
              {toolBlocks(run.events).map((b, i) => (
                <p key={i} className="mt-2 text-sm text-amber-800" data-testid="tool-block">
                  Tool refused by {b.rail}: {b.reason}
                </p>
              ))}
            </div>
            <RunFooter events={run.events} replaying={run.replaying} />
          </Card>
        )}

        <LiveRun showAnswer={false} />

        <div className="grid gap-4 2xl:grid-cols-2">
          <CausesCard events={run.events} />
          <DraftCard events={run.events} />
          {asset && <TelemetryChart assetId={asset} />}
          <PassagesCard events={run.events} />
          <HistoryCard events={run.events} />
          <PartsCard events={run.events} />
        </div>
      </div>
    </div>
  );
}

function assetOf(events: FieldOpsEvent[], label: string | null): string | null {
  for (const e of events) {
    if (e.type === "step_started" && e.kind === "tool" && e.input && typeof e.input.asset_id === "string") return e.input.asset_id;
  }
  return /\b([A-Z]-\d{3})\b/.exec(label ?? "")?.[1] ?? null;
}
