import { ArrowLeft, ArrowRight, ExternalLink, Radio } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { HelpTip } from "../components/HelpTip";
import { Button, Card, Chip, Empty, Page, PageHeader, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, type Tone } from "../components/ui";
import { useBase, useDomain } from "../domain";
import { GROUPS, LAYERS, layerById } from "../hood";
import { LIMITS, MEASURED, SPARE, START, size, type Load } from "../hood/sizing";
import { CONCERNS, type Concern, type Layer, type Maker } from "../hood/types";
import { ACTOR } from "../lib/actors";
import { getJson } from "../lib/api";
import type { Health } from "../lib/arch";
import { cn } from "../lib/utils";

const ROOT = "/under-the-hood";
const MAKER: Record<Maker, Tone> = { NVIDIA: "green", AWS: "amber", "Open source": "blue", Commercial: "ai", Standard: "slate" };
const number = (l: Layer) => String(LAYERS.indexOf(l) + 1).padStart(2, "0");

const Today = () => <HelpTip id="hood.today"><Chip tone="green">Runs today</Chip></HelpTip>;
const Design = () => <HelpTip id="hood.design"><Chip tone="amber">My design, not built</Chip></HelpTip>;

/** What every view of this page starts with. */
export function UnderTheHood() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const layer = layerById(id);
  if (layer) return <LayerPage key={layer.id} layer={layer} />;
  const view = params.get("view") ?? "layers";
  return (
    <Page>
      <PageHeader title="Under the hood">
        Every layer of this app: what runs today, how it works inside, and what I would put in its place in a large production system. What runs is taken from the code. The rest is a design.
      </PageHeader>
      <Tabs value={view} onValueChange={(v) => setParams(v === "layers" ? {} : { view: v })} className="space-y-5">
        <TabsList aria-label="View">
          <TabsTrigger value="layers">Layers</TabsTrigger>
          <TabsTrigger value="concerns">By concern</TabsTrigger>
          <TabsTrigger value="sizing">Sizing</TabsTrigger>
        </TabsList>
        <TabsContent value="layers"><AllLayers /></TabsContent>
        <TabsContent value="concerns"><ByConcern /></TabsContent>
        <TabsContent value="sizing"><Sizing /></TabsContent>
      </Tabs>
    </Page>
  );
}

function AllLayers() {
  const base = useBase();
  return (
    <div className="overflow-hidden rounded-xl border bg-card shadow-sm" data-testid="hood-layers">
      <div className="hidden grid-cols-[17rem_1fr_1fr] gap-6 border-b px-5 py-3 md:grid"><span className="text-sm text-muted-foreground">Layer</span><span><Today /></span><span><Design /></span></div>
      {GROUPS.map((g) => (
        <section key={g.title}>
          <h2 className="border-b bg-muted px-5 py-1.5 text-sm font-medium text-muted-foreground">{g.title}</h2>
          <ul className="divide-y border-b last:border-b-0">
            {g.ids.map((id) => {
              const l = layerById(id)!;
              const Icon = ACTOR[l.actor].icon;
              return (
                <li key={id}>
                  <Link to={`${base}${ROOT}/${id}`} data-testid={`hood-row-${id}`} className="grid gap-x-6 gap-y-1 px-5 py-3 outline-none hover:bg-accent focus-visible:bg-accent md:grid-cols-[17rem_1fr_1fr]">
                    <span className="flex items-center gap-2.5 font-semibold"><Icon className={cn("size-4 shrink-0", ACTOR[l.actor].text)} aria-hidden />{l.title}</span>
                    <span className="text-[15px]">{l.today}</span>
                    <span className="text-[15px] text-muted-foreground">{l.production}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}

function ByConcern() {
  const base = useBase();
  const [params, setParams] = useSearchParams();
  const chosen = (params.get("concern") ?? "scale") as Concern;
  const c = CONCERNS[chosen] ?? CONCERNS.scale;
  return (
    <div className="grid gap-5 lg:grid-cols-[16rem_1fr]">
      <nav aria-label="Concern" className="flex flex-wrap gap-1 lg:flex-col">
        {(Object.keys(CONCERNS) as Concern[]).map((k) => (
          <button key={k} aria-pressed={k === chosen} data-testid={`concern-${k}`} onClick={() => setParams({ view: "concerns", concern: k })} className={cn("rounded-md px-3 py-2 text-left text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring", k === chosen ? "bg-primary text-primary-foreground" : "hover:bg-accent")}>{CONCERNS[k].title}</button>
        ))}
      </nav>
      <Card title={c.ask} description={c.rule}>
        <dl className="divide-y" data-testid="concern-answers">
          {LAYERS.filter((l) => l.concerns[chosen]).map((l) => (
            <div key={l.id} className="grid gap-x-6 gap-y-1 py-3 md:grid-cols-[13rem_1fr]">
              <dt><Link className="link text-[15px]" to={`${base}${ROOT}/${l.id}?tab=scale`}>{l.title}</Link></dt>
              <dd className="max-w-[70ch] text-[15px] leading-relaxed">{l.concerns[chosen]}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

function Field({ label, value, onChange, step = 1, min = 0, max, assumed = false }: { label: string; value: number; onChange: (n: number) => void; step?: number; min?: number; max?: number; assumed?: boolean }) {
  return (
    <label className="block text-sm">
      <span className="flex items-center justify-between gap-2"><span className="font-medium">{label}</span>{assumed && <Chip tone="amber">assumed</Chip>}</span>
      <input type="number" value={value} step={step} min={min} max={max} onChange={(e) => { const n = Number(e.target.value); if (Number.isFinite(n)) onChange(Math.min(max ?? Infinity, Math.max(min, n))); }} className="mt-1 h-9 w-full rounded-md border border-input bg-card px-3 tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-ring" />
    </label>
  );
}

const n0 = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 0 });
const n1 = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 1 });

function Sizing() {
  const [load, setLoad] = useState<Load>(START);
  const set = (k: keyof Load) => (v: number) => setLoad((l) => ({ ...l, [k]: v }));
  const s = size(load);
  const results: [string, string, string][] = [
    ["Cases in work at once", n0(s.inFlight), `Arrivals a second times ${MEASURED.secondsPerCase} seconds each (Little's law)`],
    ["Workers", n0(s.workers), `${MEASURED.casesPerWorkerMinute} cases a minute each, planned at ${SPARE * 100}%`],
    ["Model requests a minute", n0(s.requests), `${MEASURED.callsPerCase} for a case`],
    ["Tokens read a minute", n0(s.input), `${n0(MEASURED.inputTokens)} for a case`],
    ["Tokens written a minute", n0(s.output), `${n0(MEASURED.outputTokens)} for a case`],
    ["Tool calls a minute", n0(s.toolCalls), `${MEASURED.toolCallsPerCase} for a case`],
  ];
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[19rem_minmax(0,1fr)]">
      <Card title="The load">
        <div className="space-y-4">
          <div className="flex gap-1.5">{[60, 600, 6000, 60000].map((n) => <Button key={n} size="sm" variant={load.casesPerHour === n ? "primary" : "ghost"} onClick={() => set("casesPerHour")(n)}>{n0(n)}</Button>)}</div>
          <Field label="Cases an hour" value={load.casesPerHour} onChange={set("casesPerHour")} step={100} />
          <Field label="Busiest hour, times the average" value={load.peak} onChange={set("peak")} step={0.5} min={1} max={50} />
          <Field label="Customers, equally busy" value={load.tenants} onChange={set("tenants")} min={1} />
          <Field label="Prompt already in cache, %" value={Math.round(load.cached * 100)} onChange={(v) => set("cached")(v / 100)} step={5} max={95} assumed />
          <Field label="One GPU reads, tokens a second" value={load.gpuInputPerSecond} onChange={set("gpuInputPerSecond")} step={1000} min={1} assumed />
          <Field label="One GPU writes, tokens a second" value={load.gpuOutputPerSecond} onChange={set("gpuOutputPerSecond")} step={100} min={1} assumed />
          <Field label="One GPU, dollars an hour" value={load.gpuDollarsPerHour} onChange={set("gpuDollarsPerHour")} step={0.1} />
        </div>
      </Card>
      <div className="space-y-5">
        <Card title="What gives first" description="The load against each limit that exists today. Above 100% it does not fit.">
          <ol className="space-y-3" data-testid="sizing-bounds">
            {s.bounds.map((b) => {
              const share = b.load / b.limit;
              return (
                <li key={b.name}>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-[15px]"><span className="font-medium">{b.name}</span><span className={cn("tabular-nums", share > 1 ? "font-semibold text-destructive" : "text-muted-foreground")}>{n0(b.load)} of {n0(b.limit)}, {n0(share * 100)}%</span></div>
                  <div className="mt-1 h-2 rounded bg-muted"><div className={cn("h-2 rounded", share > 1 ? "bg-destructive" : "bg-success")} style={{ width: `${Math.min(100, share * 100)}%` }} /></div>
                  {share > 1 && <p className="mt-1 text-sm text-muted-foreground">{b.fix}.</p>}
                </li>
              );
            })}
          </ol>
        </Card>
        <Card title="What it takes" description="From the measured cost of one case. The workers were measured with recorded model answers." right={<HelpTip id="hood.sizing"><Chip tone="green">from measurements</Chip></HelpTip>}>
          <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
            {results.map(([label, value, how]) => <div key={label}><dt className="text-sm text-muted-foreground">{label}</dt><dd className="text-2xl font-semibold tabular-nums" data-testid={`sizing-${label.split(" ")[0]!.toLowerCase()}`}>{value}</dd><p className="text-sm text-muted-foreground">{how}</p></div>)}
          </dl>
        </Card>
        <Card title="If the models ran on our own GPUs" description="Nobody has measured a GPU in this project. Change the assumed numbers and see how much depends on them." right={<Chip tone="amber">an estimate</Chip>}>
          <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-3">
            <div><dt className="text-sm text-muted-foreground">GPUs, one of them spare</dt><dd className="text-2xl font-semibold tabular-nums" data-testid="sizing-gpus">{n0(s.gpus)}</dd></div>
            <div><dt className="text-sm text-muted-foreground">Dollars a day, busy or idle</dt><dd className="text-2xl font-semibold tabular-nums">{n0(s.gpuDollarsPerDay)}</dd></div>
            <div><dt className="text-sm text-muted-foreground">Cents for a case</dt><dd className="text-2xl font-semibold tabular-nums">{n1(s.centsPerCase)}</dd></div>
          </dl>
          <p className="mt-4 max-w-[75ch] text-sm leading-relaxed text-muted-foreground">A GPU second goes to reading or to writing, so the two add up, and {SPARE * 100}% of it is planned. It treats all calls as if one model on one card served them, so a large model over several cards costs more. The price starts at one L40S on demand in Ohio, read on 2026-12-22. The free key allows about {LIMITS.hostedPerMinute} requests a minute, as its users report.</p>
        </Card>
      </div>
    </div>
  );
}

const TABS = [["inside", "How it works"], ["production", "In production"], ["scale", "At scale"], ["questions", "Questions"]] as const;

function LayerPage({ layer }: { layer: Layer }) {
  const base = useBase();
  const domain = useDomain()!;
  const [params, setParams] = useSearchParams();
  const tab = TABS.find(([k]) => k === params.get("tab"))?.[0] ?? "inside";
  const at = LAYERS.indexOf(layer);
  const near = (l: Layer | undefined, icon: ReactNode, after = false) => l && <Button asChild variant="ghost" size="sm"><Link to={`${base}${ROOT}/${l.id}?tab=${tab}`}>{!after && icon}{l.title}{after && icon}</Link></Button>;
  const paths = new Set(domain.nav.flatMap((g) => g.items.map((i) => i.to)));
  const live = [...layer.live].sort((a, b) => Number(paths.has(b.to)) - Number(paths.has(a.to)));
  return (
    <Page>
      <p className="text-sm"><Link className="link" to={`${base}${ROOT}`}>All layers</Link></p>
      <PageHeader title={<><span className="mr-3 font-normal tabular-nums text-muted-foreground">{number(layer)}</span>{layer.title}</>} actions={<>{near(LAYERS[at - 1], <ArrowLeft />)}{near(LAYERS[at + 1], <ArrowRight />, true)}</>}>{layer.question}</PageHeader>
      <Tabs value={tab} onValueChange={(v) => setParams({ tab: v }, { replace: true })} className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <TabsList aria-label="Part" className="max-w-full justify-start overflow-x-auto">{TABS.map(([k, label]) => <TabsTrigger key={k} value={k} className="whitespace-nowrap px-2 sm:px-3">{label}</TabsTrigger>)}</TabsList>
          <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm"><Radio className="size-4 text-muted-foreground" aria-hidden />{live.map((l) => <Link key={l.to + l.label} className="link" to={l.to}>{l.label}</Link>)}</p>
        </div>
        <TabsContent value="inside"><Inside layer={layer} /></TabsContent>
        <TabsContent value="production"><Production layer={layer} /></TabsContent>
        <TabsContent value="scale"><AtScale layer={layer} /></TabsContent>
        <TabsContent value="questions"><Questions layer={layer} /></TabsContent>
      </Tabs>
    </Page>
  );
}

function Inside({ layer }: { layer: Layer }) {
  return (
    <div className="grid items-start gap-5 grid-cols-[minmax(0,1fr)] xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <div className="space-y-5">
        <Card title="What is there" right={<Today />}>
          <ul className="space-y-3" data-testid="hood-facts">
            {layer.facts.map((f) => <li key={f.text} className="text-[15px] leading-relaxed">{f.text}<code className="mt-0.5 block break-all text-xs text-muted-foreground">{f.file}</code></li>)}
          </ul>
          <Boxes layer={layer} />
        </Card>
        {layer.measured && (
          <Card title="Measured" right={<HelpTip id="hood.measured"><Chip>committed results</Chip></HelpTip>}>
            <dl className="space-y-3">
              {layer.measured.map((m) => <div key={m.label} className="grid grid-cols-[8rem_1fr] items-baseline gap-4" title={m.file}><dt className="text-xl font-semibold tabular-nums">{m.value}</dt><dd className="text-[15px]">{m.label}</dd></div>)}
            </dl>
          </Card>
        )}
      </div>
      <div className="space-y-5">
        <Card title="How it works inside">
          <ol className="space-y-4">
            {layer.inside.map((s) => <li key={s.title}><h3 className="text-[15px] font-semibold">{s.title}</h3><p className="mt-0.5 max-w-[70ch] text-[15px] leading-relaxed">{s.text}</p></li>)}
          </ol>
        </Card>
        {layer.code.map((name) => <Excerpt key={name} name={name} />)}
      </div>
    </div>
  );
}

/** This layer's boxes of the architecture diagram, and whether they are in use now. */
function Boxes({ layer }: { layer: Layer }) {
  const domain = useDomain()!;
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => { getJson<Health>("/api/health").then(setHealth, () => setHealth(null)); }, []);
  const nodes = domain.arch.nodes.filter((n) => layer.nodes[domain.id]?.includes(n.id));
  if (nodes.length === 0) return null;
  return (
    <div className="mt-5 border-t pt-4">
      <h3 className="text-sm font-semibold">In the <Link className="link" to={`${domain.base}/architecture`}>diagram</Link></h3>
      <ul className="mt-2 space-y-1.5 text-sm">
        {nodes.map((n) => <li key={n.id}><span className="font-medium">{n.label}</span><span className="text-muted-foreground"> · {n.status ? n.status(health).note : n.sub}</span></li>)}
      </ul>
    </div>
  );
}

interface Source { name: string; file: string; line: number; shows: string; code: string }

function Excerpt({ name }: { name: string }) {
  const [got, setGot] = useState<Source | "none" | null>(null);
  useEffect(() => { getJson<Source>(`/api/source/${name}`).then(setGot, () => setGot("none")); }, [name]);
  if (got === null) return <Skeleton className="h-48" />;
  if (got === "none") return <Card title="The code"><Empty>This copy of the app cannot show this piece of code.</Empty></Card>;
  return (
    <Card title={got.shows} description={<code className="break-all text-xs">{got.file}:{got.line}</code>}>
      <pre data-testid={`code-${name}`} tabIndex={0} className="overflow-x-auto rounded-lg bg-primary p-4 font-mono text-xs leading-5 text-primary-foreground">{got.code}</pre>
    </Card>
  );
}

function Production({ layer }: { layer: Layer }) {
  return (
    <div className="space-y-5">
      <Card title={layer.pick.choice} right={<Design />}>
        <div className="grid gap-x-8 gap-y-3 text-[15px] leading-relaxed md:grid-cols-[1.4fr_1fr]" data-testid="hood-pick">
          <p><b className="font-semibold">Why.</b> {layer.pick.because}</p>
          <p><b className="font-semibold">Unless.</b> {layer.pick.unless}</p>
        </div>
      </Card>
      <Card title="What could take its place" description="Read in each maker's documentation on 25 December 2026. None of these was tested here unless it says so.">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[60rem] text-left text-[15px]" data-testid="hood-options">
            <thead className="text-sm text-muted-foreground"><tr>{["Option", "What it is", "Good", "Price to pay", "Choose it when"].map((h) => <th key={h} className="py-2 pr-5 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {layer.options.map((o) => (
                <tr key={o.name} className="border-t align-top">
                  <td className="w-52 py-3 pr-5"><p className="font-semibold">{o.name}</p><p className="mt-1 flex flex-wrap items-center gap-2"><Chip tone={MAKER[o.by]}>{o.by}</Chip>{o.doc && <a className="link inline-flex items-center gap-1 text-xs" href={o.doc} target="_blank" rel="noreferrer">Docs<ExternalLink className="size-3" aria-hidden /></a>}</p></td>
                  {[o.what, o.good, o.cost, o.when].map((t, i) => <td key={i} className="py-3 pr-5 leading-relaxed">{t}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="How to get there" description="In this order. Each step works alone.">
        <ol className="list-decimal space-y-2 pl-5 text-[15px] leading-relaxed marker:text-muted-foreground">{layer.steps.map((s) => <li key={s} className="max-w-[80ch] pl-1">{s}</li>)}</ol>
      </Card>
    </div>
  );
}

function AtScale({ layer }: { layer: Layer }) {
  const stages: [string, string][] = [["Today", layer.today], ["One paying customer", layer.stages.one], ["Many customers", layer.stages.many]];
  return (
    <div className="space-y-5">
      <div className="grid gap-px overflow-hidden rounded-xl border bg-border shadow-sm md:grid-cols-3">
        {stages.map(([t, text]) => <div key={t} className="bg-card p-5"><h2 className="text-sm font-medium text-muted-foreground">{t}</h2><p className="mt-1 text-[15px] leading-relaxed">{text}</p></div>)}
      </div>
      <div className="grid items-start gap-5 grid-cols-[minmax(0,1fr)] xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <Card title="What breaks first">
          <dl className="space-y-4">{layer.breaks.map((b) => <div key={b.at}><dt className="text-[15px] font-semibold">{b.at}</dt><dd className="mt-0.5 max-w-[70ch] text-[15px] leading-relaxed">{b.what}</dd></div>)}</dl>
        </Card>
        <Card title="The questions of a large system, at this layer">
          <dl className="divide-y">
            {(Object.keys(CONCERNS) as Concern[]).filter((k) => layer.concerns[k]).map((k) => (
              <div key={k} className="grid gap-x-6 gap-y-0.5 py-3 first:pt-0 md:grid-cols-[11rem_1fr]"><dt className="text-sm font-semibold leading-6">{CONCERNS[k].title}</dt><dd className="text-[15px] leading-relaxed">{layer.concerns[k]}</dd></div>
            ))}
          </dl>
        </Card>
      </div>
    </div>
  );
}

function Questions({ layer }: { layer: Layer }) {
  return (
    <Card title="What an interviewer asks next" description="Answer first, then open it.">
      <div className="divide-y" data-testid="hood-questions">
        {layer.ask.map((x) => (
          <details key={x.q} className="group py-3">
            <summary className="rounded text-[15px] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring">{x.q}</summary>
            <p className="mt-2 max-w-[75ch] pl-4 text-[15px] leading-relaxed">{x.a}</p>
          </details>
        ))}
      </div>
    </Card>
  );
}
