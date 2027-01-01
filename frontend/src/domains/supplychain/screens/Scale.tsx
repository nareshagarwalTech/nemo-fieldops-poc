import { useCallback, useEffect, useMemo, useState } from "react";
import type { HelpId } from "../../../help/help-content";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Button, Card, Chip, Empty, Page, PageHeader } from "../../../shell/components/ui";
import { getJson, postJson } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
import { TimeChart, type Mark } from "../components/TimeChart";
import { API } from "../lib";

interface Figures { per_minute: number; p50_seconds: number | null; p95_seconds: number | null; tokens_per_minute: number; running: number }
export interface Sample extends Figures {
  at: number;
  lag: number | null;
  workers: number;
  pods?: { name: string; phase: string; ready: boolean }[];
  resumes: number;
  dead: number;
  finished: number;
  tenants: Record<string, Figures>;
  load?: { per_minute: number; sent: number; running: boolean; tenant: string | null } | null;
}
export interface Experiment { title: string; question: string; answer: string; run_at: string; setup: string; marks: Mark[]; samples: Sample[]; result: Record<string, unknown> }
type Live = ({ live: true } & Sample) | { live: false };

const TENANT: Record<string, { name: string; color: string }> = {
  harrowfen: { name: "Harrowfen (large)", color: "var(--lime)" },
  pellbrook: { name: "Pellbrook (small)", color: "var(--violet)" },
};
const ORDER = ["ramp", "kill", "flood", "poison", "limit"];
const KEEP = 240;

function Tile({ id, label, value, note }: { id: string; label: string; value: string; note?: string }) {
  return (
    <HelpTip id={id as HelpId} full>
      <span className="block w-full rounded-xl border bg-card p-3">
        <span className="block text-xs text-muted-foreground">{label}</span>
        <span className="block text-3xl font-semibold tabular-nums">{value}</span>
        <span className="block min-h-4 text-xs text-muted-foreground">{note}</span>
      </span>
    </HelpTip>
  );
}
const n = (v: number | null | undefined, unit = "") => (v == null ? "–" : `${v.toLocaleString()}${unit}`);

function Board({ samples, marks }: { samples: Sample[]; marks: Mark[] }) {
  const now = samples[samples.length - 1];
  const t0 = samples[0]?.at ?? 0;
  const t = samples.map((s) => s.at - t0);
  const line = (name: string, pick: (s: Sample) => number | null) => [{ name, color: TENANT.harrowfen!.color, values: samples.map(pick) }];
  if (!now) return <Empty>No numbers yet.</Empty>;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="scale-tiles">
        <Tile id="desk.scale.lag" label="Waiting in the event log" value={n(now.lag)} />
        <Tile id="desk.scale.workers" label="Agent workers" value={n(now.workers)} note={`${now.running} cases in work`} />
        <Tile id="desk.scale.rate" label="Cases a minute" value={n(now.per_minute)} note={`${n(now.finished)} finished in all`} />
        <Tile id="desk.scale.time" label="Time to a proposal, median" value={n(now.p50_seconds, " s")} note={`95% within ${n(now.p95_seconds, " s")}`} />
        <Tile id="desk.scale.tokens" label="Tokens a minute" value={n(now.tokens_per_minute)} />
        <Tile id="desk.scale.resumes" label="Resumed after a failure" value={n(now.resumes)} />
        <Tile id="desk.scale.dead" label="Set aside as unreadable" value={n(now.dead)} />
        {now.load && <Tile id="desk.scale.load" label="Load sent" value={n(now.load.sent)} note={now.load.running ? `${now.load.per_minute} a minute` : "stopped"} />}
      </div>
      {marks.length > 0 && (
        <ol className="flex flex-wrap gap-x-5 gap-y-1 text-sm" data-testid="scale-marks">
          {marks.map((m, i) => <li key={`${m.t}${m.label}`}><span className="font-semibold">{i + 1}</span> {m.label} <span className="text-muted-foreground">at {Math.max(0, Math.round(m.t))} s</span></li>)}
        </ol>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <TimeChart title="Waiting in the event log" t={t} marks={marks} series={line("waiting", (s) => s.lag)} testId="chart-lag" />
        <TimeChart title="Agent workers" t={t} marks={marks} series={line("workers", (s) => s.workers)} />
        <TimeChart title="Cases a minute" t={t} marks={marks} series={line("cases", (s) => s.per_minute)} />
        <TimeChart title="Time to a proposal, 95% within" unit=" s" t={t} marks={marks}
          series={Object.entries(TENANT).map(([id, v]) => ({ ...v, values: samples.map((s) => s.tenants[id]?.p95_seconds ?? null) }))} />
      </div>
      <table className="w-full text-left text-sm" data-testid="scale-tenants">
        <thead className="text-xs text-muted-foreground"><tr><th>Customer of the platform</th><th>In work</th><th>Cases a minute</th><th>Median time</th><th>95% within</th><th>Tokens a minute</th></tr></thead>
        <tbody>
          {Object.entries(TENANT).map(([id, v]) => {
            const f = now.tenants[id];
            return <tr key={id}><td>{v.name}</td><td>{n(f?.running)}</td><td>{n(f?.per_minute)}</td><td>{n(f?.p50_seconds, " s")}</td><td>{n(f?.p95_seconds, " s")}</td><td>{n(f?.tokens_per_minute)}</td></tr>;
          })}
        </tbody>
      </table>
    </div>
  );
}

function LiveBoard({ first }: { first: Sample }) {
  const { switches } = useRun();
  const [samples, setSamples] = useState<Sample[]>([first]);
  const [problem, setProblem] = useState<string | null>(null);
  const [marks, setMarks] = useState<{ at: number; label: string }[]>([]);
  const admin = switches.deskRole === "platform_admin";
  useEffect(() => {
    const timer = window.setInterval(() => {
      getJson<Live>(`${API}/scale`).then((s) => { if (s.live) setSamples((old) => [...old, s].slice(-KEEP)); }, (e: Error) => setProblem(e.message));
    }, 2000);
    return () => window.clearInterval(timer);
  }, []);
  const act = useCallback((path: string, body: unknown, label: string) => {
    setProblem(null);
    postJson(`${API}/scale/${path}`, body, switches.deskRole).then(() => setMarks((m) => [...m, { at: Date.now() / 1000, label }]), (e: Error) => setProblem(e.message));
  }, [switches.deskRole]);
  const pods = samples[samples.length - 1]?.pods ?? [];
  const t0 = samples[0]?.at ?? 0;
  return (
    <Card title="Live, on this computer's cluster" right={<Chip tone="green">live</Chip>}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <HelpTip id="desk.scale.load"><span className="text-sm font-medium">Load for one minute</span></HelpTip>
        {([1, 10, 100] as const).map((f) => <Button key={f} variant="ghost" disabled={!admin} data-testid={`load-${f}`} onClick={() => act("load", { factor: f, seconds: 60 }, `${f}x`)}>{f}x</Button>)}
        <Button variant="ghost" disabled={!admin} onClick={() => act("stop", {}, "stop")}>Stop</Button>
        {!admin && <span className="text-sm text-muted-foreground">Choose the role "Platform admin" to use these.</span>}
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-2" data-testid="pods">
        <HelpTip id="desk.scale.kill"><span className="text-sm font-medium">Workers</span></HelpTip>
        {pods.map((p) => (
          <span key={p.name} className="inline-flex items-center gap-2 rounded-md border px-2 py-1 text-sm">
            <span className="font-mono text-xs">{p.name.split("-").pop()}</span>
            <Chip tone={p.ready ? "green" : "amber"}>{p.ready ? "ready" : p.phase.toLowerCase()}</Chip>
            <button className="text-xs font-semibold text-destructive underline disabled:text-muted-foreground disabled:no-underline" disabled={!admin || !p.ready} data-testid="kill" onClick={() => act(`workers/${p.name}/kill`, {}, "killed")}>Kill</button>
          </span>
        ))}
      </div>
      {problem && <p className="mb-3 rounded-md bg-destructive-soft px-3 py-2 text-sm text-destructive">{problem}</p>}
      <Board samples={samples} marks={marks.map((m) => ({ t: m.at - t0, label: m.label }))} />
    </Card>
  );
}

function Recorded({ runs }: { runs: Record<string, Experiment> }) {
  const names = useMemo(() => ORDER.filter((k) => runs[k]?.samples?.length), [runs]);
  const [name, setName] = useState(names[0]);
  const run = name ? runs[name] : undefined;
  const [upTo, setUpTo] = useState<number | null>(null);
  useEffect(() => {
    if (upTo === null || !run) return;
    if (upTo >= run.samples.length) { setUpTo(null); return; }
    const timer = window.setTimeout(() => setUpTo(upTo + 1), 120);
    return () => window.clearTimeout(timer);
  }, [upTo, run]);
  if (!run) return <Card title="Recorded experiments"><Empty>No experiment has been committed yet.</Empty></Card>;
  return (
    <Card title="Recorded experiments" right={<span className="flex items-center gap-2"><HelpTip id="desk.scale.replay"><Button variant="ghost" data-testid="exp-play" onClick={() => setUpTo(1)}>Play it back</Button></HelpTip><Chip>recorded {run.run_at.slice(0, 10)}</Chip></span>}>
      <div className="mb-3 flex flex-wrap gap-2">
        {names.map((k) => <Button key={k} variant={k === name ? "primary" : "ghost"} data-testid={`exp-${k}`} onClick={() => { setName(k); setUpTo(null); }}>{runs[k]!.title}</Button>)}
      </div>
      <p className="text-sm font-semibold">{run.question}</p>
      <p className="mb-1 text-sm" data-testid="exp-answer">{run.answer}</p>
      <p className="mb-3 text-xs text-muted-foreground">{run.setup}</p>
      <Board samples={upTo === null ? run.samples : run.samples.slice(0, upTo)} marks={run.marks} />
    </Card>
  );
}

export function Scale() {
  const [live, setLive] = useState<Live | null>(null);
  const [runs, setRuns] = useState<Record<string, Experiment> | null>(null);
  useEffect(() => {
    getJson<Live>(`${API}/scale`).then(setLive, () => setLive({ live: false }));
    getJson<Record<string, Experiment>>(`${API}/scale/results`).then(setRuns, () => setRuns({}));
  }, []);
  if (!live || !runs) return <div className="h-60 animate-pulse rounded-lg bg-secondary-hover/70" />;
  return (
    <Page>
      <PageHeader title="Scale">What happens when many cases arrive at once, or a worker dies. Recorded on one laptop, with recorded model answers.</PageHeader>
      {live.live && <LiveBoard first={live} />}
      <Recorded runs={runs} />
    </Page>
  );
}
