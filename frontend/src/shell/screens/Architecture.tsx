import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import type { FieldOpsEvent } from "../../types/events";
import { ArchDiagram } from "../components/ArchDiagram";
import { HelpTip } from "../components/HelpTip";
import { StepDetail } from "../components/StepDetail";
import { ActorLegend, Waterfall } from "../components/TracePanel";
import { Button, Card, Chip, Empty, Page, PageHeader, Select, Sheet, Skeleton } from "../components/ui";
import { useDomain, type Domain } from "../domain";
import { layerOfNode } from "../hood";
import { ACTOR } from "../lib/actors";
import { getJson } from "../lib/api";
import { archSteps, type ArchNode, type Health, type NodeStatus } from "../lib/arch";
import { finalOf, traceRows } from "../lib/derive";
import { describeStep, resultSummary } from "../lib/describe";
import { useRun } from "../lib/run-context";
import { runFacts } from "../lib/step-tech";
import { cn, ms } from "../lib/utils";
import type { DemoRun } from "./Traces";

const STATUS: Record<NodeStatus, { label: string; tone: "green" | "amber" | "slate" }> = {
  used: { label: "In use", tone: "green" },
  optional: { label: "If started", tone: "slate" },
  standby: { label: "Not in use now", tone: "amber" },
};
const LIVE = "screen";
const NONE: FieldOpsEvent[] = [];

function StatusOf({ node, health }: { node: ArchNode; health: Health | null }) {
  const s = node.status?.(health).status ?? "used";
  return <HelpTip id="arch.status"><Chip tone={STATUS[s].tone} className="whitespace-nowrap">{STATUS[s].label}</Chip></HelpTip>;
}

export function Architecture() {
  const domain = useDomain();
  return domain ? <Explorer key={domain.id} domain={domain} /> : null;
}

function Explorer({ domain }: { domain: Domain }) {
  const { arch, story, api } = domain;
  const { run } = useRun();
  const [params, setParams] = useSearchParams();
  const [health, setHealth] = useState<Health | null>(null);
  const [demo, setDemo] = useState<DemoRun[]>([]);
  const [stored, setStored] = useState<{ run_id: string; question: string }[]>([]);
  const [loaded, setLoaded] = useState<{ id: string; events: FieldOpsEvent[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [node, setNode] = useState<string | null>(null);
  const wanted = params.get("run") ?? (run.events.length ? LIVE : `demo:${story.example.runId}`);

  useEffect(() => {
    getJson<Health>("/api/health").then(setHealth, () => setHealth(null));
    getJson<DemoRun[]>(`${api}/demo-runs`).then(setDemo, () => setDemo([]));
    getJson<{ run_id: string; question: string }[]>(`${api}/runs?limit=15`).then(setStored, () => setStored([]));
  }, [api]);
  useEffect(() => {
    if (wanted === LIVE) return;
    let current = true;
    setError(null);
    getJson<{ events: FieldOpsEvent[] }>(wanted.startsWith("demo:") ? `${api}/demo-runs/${wanted.slice(5)}` : `${api}/runs/${wanted}`).then(
      (r) => current && setLoaded({ id: wanted, events: r.events.filter((e) => e.type !== "heartbeat") }),
      (e: Error) => current && setError(e.message),
    );
    return () => { current = false; };
  }, [wanted, api]);

  const events = wanted === LIVE ? run.events : loaded?.id === wanted ? loaded.events : NONE;
  const running = wanted === LIVE && run.running;
  const steps = useMemo(() => {
    const all = archSteps(arch, events, (r, i) => domain.describe?.(r) ?? describeStep(r, i), (r) => domain.summary?.(r) ?? resultSummary(r));
    return running ? all.slice(0, -1) : all;
  }, [arch, events, domain, running]);
  const picked = params.get("step");
  const found = steps.findIndex((s) => s.id === picked);
  // While a run is on screen the newest step leads, until the viewer picks one.
  const at = found >= 0 ? found : running ? steps.length - 1 : 0;
  const step = steps[at];
  const go = (id: string) => setParams({ run: wanted, step: id }, { replace: true });
  const next = steps[at + 1]?.id;
  useEffect(() => {
    if (!playing) return;
    if (!next) return setPlaying(false);
    const t = window.setTimeout(() => setParams({ run: wanted, step: next }, { replace: true }), 2200);
    return () => window.clearTimeout(t);
  }, [playing, next, wanted, setParams]);

  const rows = useMemo(() => traceRows(events), [events]);
  const facts = useMemo(() => runFacts(events), [events]);
  const phases = useMemo(() => story.phaseOf(rows), [story, rows]);
  const phaseId = step?.row ? phases[rows.findIndex((r) => r.id === step.id)] : at === 0 ? story.steps[0]!.id : finalOf(events) ? "approve" : null;
  const phase = story.steps.find((s) => s.id === phaseId);
  const lastLlm = [...rows].reverse().find((r) => r.kind === "llm")?.id;
  const names = new Map(arch.nodes.map((n) => [n.id, n]));
  const info = node ? names.get(node) : undefined;
  const layer = node ? layerOfNode(domain.id, node) : undefined;
  const touching = node ? steps.filter((s) => s.path.includes(node)) : [];

  return (
    <Page data-testid="architecture">
      <PageHeader title="Architecture, followed step by step" actions={
        <HelpTip id="arch.run">
          <Select aria-label="Run to follow" wrapClassName="w-80 max-w-[calc(100vw-6.5rem)]" value={wanted} onChange={(e) => { setPlaying(false); setParams({ run: e.target.value }, { replace: true }); }} data-testid="arch-run">
            {(run.events.length > 0 || wanted === LIVE) && <option value={LIVE}>On screen now: {run.label ?? "no run"}</option>}
            <optgroup label="Recorded runs">{demo.map((d) => <option key={d.run_id} value={`demo:${d.run_id}`}>{d.title}</option>)}</optgroup>
            {stored.length > 0 && <optgroup label="Runs on this server">{stored.map((d) => <option key={d.run_id} value={d.run_id}>{d.question.slice(0, 70)}</option>)}</optgroup>}
          </Select>
        </HelpTip>
      }>
        This is a real run. Press Play, or click a step, and the parts that did the work light up in order. Click a part to see what it is and where its code is.
      </PageHeader>

      <section className="overflow-hidden rounded-xl border bg-card shadow-sm">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b p-4" data-testid="arch-step">
          {error ? <p className="text-sm text-destructive">This run could not be loaded: {error}</p> : !step ? (wanted === LIVE ? <Empty>No run is on screen. Pick one above.</Empty> : <Skeleton className="h-12 w-96" />) : (
            <>
              <div className="flex gap-1">
                <Button variant="ghost" size="icon" aria-label="Previous step" disabled={at === 0} onClick={() => go(steps[at - 1]!.id)}><ChevronLeft /></Button>
                <Button className="w-24" onClick={() => { if (!playing && !next) go(steps[0]!.id); setPlaying(!playing); }} data-testid="arch-play">{playing ? <><Pause aria-hidden /> Pause</> : <><Play aria-hidden /> Play</>}</Button>
                <Button variant="ghost" size="icon" aria-label="Next step" disabled={!next} onClick={() => next && go(next)} data-testid="arch-next"><ChevronRight /></Button>
              </div>
              <div className="min-h-11 min-w-0 flex-1 basis-80" aria-live="polite">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{step.title}</span>
                  {phase && <span className={cn("rounded-full px-2 py-0.5 text-xs font-medium", ACTOR[phase.actor].soft, ACTOR[phase.actor].text)}>{phase.title}</span>}
                </p>
                <p className="line-clamp-2 text-sm text-muted-foreground">{step.says || step.path.map((id) => names.get(id)?.label).join(", ")}</p>
              </div>
              <p className="text-right text-sm tabular-nums text-muted-foreground">Step {at + 1} of {steps.length}{step.row && <span className="block text-xs">at {ms(step.row.startMs)}, took {ms(step.row.durationMs)}</span>}</p>
            </>
          )}
        </div>
        <ArchDiagram model={arch} path={step?.path ?? []} health={health} onNode={setNode} />
        <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-2.5">
          <ActorLegend />
          <p className="text-xs text-muted-foreground">Dashed: started separately, or not in use now. Numbers show the order.</p>
        </div>
      </section>

      {rows.length > 0 && (
        <div className="grid items-start gap-5 xl:grid-cols-2">
          <Card title="The same run as a trace" description="Every bar is one step. Click it to light up its parts above.">
            <div className="-mr-2 max-h-[34rem] overflow-auto pr-2"><Waterfall events={events} live={running} selected={step?.id ?? null} onSelect={(id) => { setPlaying(false); go(id); }} /></div>
          </Card>
          <Card title={step?.row ? "What went in and what came out" : step?.title} description={phase && <><b className="font-medium text-foreground">{phase.title}:</b> {phase.what}</>}>
            {step?.row ? <StepDetail key={step.id} row={step.row} facts={facts} isLastLlm={step.id === lastLlm} /> : <p className="text-sm">{step?.says}</p>}
          </Card>
        </div>
      )}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Where it runs</h2>
        <div className={cn("grid gap-4", arch.places.length > 2 ? "xl:grid-cols-3" : "lg:grid-cols-2")}>
          {arch.places.map((p) => (
            <Card key={p.title} title={p.title} right={<Chip>{p.tag}</Chip>} description={p.summary}>
              <ol className="space-y-2 text-sm">
                {p.boxes.map((b) => (
                  <li key={b.title} className="rounded-lg border bg-muted/50 px-3 py-2">
                    <span className="font-semibold">{b.title}</span> <span className="text-muted-foreground">{b.items.join(", ")}</span>
                    {b.inside && <ul className="mt-2 space-y-1">{b.inside.map((x) => <li key={x.title} className="rounded-md border bg-card px-2.5 py-1.5"><span className="font-medium">{x.title}</span> <span className="text-muted-foreground">{x.note}</span></li>)}</ul>}
                  </li>
                ))}
              </ol>
              <p className="mt-3 text-sm text-muted-foreground">{p.note}</p>
            </Card>
          ))}
        </div>
      </section>
      {arch.extra}

      <Card title="Every component" description="What it is for, its version, where the code is, and if it is in use right now.">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[52rem] text-left text-sm" data-testid="arch-components">
            <thead className="border-b text-xs text-muted-foreground"><tr><th className="py-2 pr-4 font-medium">Component</th><th className="pr-4 font-medium">What it is for</th><th className="pr-4 font-medium">Version</th><th className="pr-4 font-medium">Code</th><th className="font-medium">Status</th></tr></thead>
            <tbody className="divide-y">
              {arch.nodes.filter((n) => n.actor !== "person").map((n) => {
                const a = ACTOR[n.actor];
                return (
                  <tr key={n.id} className="align-top">
                    <td className="py-2 pr-4"><button className="flex items-start gap-2 text-left font-medium hover:underline" onClick={() => setNode(n.id)}><a.icon className={cn("mt-0.5 size-4 shrink-0", a.text)} aria-hidden />{n.label}</button></td>
                    <td className="py-2 pr-4 text-muted-foreground">{n.why}</td>
                    <td className="whitespace-nowrap py-2 pr-4 text-xs">{n.version ?? ""}</td>
                    <td className="py-2 pr-4 font-mono text-xs text-muted-foreground">{n.code ?? ""}</td>
                    <td className="py-2"><StatusOf node={n} health={health} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Sheet open={Boolean(info)} onOpenChange={(o) => !o && setNode(null)} title={info?.label ?? ""} testId="arch-node-panel">
        {info && (
          <div className="space-y-5 text-[15px] leading-relaxed">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className={cn("rounded-full px-2 py-0.5 text-xs font-medium", ACTOR[info.actor].soft, ACTOR[info.actor].text)}>{ACTOR[info.actor].label}</span>
              {info.actor !== "person" && <StatusOf node={info} health={health} />}
              <span className="text-muted-foreground">{info.sub}</span>
            </div>
            {info.status && <p className="rounded-md bg-muted px-3 py-2 text-sm">{info.status(health).note}</p>}
            <div><h3 className="text-sm font-semibold">Why it is there</h3><p>{info.why}</p></div>
            <div><h3 className="text-sm font-semibold">How it works</h3><p>{info.how}</p></div>
            {(info.version || info.code) && (
              <dl className="grid grid-cols-[5rem_1fr] gap-y-1 text-sm">
                {info.version && <><dt className="text-muted-foreground">Version</dt><dd>{info.version}</dd></>}
                {info.code && <><dt className="text-muted-foreground">Code</dt><dd className="break-all font-mono text-xs leading-5">{info.code}</dd></>}
              </dl>
            )}
            {layer && <p><Link className="link" to={`${domain.base}/under-the-hood/${layer.id}`}>Under the hood: {layer.title.toLowerCase()}</Link></p>}
            {steps.length > 0 && (
              <div>
                <h3 className="text-sm font-semibold">In this run</h3>
                {touching.length === 0 ? <p className="text-sm text-muted-foreground">This run did not use it.</p> : (
                  <ol className="mt-1 divide-y text-sm">
                    {touching.map((s) => <li key={s.id}><button className="flex w-full justify-between gap-3 rounded py-1.5 text-left hover:bg-accent" onClick={() => { setPlaying(false); go(s.id); setNode(null); }}><span>{s.title}</span><span className="shrink-0 text-xs tabular-nums text-muted-foreground">{s.row ? ms(s.row.durationMs) : ""}</span></button></li>)}
                  </ol>
                )}
              </div>
            )}
          </div>
        )}
      </Sheet>
      {wanted !== LIVE && rows.length > 0 && <p className="text-center text-sm"><Link className="link" to={`${domain.base}/traces/${wanted}`}>Open this run on the Traces screen</Link></p>}
    </Page>
  );
}
