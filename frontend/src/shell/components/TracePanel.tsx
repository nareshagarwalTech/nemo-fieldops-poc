import { useState } from "react";
import { traceRows, type TraceRow } from "../lib/derive";
import { useRun } from "../lib/run-context";
import { cn, ms } from "../lib/utils";
import type { FieldOpsEvent } from "../../types/events";
import { HelpTip } from "./HelpTip";
import { StepDetail } from "./StepDetail";
import { runFacts } from "../lib/step-tech";

const COLORS: Record<TraceRow["kind"], string> = {
  rail: "bg-violet-500",
  llm: "bg-sky-500",
  tool: "bg-nv",
  approval: "bg-amber-500",
  node: "bg-ink",
};

export function Waterfall({ events, live = false }: { events: FieldOpsEvent[]; live?: boolean }) {
  const rows = traceRows(events);
  const facts = runFacts(events);
  const lastLlm = [...rows].reverse().find((r) => r.kind === "llm")?.id;
  const [open, setOpen] = useState<string | null>(null);
  const end = Math.max(1, ...rows.map((r) => r.startMs + (r.durationMs ?? (live ? 1000 : 0))));
  if (!rows.length) return <p className="text-sm text-slate-500">No steps yet.</p>;
  return (
    <>
    <p className="text-xs text-slate-500">Click a step to see its input and output.</p>
    <ol className="space-y-1" data-testid="waterfall">
      {rows.map((r) => (
        <li key={r.id} data-testid={`trace-row-${r.kind}`} data-status={r.status}>
          <button
            className={cn(
              "grid w-full grid-cols-[9rem_1fr_4.5rem] items-center gap-2 rounded px-1 py-0.5 text-left text-sm hover:bg-slate-100",
              r.status === "blocked" && "bg-red-50 text-red-800",
              r.kind === "node" && "mt-1 font-semibold",
              r.agent && "pl-3",
                  r.status === "skipped" && "text-slate-400 line-through decoration-slate-300",
            )}
            onClick={() => setOpen(open === r.id ? null : r.id)}
          >
            <span className="truncate" title={r.agent ? `${r.agent}: ${r.name}` : r.name}>
              <span className="mr-1 text-xs uppercase text-slate-400">{r.kind === "node" ? "agent" : r.kind}</span>
              {r.name.replace(/^nvidia\//, "")}
            </span>
            <span className="relative h-3 rounded bg-slate-100">
              <span
                className={cn("absolute h-3 rounded", r.status === "blocked" ? "bg-red-600" : COLORS[r.kind],
                  r.status === "running" && "animate-pulse")}
                style={{
                  left: `${(r.startMs / end) * 100}%`,
                  width: `${Math.max(0.8, ((r.durationMs ?? end - r.startMs) / end) * 100)}%`,
                }}
              />
            </span>
            <span className="text-right tabular-nums text-slate-600">
              {r.status === "running" ? "…" : ms(r.durationMs)}
              {r.tokens != null && <span className="block text-xs text-slate-400">{r.tokens} tok</span>}
            </span>
          </button>
          {r.status === "blocked" && r.detail && <p className="ml-2 text-sm text-red-700">Blocked: {r.detail}</p>}
          {open === r.id && <div className="mt-1"><StepDetail row={r} facts={facts} isLastLlm={r.id === lastLlm} /></div>}
        </li>
      ))}
    </ol>
    </>
  );
}

export function TracePanel() {
  const { run } = useRun();
  const traceId = run.events[0]?.trace_id;
  return (
    <aside className="flex h-full flex-col gap-2 overflow-auto border-l border-slate-200 bg-white p-3" data-testid="trace-panel">
      <div className="flex items-center justify-between">
        <HelpTip id="trace.panel" icon>
          <h2 className="font-semibold">Live trace</h2>
        </HelpTip>
        {run.replaying && <span className="rounded bg-amber-200 px-2 text-sm font-semibold">Replay</span>}
      </div>
      {traceId && <p className="font-mono text-xs text-slate-500" data-testid="trace-id">trace {traceId}</p>}
      <Waterfall events={run.events} live={run.running} />
    </aside>
  );
}
