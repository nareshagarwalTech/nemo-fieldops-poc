import { ChevronRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ACTOR, type Actor } from "../lib/actors";
import { getJson } from "../lib/api";
import { spanRows, type Span } from "../lib/spans";
import { cn, ms } from "../lib/utils";
import { ActorLegend } from "./TracePanel";
import { Empty, Skeleton, Toggle } from "./ui";
import { HelpTip } from "./HelpTip";

const actorOfSpan = (name: string): Actor =>
  /^(rail|guardrails|tool\.rails|gateway)/.test(name) ? "safety" : /^(agent\.llm|chat |model\.)/.test(name) ? "ai" : /^(agent\.tool|tool\.|retrieval|telemetry)/.test(name) ? "tool" : "system";

/** The OpenTelemetry spans the server recorded for a run: the engineer's view, down to each database query. */
export function SpanTree({ path }: { path: string | null }) {
  const [spans, setSpans] = useState<Span[] | null>(null);
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    setSpans(null);
    if (!path) return setSpans([]);
    let current = true;
    getJson<{ spans: Span[] }>(path).then((d) => current && setSpans(d.spans), () => current && setSpans([]));
    return () => { current = false; };
  }, [path]);
  const { rows, hidden, total } = useMemo(() => spanRows(spans ?? [], all), [spans, all]);
  if (!spans) return <Skeleton className="h-40" />;
  if (!spans.length) return <Empty>{path ? "The server keeps spans in memory for recent runs only, and this run's are gone. With the local stack running, Jaeger still has them." : "A recorded run keeps its steps, not its spans. Start a live run to see the spans the server records."}</Empty>;
  return (
    <div data-testid="spans">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <ActorLegend actors={["ai", "tool", "safety", "system"]} />
        <HelpTip id="trace.all-spans"><Toggle label={`Show all ${spans.length} spans`} checked={all} onChange={setAll} testId="spans-all" /></HelpTip>
      </div>
      {!all && hidden > 0 && <p className="mb-2 text-xs text-muted-foreground">{hidden} database queries, HTTP calls and inner rail spans are hidden.</p>}
      <ol className="space-y-px">
        {rows.map(({ span, depth, startMs, durationMs }) => {
          const a = ACTOR[actorOfSpan(span.name)];
          const on = open === span.span_id;
          return (
            <li key={span.span_id}>
              <button aria-expanded={on} onClick={() => setOpen(on ? null : span.span_id)} className={cn("grid w-full grid-cols-[minmax(10rem,22rem)_1fr_4.5rem] items-center gap-3 rounded-md px-2 py-1 text-left text-[13px] hover:bg-accent", on && "bg-accent")}>
                <span className="flex min-w-0 items-center gap-1.5" style={{ paddingLeft: `${Math.min(depth, 8) * 0.75}rem` }}>
                  <ChevronRight className={cn("size-3 shrink-0 text-muted-foreground transition-transform", on && "rotate-90")} aria-hidden />
                  <span className="truncate font-mono text-xs" title={span.name}>{span.name}</span>
                </span>
                <span className="relative h-2.5 rounded-sm bg-muted"><span className={cn("absolute h-2.5 rounded-sm", a.bg)} style={{ left: `${Math.min(99, (startMs / total) * 100)}%`, width: `${Math.max(0.6, (durationMs / total) * 100)}%` }} /></span>
                <span className="text-right text-xs tabular-nums text-muted-foreground">{ms(durationMs)}</span>
              </button>
              {on && (
                <dl className="my-1 ml-6 grid max-h-72 grid-cols-[minmax(8rem,14rem)_1fr] gap-x-3 gap-y-0.5 overflow-auto rounded-md border bg-muted/50 p-3 text-xs">
                  <dt className="text-muted-foreground">span ID</dt><dd className="font-mono">{span.span_id}</dd>
                  {Object.entries(span.attributes).map(([k, v]) => <div key={k} className="contents"><dt className="break-all text-muted-foreground">{k}</dt><dd className="break-all font-mono">{typeof v === "string" ? v : JSON.stringify(v)}</dd></div>)}
                </dl>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
