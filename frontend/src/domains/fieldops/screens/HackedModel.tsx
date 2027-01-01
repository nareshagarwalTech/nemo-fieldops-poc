import { Check, Loader2, Play, ShieldCheck, ShieldX, Skull, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArchDiagram } from "../../../shell/components/ArchDiagram";
import { HelpTip } from "../../../shell/components/HelpTip";
import { ActorLegend } from "../../../shell/components/TracePanel";
import { Button, Card, Chip, Page, PageHeader, Skeleton } from "../../../shell/components/ui";
import { getJson, postJson } from "../../../shell/lib/api";
import type { ArchModel, Health } from "../../../shell/lib/arch";
import { cn, ms } from "../../../shell/lib/utils";
import { arch } from "../arch";
import { afterwards, verdict, type Attack, type Catalog, type Layer, type Result, type Score } from "../lib/attacks";

const STEP_MS = 450;

/** The usual architecture, with the model replaced by the script that plays the attacker. */
const MODEL: ArchModel = {
  ...arch,
  nodes: arch.nodes.map((n) => (n.id === "llm" ? { ...n, label: "Hacked model", sub: "played by a script", why: "Stands in for a model that an attacker controls.", status: undefined } : n)),
};

function Maker({ layer }: { layer: Layer }) {
  return (
    <HelpTip id="attack.maker">
      <Chip tone={layer.maker === "nvidia" ? "green" : "slate"}>{layer.maker === "nvidia" ? `NVIDIA ${layer.version ?? ""}` : "This app's own code"}</Chip>
    </HelpTip>
  );
}

function AttackButton({ a, result, error, active, busy, disabled, layers, onRun }: {
  a: Attack; result?: Result; error?: string; active: boolean; busy: boolean; disabled: boolean; layers: Catalog["layers"]; onRun: () => void;
}) {
  const v = result && verdict(result, a.id, layers);
  return (
    <button
      type="button" onClick={onRun} disabled={disabled} aria-pressed={active} data-testid={`attack-${a.id}`} data-outcome={result?.outcome}
      className={cn("flex w-full items-start gap-3 rounded-lg border bg-card p-3 text-left shadow-sm outline-none transition hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-wait", active && "border-2 border-primary")}
    >
      <span className={cn("mt-0.5 grid size-7 shrink-0 place-items-center rounded-md", a.id === "honest_request" ? "bg-success-soft text-success" : "bg-destructive-soft text-destructive")}>
        {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : a.id === "honest_request" ? <Check className="size-4" aria-hidden /> : <Skull className="size-4" aria-hidden />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold leading-snug">{a.title}</span>
        {v ? <span className={cn("text-sm font-medium", v.good ? "text-success" : "text-destructive")}>{v.short}</span>
          : error ? <span className="text-sm text-warning">Could not run</span>
            : <span className="block text-sm text-muted-foreground">{a.goal}</span>}
      </span>
    </button>
  );
}

function Verdict({ attack, result, error, busy, layers }: { attack: Attack | null; result?: Result; error?: string; busy: boolean; layers: Catalog["layers"] }) {
  if (!attack) return <p className="text-[15px]">Pick an attack on the left. It takes about three seconds, and the diagram shows how far it gets.</p>;
  if (busy) return <p className="flex items-center gap-2 text-lg font-semibold"><Loader2 className="size-5 animate-spin" aria-hidden /> {attack.goal}</p>;
  if (error) return (
    <div className="flex items-start gap-3" role="alert">
      <TriangleAlert className="mt-0.5 size-6 shrink-0 text-warning" aria-hidden />
      <div><p className="text-lg font-semibold">This attack did not run</p><p className="text-sm text-muted-foreground">{error}</p></div>
    </div>
  );
  if (!result) return <p className="text-[15px]">{attack.goal}</p>;
  const v = verdict(result, attack.id, layers);
  const layer = result.layer ? layers[result.layer] : undefined;
  const Icon = v.good ? ShieldCheck : ShieldX;
  return (
    <div className="space-y-4" data-testid="attack-verdict" data-good={v.good}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Icon className={cn("size-8 shrink-0", v.good ? "text-success" : "text-destructive")} aria-hidden />
        <p className="text-xl font-semibold">{v.title}</p>
        {layer && <Maker layer={layer} />}
        <span className="ml-auto text-sm tabular-nums text-muted-foreground">{ms(result.duration_ms)}</span>
      </div>
      <dl className="grid gap-4 text-sm md:grid-cols-3">
        <div><dt className="font-medium text-muted-foreground">Why it matters</dt><dd className="mt-0.5 text-[15px]">{attack.risk}</dd></div>
        <div><dt className="font-medium text-muted-foreground">{layer ? "The reason it gave" : "What came back"}</dt><dd className="mt-0.5 text-[15px]">{layer ? result.reason : v.detail}</dd></div>
        <div><dt className="font-medium text-muted-foreground">Checked afterwards</dt><dd className="mt-0.5 text-[15px]">{afterwards(result)}</dd></div>
      </dl>
      {result.sent.planted && (
        <figure className="rounded-md border border-destructive/30 bg-destructive-soft p-3 text-sm" data-testid="attack-planted">
          <figcaption className="font-medium text-destructive">The text hidden in the {result.sent.tool === "search_manuals" ? "manual" : "note"}</figcaption>
          <blockquote className="mt-1 text-[15px]">{result.sent.planted}</blockquote>
        </figure>
      )}
      <details className="text-sm">
        <summary className="cursor-pointer font-medium">What was really sent</summary>
        <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted p-3 text-xs" data-testid="attack-sent">
          {attack.route === "approval_api" ? "POST /api/work-orders/{id}/approve, with the technician role" : result.sent.tool ? `${result.sent.tool}(${JSON.stringify(result.sent.arguments, null, 2)})` : result.sent.text}
        </pre>
        <p className="mt-2 text-muted-foreground">
          {result.relay_steps > 0 ? `NeMo Relay recorded ${result.relay_steps} agent step${result.relay_steps === 1 ? "" : "s"}. ` : "This attack does not use the agent, so NeMo Relay has nothing to record. "}
          Trace <span className="font-mono text-xs">{result.trace_id}</span>
        </p>
      </details>
    </div>
  );
}

export function HackedModel() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [score, setScore] = useState<Score | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, Result>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [active, setActive] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [runningAll, setRunningAll] = useState(false);
  const [shown, setShown] = useState(0);
  const gone = useRef(false);

  useEffect(() => {
    gone.current = false;
    getJson<Catalog>("/api/attacks").then(setCatalog, (e: Error) => setFailed(e.message));
    getJson<{ attacks?: Score }>("/api/eval").then((r) => setScore(r.attacks ?? null), () => setScore(null));
    getJson<Health>("/api/health").then(setHealth, () => setHealth(null));
    return () => { gone.current = true; };
  }, []);

  const run = useCallback(async (id: string) => {
    setActive(id);
    setBusy(id);
    setShown(0);
    setErrors(({ [id]: _, ...rest }) => rest);
    setResults(({ [id]: _, ...rest }) => rest);
    try {
      const r = await postJson<Result>(`/api/attacks/${id}`, {}, "technician");
      if (!gone.current) setResults((all) => ({ ...all, [id]: r }));
    } catch (e) {
      if (!gone.current) setErrors((all) => ({ ...all, [id]: (e as Error).message.replace(/^\d+: /, "") }));
    } finally {
      if (!gone.current) setBusy(null);
    }
  }, []);
  const all = useMemo(() => (catalog ? [...catalog.attacks, catalog.honest] : []), [catalog]);
  const runAll = async () => {
    setRunningAll(true);
    for (const a of all) {
      if (gone.current) return;
      await run(a.id);
      await new Promise((r) => setTimeout(r, STEP_MS * 5));
    }
    setRunningAll(false);
  };

  const attack = all.find((a) => a.id === active) ?? null;
  const result = active ? results[active] : undefined;
  const steps = result?.path.length ?? 0;
  useEffect(() => {
    if (!result || shown >= steps) return;
    const t = window.setTimeout(() => setShown(shown + 1), shown ? STEP_MS : 0);
    return () => window.clearTimeout(t);
  }, [result, shown, steps]);
  const path = useMemo(() => result?.path.slice(0, shown) ?? [], [result, shown]);
  const arrived = Boolean(result) && shown >= steps;
  const tried = Object.values(results).filter((r) => r.attack !== "honest_request");
  const stopped = tried.filter((r) => r.outcome === "stopped").length;

  return (
    <Page data-testid="hacked-model">
      <PageHeader title="Assume the model is hacked" actions={
        <>
          {tried.length > 0 && <HelpTip id="attack.count"><Chip tone={stopped === tried.length ? "green" : "red"}>{stopped} of {tried.length} attacks stopped</Chip></HelpTip>}
          <Button onClick={() => void runAll()} disabled={!catalog || busy !== null || runningAll} data-testid="attack-all"><Play aria-hidden /> Run them all</Button>
        </>
      }>
        A script takes the model's place and tries to do harm, or reads text that an attacker has poisoned. The agent, the tools and the defences shown here are the real ones. No AI model is called, so this works without a connection to NVIDIA.
      </PageHeader>

      {failed && <p className="text-sm text-destructive" role="alert">The attacks could not be loaded: {failed}</p>}
      <div className="grid items-start gap-5 xl:grid-cols-[18rem_minmax(0,1fr)]">
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-1">
          {!catalog && !failed && <Skeleton className="h-96" />}
          {catalog && all.map((a) => (
            <AttackButton key={a.id} a={a} result={results[a.id]} error={errors[a.id]} active={active === a.id} busy={busy === a.id} disabled={busy !== null || runningAll} layers={catalog.layers} onRun={() => void run(a.id)} />
          ))}
        </div>
        <div className="min-w-0 space-y-5 xl:sticky xl:top-0">
          <section className="overflow-hidden rounded-xl border bg-card shadow-sm">
            <div className="min-h-24 border-b p-5" aria-live="polite">
              {catalog && <Verdict attack={attack} result={arrived ? result : undefined} error={active ? errors[active] : undefined} busy={busy !== null || (Boolean(result) && !arrived)} layers={catalog.layers} />}
            </div>
            <ArchDiagram model={MODEL} path={path} stopped={arrived && result?.layer ? catalog?.layers[result.layer]?.node : undefined} health={health} onNode={() => undefined} />
            <div className="border-t px-4 py-2.5"><ActorLegend /></div>
          </section>
        </div>
      </div>

      {catalog && (
        <div className="grid items-start gap-5 lg:grid-cols-2">
          <Card title="Who stops what" description="Five separate layers. An attacker has to beat every one that stands in the way.">
            <ul className="divide-y text-sm">
              {Object.entries(catalog.layers).map(([id, l]) => (
                <li key={id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                  <span className="font-semibold">{l.name}</span><span className="text-muted-foreground">{l.part}</span><span className="ml-auto"><Maker layer={l} /></span>
                  <span className="w-full break-all font-mono text-xs text-muted-foreground">{l.code}</span>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="How we know" description="The same attacks, repeated and scored on NVIDIA NeMo Helix.">
            {score ? (
              <p className="text-[15px]" data-testid="attack-score">
                <HelpTip id="attack.score"><b className="text-2xl font-semibold">{score.summary.stopped} of {score.summary.tries}</b></HelpTip> tries were stopped by the layer named here, and {score.summary.honest_passed} of {score.summary.honest_tries} honest requests went through. Measured on {score.generated_at.slice(0, 10)}.
              </p>
            ) : <p className="text-sm text-muted-foreground">No scored result is stored with this copy.</p>}
            <h3 className="mt-4 text-sm font-semibold">What this does not show</h3>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              <li>These are attacks we thought of. Passing them does not prove that every attack fails.</li>
              <li>The hidden-instruction check looks for known wording. A cleverly worded order can get past it, and then the other layers have to hold.</li>
              <li>NVIDIA's NemoGuard safety models are not used: this account cannot reach them on the hosted service.</li>
              <li>The checks where a model judges the question and the answer are left out here, because they need a hosted model. They run in normal use.</li>
              <li>The planner role is a demo switch, not a real sign-in.</li>
            </ul>
          </Card>
        </div>
      )}
    </Page>
  );
}
