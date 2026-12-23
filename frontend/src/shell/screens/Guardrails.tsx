import { Brain, ChevronDown, Code2, Lock, ShieldCheck, Ruler, Server } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { HelpTip } from "../components/HelpTip";
import { RailEvidenceList, type RailEvidenceItem } from "../components/RailEvidence";
import { RAIL_TITLE } from "../lib/describe";
import { Toggle } from "../components/ui";
import type { HelpId } from "../../help/help-content";
import { getJson } from "../lib/api";
import { useRun } from "../lib/run-context";
import { useBase } from "../domain";
import { cn } from "../lib/utils";

interface Control {
  id: string;
  layer: "model" | "rule" | "code" | "app";
  title: string;
  checks: string;
  where: string;
  stage: string;
  switchable: boolean;
  blocks: number;
  locked_reason?: string;
  judge_model?: string;
  prompt?: string;
}

const LAYERS: Array<{ id: Control["layer"]; title: string; blurb: string; icon: ReactNode }> = [
  { id: "model", title: "Model-judged rails", blurb: "A small Nemotron model reads the text and decides.", icon: <Brain className="h-5 w-5" aria-hidden /> },
  { id: "rule", title: "Rule-based rails", blurb: "Fixed rules: the same answer every time.", icon: <Ruler className="h-5 w-5" aria-hidden /> },
  { id: "code", title: "Built into the code", blurb: "Not rails. These cannot be switched off.", icon: <Code2 className="h-5 w-5" aria-hidden /> },
  { id: "app", title: "App protections", blurb: "Protect the shared deployment. Always on.", icon: <Server className="h-5 w-5" aria-hidden /> },
];

const STAGE: Record<string, string> = {
  input: "Before the agent",
  tool_call: "Before each tool",
  tool_result: "After each tool",
  output: "After the answer",
  approval: "At approval",
  app: "Every request",
};

function PromptView({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-2">
      <button className="inline-flex items-center gap-1 text-xs font-semibold text-ai" onClick={() => setOpen(!open)} aria-expanded={open}>
        <ChevronDown className={cn("h-3.5 w-3.5 transition", open && "rotate-180")} aria-hidden /> Judge prompt
      </button>
      {open && <pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-ink p-3 text-xs text-slate-100">{text}</pre>}
    </div>
  );
}

function ControlCard({ c, on, masterOn, onToggle }: { c: Control; on: boolean; masterOn: boolean; onToggle: (v: boolean) => void }) {
  const active = c.switchable ? on && masterOn : true;
  return (
    <div
      className={cn("flex flex-col rounded-xl border p-4 transition", active ? "border-slate-200 bg-white" : "border-dashed border-slate-300 bg-slate-50")}
      data-testid={`rail-card-${c.id}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className={cn("font-display text-lg font-bold leading-tight", active ? "text-ink" : "text-slate-400")}>{c.title}</p>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{STAGE[c.stage] ?? c.stage}</p>
        </div>
        {c.switchable ? (
          <HelpTip id={`rail.${c.id}` as HelpId}>
            <Toggle label={on ? "On" : "Off"} checked={on} onChange={onToggle} testId={`rail-switch-${c.id}`} />
          </HelpTip>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">
            <Lock className="h-3.5 w-3.5" aria-hidden /> Always on
          </span>
        )}
      </div>
      <p className={cn("mt-2 text-sm", active ? "text-slate-700" : "text-slate-400")}>{c.checks}</p>
      {c.locked_reason && <p className="mt-1 text-xs text-slate-500">{c.locked_reason}</p>}
      {c.switchable && on && !masterOn && <p className="mt-1 text-xs font-semibold text-ember-dark">Off because all guardrails are off.</p>}
      {c.judge_model && <p className="mt-2 text-xs text-slate-500">Judge: <span className="font-mono">{c.judge_model}</span></p>}
      {c.prompt && <PromptView text={c.prompt} />}
      <div className="mt-auto flex items-end justify-between gap-2 pt-3 text-xs text-slate-500">
        <span className="font-mono break-all">{c.where}</span>
        {c.layer !== "app" && (
          <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 font-semibold text-slate-700" title="Blocks recorded across all stored runs">
            {c.blocks} {c.blocks === 1 ? "block" : "blocks"}
          </span>
        )}
      </div>
    </div>
  );
}

interface RecentBlock {
  run_id: string;
  kind: string;
  question: string;
  started_at: number;
  stage: string;
  rail: string;
  reason: string | null;
  evidence: RailEvidenceItem[];
}

function RecentBlocks({ blocks }: { blocks: RecentBlock[] }) {
  const base = useBase();
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm" data-testid="recent-blocks">
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <span className="rounded-lg bg-red-100 p-1.5 text-red-700"><ShieldCheck className="h-4 w-4" aria-hidden /></span>
        <h2 className="font-display text-xl font-bold uppercase tracking-wide text-ink">Recent blocks</h2>
        <span className="text-sm text-slate-500">What was asked, which rail stopped it, and why. Open one to see the judge's prompt and reply, or re-check it.</span>
      </div>
      {blocks.length === 0 ? (
        <p className="text-sm text-slate-500">No run has been blocked yet.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {blocks.map((b) => (
            <li key={b.run_id} className="py-2">
              <button className="flex w-full items-start gap-3 text-left" onClick={() => setOpen(open === b.run_id ? null : b.run_id)}>
                <ChevronDown className={cn("mt-0.5 h-4 w-4 shrink-0 text-slate-400 transition", open === b.run_id && "rotate-180")} aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{b.question}</span>
                  <span className="text-xs text-slate-500">
                    Blocked by the <b>{RAIL_TITLE[b.rail] ?? b.rail}</b> · {new Date(b.started_at * 1000).toLocaleString()} · {b.kind}
                  </span>
                </span>
                <Link className="shrink-0 text-xs text-sky-700 underline" to={`${base}/traces/${b.run_id}`} onClick={(e) => e.stopPropagation()}>
                  Trace
                </Link>
              </button>
              {open === b.run_id && (
                <div className="ml-7 mt-2">
                  {b.evidence.length ? (
                    <RailEvidenceList items={b.evidence} />
                  ) : (
                    <p className="text-xs text-slate-500">{b.reason} The judge's prompt and reply were not recorded for this run (it ran before this view existed).</p>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Guardrails({ api = "/api" }: { api?: string }) {
  const { switches, setSwitch } = useRun();
  const [controls, setControls] = useState<Control[] | null>(null);
  const [runs, setRuns] = useState(0);
  const [recent, setRecent] = useState<RecentBlock[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJson<{ controls: Control[]; runs_counted: number; recent_blocks?: RecentBlock[] }>(`${api}/guardrails`)
      .then((d) => { setControls(d.controls); setRuns(d.runs_counted); setRecent(d.recent_blocks ?? []); })
      .catch((e: unknown) => setError(String(e)));
  }, [api]);

  const off = new Set(switches.railsOff);
  const setRail = (id: string, on: boolean) => {
    const next = new Set(off);
    if (on) next.delete(id); else next.add(id);
    setSwitch("railsOff", [...next].sort());
  };
  const switchable = controls?.filter((c) => c.switchable) ?? [];
  const activeCount = switches.guardrails ? switchable.filter((c) => !off.has(c.id)).length : 0;

  return (
    <div className="mx-auto max-w-[1600px] space-y-5">
      <section className="hero-grid rounded-2xl px-6 py-5 text-white shadow-lg">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-ember">Safety controls</p>
            <h1 className="font-display text-4xl font-bold uppercase leading-none">
              Guardrails <span className="text-ember">{controls ? `${activeCount}/${switchable.length} on` : ""}</span>
            </h1>
            <p className="mt-2 max-w-2xl text-sm text-slate-300">
              Switch single rails off to see what each one catches. Your choices apply to your own runs only, from the next run you start;
              nobody else's runs change. Every skipped rail shows in the run's trace.
            </p>
          </div>
          <div className="flex flex-col items-end gap-2">
            <HelpTip id="page.guardrails-master">
              <span className="rounded-xl bg-white/10 px-3 py-2">
                <Toggle label="All guardrails" checked={switches.guardrails} onChange={(v) => setSwitch("guardrails", v)} testId="rails-master" />
              </span>
            </HelpTip>
            {switches.railsOff.length > 0 && (
              <button className="text-xs font-semibold text-ember underline" onClick={() => setSwitch("railsOff", [])} data-testid="rails-reset">
                Turn all rails back on
              </button>
            )}
          </div>
        </div>
      </section>

      {error && <p className="text-red-700">{error}</p>}
      {!controls && !error && <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />}

      {controls &&
        LAYERS.map((layer) => {
          const items = controls.filter((c) => c.layer === layer.id);
          if (!items.length) return null;
          return (
            <section key={layer.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <span className="rounded-lg bg-ai/10 p-1.5 text-ai">{layer.icon}</span>
                <h2 className="font-display text-xl font-bold uppercase tracking-wide text-ink">{layer.title}</h2>
                <span className="text-sm text-slate-500">{layer.blurb}</span>
              </div>
              <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(19rem,1fr))]">
                {items.map((c) => (
                  <ControlCard key={c.id} c={c} on={!off.has(c.id)} masterOn={switches.guardrails} onToggle={(v) => setRail(c.id, v)} />
                ))}
              </div>
            </section>
          );
        })}

      {controls && <RecentBlocks blocks={recent} />}

      {controls && (
        <p className="flex items-center justify-center gap-1 text-center text-xs text-slate-400">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden /> Block counts come from the {runs} runs stored on this server.
        </p>
      )}
    </div>
  );
}
