import { ArrowRight, Play, Workflow } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import type { FieldOpsEvent } from "../../types/events";
import { ActorLegend } from "../components/TracePanel";
import { Journey } from "../components/Journey";
import { Button, Card, Chip, Page, Skeleton } from "../components/ui";
import { useDomain, type Domain } from "../domain";
import { ACTOR, actorOf } from "../lib/actors";
import { getJson } from "../lib/api";
import { traceRows } from "../lib/derive";
import { describeStep, resultSummary } from "../lib/describe";
import { useRun } from "../lib/run-context";
import { journey } from "../lib/story";
import { cn, ms } from "../lib/utils";

interface Recorded { run_id: string; question: string; events: FieldOpsEvent[] }

/** Where a newcomer starts: the problem, the flow told with a real recorded run, who may do what, and the way in. */
export function Overview() {
  const domain = useDomain();
  return domain ? <Told key={domain.id} domain={domain} /> : null;
}

function Told({ domain }: { domain: Domain }) {
  const { story, base } = domain;
  const { replay } = useRun();
  const navigate = useNavigate();
  const [run, setRun] = useState<Recorded | null | undefined>(undefined);
  const [chosen, setChosen] = useState<string>(story.steps[0]!.id);
  useEffect(() => {
    getJson<Recorded>(`${domain.api}/demo-runs/${story.example.runId}`).then(setRun, () => setRun(null));
  }, [domain, story]);
  const events = useMemo(() => run?.events ?? [], [run]);
  const steps = useMemo(() => journey(story, events, false), [story, events]);
  const rows = useMemo(() => traceRows(events), [events]);
  const at = steps.findIndex((s) => s.step.id === chosen);
  const now = steps[at] ?? steps[0]!;
  const actor = ACTOR[now.step.actor];
  const example = events.length ? now.step.example?.(events, rows) : null;
  const names = new Map(domain.arch.nodes.map((n) => [n.id, n]));
  const last = rows[rows.length - 1];

  const play = () => {
    if (!run) return;
    const to = story.playAt(run);
    if (!to.includes("replay=")) void replay(run.events, story.example.title);
    void navigate(to);
  };

  return (
    <Page data-testid="overview">
      <section className="grid gap-6 rounded-xl border bg-card p-6 shadow-xs lg:grid-cols-[1.1fr_1fr] lg:p-8">
        <div>
          <h1 className="max-w-xl text-3xl font-semibold leading-[1.15] tracking-tight lg:text-4xl" data-testid="page-title">{story.headline}</h1>
          <div className="mt-6 flex flex-wrap gap-2">
            <Button size="lg" variant="ai" onClick={play} disabled={!run} data-testid="play-example"><Play aria-hidden /> Watch it work</Button>
            <Button size="lg" variant="ghost" asChild><Link to={`${base}/architecture`}><Workflow aria-hidden /> See the architecture</Link></Button>
          </div>
          <p className="mt-3 text-sm text-muted-foreground">Plays a real run, recorded with the live models. Nothing is called and nothing is changed.</p>
        </div>
        <dl className="space-y-4 text-[15px] leading-relaxed">
          <div><dt className="font-semibold">The problem</dt><dd className="text-muted-foreground">{story.problem}</dd></div>
          <div><dt className="font-semibold">What this does</dt><dd className="text-muted-foreground">{story.answer}</dd></div>
        </dl>
      </section>

      <Card
        title="How it works, step by step"
        description={run ? <>Told with one recorded run: {story.example.title}. {rows.length} steps in {ms((last?.startMs ?? 0) + (last?.durationMs ?? 0))}.</> : "Click a step to see what happens and why."}
        right={<ActorLegend className="pt-1" />}
      >
        {run === undefined ? <Skeleton className="h-24" /> : <Journey steps={steps} selected={now.step.id} onSelect={setChosen} testId="story" />}
        <div className="mt-4 grid gap-4 lg:grid-cols-2" data-testid="story-detail">
          <div className="rounded-lg border p-5">
            <p className={cn("flex items-center gap-1.5 text-sm font-medium", actor.text)}><actor.icon className="size-4" aria-hidden />{now.step.who}</p>
            <h3 className="mt-1 text-xl font-semibold">{at + 1}. {now.step.title}</h3>
            <p className="mt-2 text-[15px] leading-relaxed">{now.step.what}</p>
            <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">{now.step.why}</p>
            {example && <p className="mt-3 rounded-md bg-muted px-3 py-2 text-sm"><span className="font-medium">In this run:</span> {example}</p>}
            <div className="mt-4 flex flex-wrap items-center gap-2">
              {steps[at + 1] && <Button size="sm" onClick={() => setChosen(steps[at + 1]!.step.id)} data-testid="story-next">Next: {steps[at + 1]!.step.title} <ArrowRight aria-hidden /></Button>}
              {now.step.link && <Button size="sm" variant="ghost" asChild><Link to={now.step.link.to}>{now.step.link.label}</Link></Button>}
            </div>
          </div>
          <div className="rounded-lg border bg-muted/50 p-5">
            <h3 className="text-sm font-semibold">Behind this step</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{now.step.tech}</p>
            <ul className="mt-3 flex flex-wrap gap-1.5">
              {now.step.nodes.map((id) => {
                const n = names.get(id);
                if (!n) return null;
                const a = ACTOR[n.actor];
                return <li key={id} className="inline-flex items-center gap-1 rounded-md border bg-card px-2 py-0.5 text-xs font-medium"><a.icon className={cn("size-3.5", a.text)} aria-hidden />{n.label}</li>;
              })}
            </ul>
            {now.rows.length > 0 && (
              <>
                <h4 className="mt-4 text-sm font-semibold">What the trace shows</h4>
                <ol className="mt-1 divide-y text-sm" data-testid="story-trace">
                  {now.rows.slice(0, 6).map((r) => {
                    const a = ACTOR[actorOf(r)];
                    return (
                      <li key={r.id}>
                        <Link to={`${base}/architecture?run=demo:${story.example.runId}&step=${encodeURIComponent(r.id)}`} className="flex items-start gap-2 rounded py-1.5 hover:bg-accent">
                          <a.icon className={cn("mt-0.5 size-4 shrink-0", a.text)} aria-hidden />
                          <span className="min-w-0 flex-1">{domain.describe?.(r) ?? describeStep(r, 1)}<span className="line-clamp-1 text-xs text-muted-foreground">{domain.summary?.(r) ?? resultSummary(r)}</span></span>
                          <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{r.status === "skipped" ? "skipped" : ms(r.durationMs)}</span>
                        </Link>
                      </li>
                    );
                  })}
                </ol>
                {now.rows.length > 6 && <p className="mt-1 text-xs text-muted-foreground">and {now.rows.length - 6} more</p>}
              </>
            )}
            <Link className="link mt-3 inline-block text-sm" to={`${base}/architecture?run=demo:${story.example.runId}${now.rows[0] ? `&step=${encodeURIComponent(now.rows[0].id)}` : ""}`}>Follow it through the architecture</Link>
          </div>
        </div>
        {run === null && <p className="mt-3 text-sm text-muted-foreground">The recorded run could not be loaded, so the steps are shown without its figures.</p>}
      </Card>

      <Card title="Who may do what" description="The line between the AI and people is enforced by the server, not by the screen.">
        <ul className="grid gap-3 md:grid-cols-3">
          {story.people.map((p) => {
            const a = ACTOR[p.actor];
            return (
              <li key={p.name} className="rounded-lg border p-4 text-sm">
                <p className="flex items-center gap-2 text-base font-semibold"><span className={cn("grid size-8 place-items-center rounded-md", a.soft, a.text)}><a.icon className="size-4" aria-hidden /></span>{p.name}</p>
                <p className="mt-2">{p.does}</p>
                <p className="mt-2 text-muted-foreground"><Chip tone="red">Cannot</Chip> {p.cannot.charAt(0).toLowerCase() + p.cannot.slice(1)}</p>
              </li>
            );
          })}
        </ul>
      </Card>
      <p className="text-center text-sm text-muted-foreground">A learning proof of concept on synthetic data. No real company, equipment or customer is shown.</p>
    </Page>
  );
}
