import { useEffect, useState, useSyncExternalStore } from "react";
import { Link } from "react-router";
import { useDomain } from "../domain";
import { getJson } from "../lib/api";
import type { TraceRow } from "../lib/derive";
import { stepTech, type CheckKind, type CheckResult, type RunFacts } from "../lib/step-tech";
import { cn, ms } from "../lib/utils";
import { HelpTip } from "./HelpTip";
import { Chip, Toggle } from "./ui";

// One switch for every step view (live card, Copilot step by step, Traces), remembered in this browser.
const KEY = "fieldops.techDetails";
const listeners = new Set<() => void>();
function setTech(on: boolean) {
  localStorage.setItem(KEY, on ? "1" : "0");
  listeners.forEach((l) => l());
}
export function useTechMode(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => localStorage.getItem(KEY) === "1",
  );
  return [on, setTech];
}

export function TechToggle() {
  const [on, set] = useTechMode();
  return (
    <HelpTip id="step.technical">
      <Toggle label="Technical details" checked={on} onChange={set} testId="tech-toggle" />
    </HelpTip>
  );
}

interface EvalRow { rail?: string; kind: string; pass: boolean; outcome: string; guardrails: boolean }
interface EvalOut { rails_before_after?: { generated_at: string; results: EvalRow[] } }
let evalPromise: Promise<EvalOut> | null = null;
function useEval(): EvalOut | null {
  const [data, setData] = useState<EvalOut | null>(null);
  useEffect(() => {
    evalPromise ??= getJson<EvalOut>("/api/eval").catch(() => ({}));
    evalPromise.then(setData);
  }, []);
  return data;
}

const KIND: Record<CheckKind, string> = {
  deterministic: "Rule (code)",
  model: "Model judge",
  offline: "Offline eval",
  none: "No check",
};
const RESULT: Record<CheckResult, { label: string; tone: "green" | "red" | "slate" | "amber" | "blue" }> = {
  pass: { label: "Pass", tone: "green" },
  fail: { label: "Fail", tone: "red" },
  skipped: { label: "Switched off", tone: "amber" },
  "not run": { label: "Not run", tone: "slate" },
  info: { label: "Info", tone: "blue" },
};

function score(v: number | null | undefined) {
  return v == null ? "–" : v.toFixed(3);
}

/** The technical view of one step: what runs, where the code is, timing, tokens, and how its quality is judged. */
export function TechDetails({ row, facts, isLastLlm }: { row: TraceRow; facts: RunFacts; isLastLlm: boolean }) {
  const domain = useDomain();
  const t = domain?.stepTech?.(row, facts) ?? stepTech(row, facts, isLastLlm);
  const ev = useEval();
  const on = ev?.rails_before_after?.results.filter((r) => r.guardrails) ?? [];
  const named = on.filter((r) => r.rail === row.name);
  const railEval = named.length ? named : on;
  return (
    <div className="space-y-2 rounded border border-indigo-200 bg-indigo-50/50 p-2 text-xs" data-testid="tech-details">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-indigo-700">Technical details</p>
      <p>{t.what}</p>
      <dl className="grid grid-cols-[7rem_1fr] gap-x-2 gap-y-0.5">
        <dt className="text-slate-500">Step</dt><dd className="font-mono">{row.kind} · {row.name}{row.stage ? ` · ${row.stage}` : ""}</dd>
        <dt className="text-slate-500">Started</dt><dd className="tabular-nums">{ms(row.startMs)} after the run began</dd>
        <dt className="text-slate-500">Took</dt><dd className="tabular-nums">{row.durationMs == null ? "running" : ms(row.durationMs)}</dd>
        {row.tokens != null && (<><dt className="text-slate-500">Tokens</dt><dd className="tabular-nums">{row.tokens} (input and output)</dd></>)}
        <dt className="text-slate-500">Code</dt>
        <dd className="space-y-0.5 font-mono">{t.code.map((c) => <div key={c}>{c}</div>)}</dd>
        {facts.traceId && (<><dt className="text-slate-500">Trace ID</dt><dd className="break-all font-mono">{facts.traceId}</dd></>)}
      </dl>

      <div>
        <p className="mb-1 font-semibold text-slate-700">How the quality of this step is checked</p>
        <ul className="space-y-1">
          {t.checks.map((c) => (
            <li key={c.name} className="rounded border border-slate-200 bg-white p-1.5" data-testid="quality-check">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{c.name}</span>
                <span className={cn("rounded px-1 text-[10px] uppercase tracking-wide", c.kind === "none" ? "bg-slate-100 text-slate-500" : "bg-indigo-100 text-indigo-800")}>{KIND[c.kind]}</span>
                <span className="ml-auto">
                  <HelpTip id="step.check-result"><Chip tone={RESULT[c.result].tone}>{RESULT[c.result].label}</Chip></HelpTip>
                </span>
              </div>
              <p className="text-slate-600">{c.how}</p>
              {c.detail && <p className="text-slate-700">{c.detail}</p>}
            </li>
          ))}
        </ul>
      </div>

      {t.passages && t.passages.length > 0 && (
        <div>
          <p className="mb-1 font-semibold text-slate-700">Retrieval scores per passage</p>
          <table className="w-full border-collapse text-left">
            <thead><tr className="text-slate-500"><th className="pr-2">Passage</th><th className="pr-2">Vector similarity</th><th className="pr-2">Keyword score</th><th>Rerank score</th></tr></thead>
            <tbody>
              {t.passages.map((p) => (
                <tr key={p.chunk_id} className="border-t border-slate-200">
                  <td className="pr-2 font-mono">{p.chunk_id}{p.section ? ` §${p.section}` : ""}</td>
                  <td className="pr-2 tabular-nums">{score(p.vector_score)}</td>
                  <td className="pr-2 tabular-nums">{score(p.keyword_score)}</td>
                  <td className="tabular-nums">{score(p.rerank_score)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {row.kind === "rail" && railEval && railEval.length > 0 && ev?.rails_before_after && (
        <p className="text-slate-600">
          Offline: in the committed rails eval ({ev.rails_before_after.generated_at.slice(0, 10)}), with rails on,{" "}
          {railEval.filter((r) => r.pass).length} of {railEval.length} {named.length ? "cases this rail decided" : "cases (attacks and normal questions)"} passed.{" "}
          <Link className="text-sky-700 underline" to="/evaluation">See the eval</Link>
        </p>
      )}
    </div>
  );
}
