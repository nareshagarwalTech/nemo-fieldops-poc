import { useEffect, useState } from "react";
import { Link } from "react-router";
import { blockOf, finalOf, streamingText, traceRows } from "../lib/derive";
import { ACTOR, actorOf } from "../lib/actors";
import { describeStep, resultSummary } from "../lib/describe";
import { useDomain } from "../domain";
import { useRun } from "../lib/run-context";
import { cn, ms } from "../lib/utils";
import { StepDetail } from "./StepDetail";
import { runFacts } from "../lib/step-tech";
import { Button, Card } from "./ui";

/** Live seconds while running. For a recording, and once finished, the run's own length (first to last event), not time since it began. */
function Elapsed({ since, until, running }: { since: number; until: number; running: boolean }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, [running]);
  const end = running ? now / 1000 : until;
  return <span className="tabular-nums" title={running ? "Running for" : "Run took"}>{Math.max(0, Math.round(end - since))} s</span>;
}

/** The current run as a step-by-step activity feed: what the agent is doing now, each tool's input and result. */
export function LiveRun({ className, showAnswer = true }: { className?: string; showAnswer?: boolean }) {
  const { run, stop } = useRun();
  const domain = useDomain();
  const base = domain?.base ?? "";
  const [open, setOpen] = useState<string | null>(null);
  if (!run.events.length && !run.running) return null;
  const rows = traceRows(run.events);
  const facts = runFacts(run.events);
  const lastLlm = [...rows].reverse().find((r) => r.kind === "llm")?.id;
  const final = finalOf(run.events);
  const block = blockOf(run.events);
  const started = run.events.find((e) => e.type === "run_started");
  const runId = started?.run_id;
  const text = final?.text ?? streamingText(run.events);
  let llm = 0;
  const error = run.error ?? (run.events.find((e) => e.type === "error") as { message?: string } | undefined)?.message;

  return (
    <Card
      className={className}
      title={
        <span className="flex items-center gap-2">
          {run.running && <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-lime" aria-hidden />}
          {showAnswer ? <>{run.running ? "Live: " : "Last run: "}{run.label}</> : "What the agent did"}
        </span>
      }
      right={
        <span className="flex items-center gap-2 text-sm text-muted-foreground">
          {started && <Elapsed since={started.ts} until={run.events[run.events.length - 1]?.ts ?? started.ts} running={run.running && !run.replaying} />}
          {run.running && showAnswer && <Button variant="ghost" onClick={stop}>Stop</Button>}
          {!run.running && runId && <Link className="link" to={`${base}/traces/${runId}`}>Full trace</Link>}
        </span>
      }
    >
      {run.running && (
        <div className="-mt-1 mb-2 h-1 overflow-hidden rounded-full bg-violet/15" role="progressbar" aria-label="The agent is working">
          <div className="h-1 w-1/3 animate-[slide_1.4s_ease-in-out_infinite] rounded-full bg-violet" />
        </div>
      )}
      <ol className="space-y-1" data-testid="live-run">
        {rows.map((r) => {
          if (r.kind === "llm") llm += 1;
          const actor = ACTOR[actorOf(r)];
          const summary = domain?.summary?.(r) ?? resultSummary(r);
          return (
            <li key={r.id} data-testid={`live-step-${r.kind}`}>
              <button
                className={cn(
                  "grid w-full grid-cols-[1.5rem_1fr_4.5rem] items-start gap-3 rounded-md px-1.5 py-1.5 text-left text-sm outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring",
                  r.status === "running" && "bg-violet/8",
                  r.status === "blocked" && "bg-destructive-soft text-destructive",
                  r.status === "skipped" && "text-muted-foreground line-through decoration-muted-foreground",
                  r.status === "error" && "text-warning",
                )}
                onClick={() => setOpen(open === r.id ? null : r.id)}
                aria-expanded={open === r.id}
              >
                <span className={cn("mt-px grid size-6 place-items-center rounded-md", r.status === "blocked" ? "bg-destructive-soft text-destructive" : cn(actor.soft, actor.text))}><actor.icon className="size-3.5" aria-label={actor.label} /></span>
                <span>
                  <span className={cn(r.status === "running" && "font-medium")}>{domain?.describe?.(r) ?? describeStep(r, llm)}</span>
                  {summary && <span className="block text-xs text-muted-foreground">{summary}</span>}
                  {r.status === "blocked" && r.detail && <span className="block text-xs">{r.detail}</span>}
                </span>
                <span className="text-right tabular-nums text-xs text-muted-foreground">
                  {r.status === "running" ? <span className="animate-pulse">running</span> : ms(r.durationMs)}
                  {r.tokens != null && <span className="block">{r.tokens} tok</span>}
                </span>
              </button>
              {open === r.id && <div className="ml-8 mt-1"><StepDetail row={r} facts={facts} isLastLlm={r.id === lastLlm} /></div>}
            </li>
          );
        })}
        {run.running && !rows.some((r) => r.status === "running") && (
          <li className="px-1 py-1 text-sm text-muted-foreground">
            {rows.length === 0 ? "Starting the agent and connecting to the model (about 10 seconds)…" : "Waiting for the next step…"}
          </li>
        )}
      </ol>
      {showAnswer && (text || block || error) && (
        <div className="mt-3 border-t pt-2">
          <p className="mb-1 text-xs font-semibold text-muted-foreground">{final ? "Answer" : block ? "Blocked" : error ? "Error" : "Latest model text"}</p>
          {block ? <p className="text-sm text-destructive">{block.reason}</p> : error && !text ? <p className="text-sm text-destructive">{error}</p> : (
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words text-sm">{text}</pre>
          )}
          {final?.work_order_ids?.length ? (
            <p className="mt-1 text-sm">
              Work order:{" "}
              {final.work_order_ids.map((id) => <Link key={id} className="mr-2 font-mono link" to={`/work-orders/${id}`}>{id}</Link>)}
            </p>
          ) : null}
        </div>
      )}
      <p className="mt-2 text-xs text-muted-foreground">Click any step to see exactly what went in and what came out.</p>
    </Card>
  );
}
