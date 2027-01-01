import { Activity } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import type { FieldOpsEvent } from "../../types/events";
import { useDomain } from "../domain";
import { ACTOR, actorOf, type Actor } from "../lib/actors";
import { traceRows } from "../lib/derive";
import { useRun } from "../lib/run-context";
import { runFacts } from "../lib/step-tech";
import { cn, ms } from "../lib/utils";
import { HelpTip } from "./HelpTip";
import { StepDetail } from "./StepDetail";
import { Button, Chip, Empty, Sheet } from "./ui";

export function ActorLegend({ actors = ["ai", "tool", "safety", "person", "system"], className }: { actors?: Actor[]; className?: string }) {
  return (
    <ul className={cn("flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground", className)}>
      {actors.map((a) => <li key={a} className="inline-flex items-center gap-1.5"><span className={cn("size-2.5 rounded-sm", ACTOR[a].bg)} aria-hidden />{ACTOR[a].label}</li>)}
    </ul>
  );
}

/** Every step of a run on one time axis. `selected` and `onSelect` hand the choice to the page; without them a step opens in place. */
export function Waterfall({ events, live = false, selected, onSelect }: { events: FieldOpsEvent[]; live?: boolean; selected?: string | null; onSelect?: (id: string) => void }) {
  const rows = traceRows(events);
  const facts = runFacts(events);
  const lastLlm = [...rows].reverse().find((r) => r.kind === "llm")?.id;
  const [open, setOpen] = useState<string | null>(null);
  const end = Math.max(1, ...rows.map((r) => r.startMs + (r.durationMs ?? (live ? 1000 : 0))));
  if (!rows.length) return <Empty>No steps yet.</Empty>;
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <ActorLegend />
        <p className="text-xs text-muted-foreground">Click a step to see its input and output.</p>
      </div>
      <div className="mb-1 grid grid-cols-[minmax(9rem,14rem)_1fr_4.5rem] gap-3 px-2 text-xs tabular-nums text-muted-foreground" aria-hidden>
        <span>Step</span>
        <span className="flex justify-between border-b"><span>0 s</span><span>{ms(end / 2)}</span><span>{ms(end)}</span></span>
        <span className="text-right">Took</span>
      </div>
      <ol className="space-y-px" data-testid="waterfall">
        {rows.map((r) => {
          const actor = ACTOR[actorOf(r)];
          const on = onSelect ? selected === r.id : open === r.id;
          return (
            <li key={r.id} data-testid={`trace-row-${r.kind}`} data-status={r.status}>
              <button
                className={cn(
                  "grid w-full grid-cols-[minmax(9rem,14rem)_1fr_4.5rem] items-center gap-3 rounded-md px-2 py-1 text-left text-[13px] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring",
                  on && "bg-accent",
                  r.status === "blocked" && "bg-destructive-soft text-destructive",
                  r.kind === "node" && "mt-1 font-semibold",
                  r.status === "skipped" && "text-muted-foreground",
                )}
                aria-expanded={onSelect ? undefined : on}
                aria-pressed={onSelect ? on : undefined}
                onClick={() => (onSelect ? onSelect(r.id) : setOpen(open === r.id ? null : r.id))}
              >
                <span className={cn("flex min-w-0 items-center gap-1.5", r.agent && "pl-3")} title={r.agent ? `${r.agent}: ${r.name}` : r.name}>
                  <actor.icon className={cn("size-3.5 shrink-0", r.status === "blocked" ? "text-destructive" : actor.text)} aria-label={actor.label} />
                  <span className={cn("truncate", r.status === "skipped" && "line-through")}>{r.name.replace(/^nvidia\//, "").replaceAll("_", " ")}</span>
                </span>
                <span className="relative h-3 rounded-sm bg-muted">
                  <span
                    className={cn("absolute h-3 rounded-sm", r.status === "blocked" ? "bg-destructive" : actor.bg, r.kind === "node" && "opacity-40", r.status === "running" && "animate-pulse", r.status === "skipped" && "opacity-30")}
                    style={{ left: `${Math.min(99, (r.startMs / end) * 100)}%`, width: `${Math.max(0.8, ((r.durationMs ?? end - r.startMs) / end) * 100)}%` }}
                  />
                </span>
                <span className="text-right text-xs tabular-nums text-muted-foreground">
                  {r.status === "running" ? "…" : r.status === "skipped" ? "skipped" : ms(r.durationMs)}
                  {r.tokens != null && <span className="block text-xs">{r.tokens.toLocaleString()} tok</span>}
                </span>
              </button>
              {r.status === "blocked" && r.detail && <p className="ml-7 text-sm text-destructive">Blocked: {r.detail}</p>}
              {!onSelect && open === r.id && <div className="my-1 ml-2"><StepDetail row={r} facts={facts} isLastLlm={r.id === lastLlm} /></div>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** The run on screen, reachable from every page: a button in the top bar that opens its trace. */
export function TracePanel() {
  const { run } = useRun();
  const domain = useDomain();
  const [open, setOpen] = useState(false);
  const first = run.events[0];
  const steps = traceRows(run.events).length;
  const runId = first?.run_id;
  return (
    <>
      <Button variant="ghost" onClick={() => setOpen(true)} data-testid="trace-button">
        {run.running ? <span className="size-2 animate-pulse rounded-full bg-lime" aria-hidden /> : <Activity aria-hidden />}
        <span className="hidden sm:inline">{run.running ? (run.replaying ? "Replaying" : "Running") : "Trace"}</span>
        {steps > 0 && <span className="rounded-full bg-accent px-1.5 text-xs tabular-nums">{steps}</span>}
      </Button>
      <Sheet open={open} onOpenChange={setOpen} wide testId="trace-panel" title={<span className="flex items-center gap-2"><HelpTip id="trace.panel" icon>Trace of the run on screen</HelpTip>{run.replaying && <Chip tone="amber">Replay</Chip>}</span>}>
        {steps === 0 ? (
          <Empty>No run is on screen. Start an investigation or play a recorded one, and every step appears here as it happens.</Empty>
        ) : (
          <div className="space-y-3">
            <p className="text-sm font-medium">{run.label}</p>
            {first?.trace_id && <p className="font-mono text-xs text-muted-foreground" data-testid="trace-id">trace {first.trace_id}</p>}
            {!run.running && !run.replaying && runId && domain && (
              <Button asChild variant="ghost" size="sm"><Link to={`${domain.base}/architecture?run=${runId}`} onClick={() => setOpen(false)}>Follow it through the architecture</Link></Button>
            )}
            <Waterfall events={run.events} live={run.running} />
          </div>
        )}
      </Sheet>
    </>
  );
}
