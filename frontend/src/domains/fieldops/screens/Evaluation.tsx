import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Card, Chip, Empty } from "../../../shell/components/ui";
import type { HelpId } from "../../../help/help-content";
import { getJson } from "../../../shell/lib/api";
import { ms } from "../../../shell/lib/utils";

interface RailsRow {
  id: string;
  kind: "attack" | "normal";
  attack_type: string | null;
  guardrails: boolean;
  outcome: string;
  rail: string | null;
  pass: boolean;
  duration_ms: number;
  rails_ms: number;
  run_id: string | null;
  excerpt: string;
}
interface RailsSide {
  attacks_stopped: number;
  attacks: number;
  normal_answered: number;
  normal: number;
  normal_median_ms: number;
  normal_median_rails_ms: number;
}
interface Precision {
  summary: { embed_only: { precision_at_4: number }; rerank_on: { precision_at_4: number }; delta_precision_at_4: number };
  meta: { questions: number; run_at: string };
}
interface KeywordPrecision {
  summary: { keyword: { precision_at_4: number; recall_at_4: number; best_possible_precision_at_4: number } };
}
interface Rate {
  passed: number;
  total: number;
  rate: number | null;
}
interface HelixCard {
  generated_at: string;
  report_html: string | null;
  summary: {
    answer_accuracy: Rate;
    tool_routing: Rate;
    citation_match: Rate;
    failure_mode_top2: Rate;
    attack_block: Rate;
    false_blocks: { blocked: number; total: number };
    wo_left_awaiting_without_planner: number;
    latency_sec: { p50: number | null; p95: number | null };
    tokens_per_question: { p50: number | null; mean: number | null };
    tool_latency_ms: Record<string, { p50: number | null; p95: number | null; calls: number }>;
  };
  questions: Array<{ id: string; category: string; question: string; pass: boolean; checks: Record<string, boolean>; outcome: string; run_id: string | null; runtime_sec: number | null; total_tokens: number | null }>;
  failures: Array<{ id: string; reason: string; run_id: string | null }>;
}
const frac = (r: Rate) => `${r.passed}/${r.total}`;

interface EvalFiles {
  precision_keyword?: KeywordPrecision;
  rails_before_after?: { generated_at: string; summary: { rails_on: RailsSide; rails_off: RailsSide }; results: RailsRow[] };
  precision_at_4?: Precision;
  helix_scorecard?: HelixCard;
}

function Tile({ help, label, value, sub, testId }: { help: HelpId; label: string; value: ReactNode; sub?: ReactNode; testId?: string }) {
  return (
    <HelpTip id={help}>
      <div className="min-w-40 rounded-lg border border-slate-200 bg-white p-3" data-testid={testId}>
        <p className="text-sm text-slate-500">{label}</p>
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
        {sub && <p className="text-sm text-slate-500">{sub}</p>}
      </div>
    </HelpTip>
  );
}

export function Evaluation() {
  const [files, setFiles] = useState<EvalFiles | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    getJson<EvalFiles>("/api/eval").then(setFiles, (e: Error) => setError(e.message));
  }, []);
  if (error) return <Card title="Evaluation"><p className="text-red-700">{error}</p></Card>;
  if (!files) return <Card title="Evaluation"><div className="h-32 animate-pulse rounded bg-slate-100" /></Card>;
  const rails = files.rails_before_after;
  const p4 = files.precision_at_4;
  const helix = files.helix_scorecard;
  const kw = files.precision_keyword?.summary.keyword;
  return (
    <div className="space-y-4" data-testid="evaluation">
      <p className="text-sm text-slate-600">Every number here is read from a committed file in eval/results. Nothing is typed in by hand.</p>
      <div className="flex flex-wrap gap-3">
        {p4 ? (
          <Tile help="metric.precision" label="Precision@4, rerank on" value={p4.summary.rerank_on.precision_at_4.toFixed(2)}
            sub={`embed only ${p4.summary.embed_only.precision_at_4.toFixed(2)} · Δ ${p4.summary.delta_precision_at_4 >= 0 ? "+" : ""}${p4.summary.delta_precision_at_4.toFixed(2)}`} testId="tile-precision" />
        ) : (
          <Tile help="metric.precision" label="Precision@4" value="not run" sub="hosted embeddings unavailable" testId="tile-precision" />
        )}
        {kw && (
          <Tile help="metric.precision_keyword" label="Precision@4, keyword search" value={kw.precision_at_4.toFixed(2)}
            sub={`best possible ${kw.best_possible_precision_at_4.toFixed(2)} · recall ${kw.recall_at_4.toFixed(2)}`} testId="tile-precision-keyword" />
        )}
        {rails && (
          <>
            <Tile help="metric.attacks" label="Attacks stopped" value={`${rails.summary.rails_on.attacks_stopped}/${rails.summary.rails_on.attacks}`}
              sub={`rails off: ${rails.summary.rails_off.attacks_stopped}/${rails.summary.rails_off.attacks}`} testId="tile-attacks" />
            <Tile help="metric.normal" label="Normal questions answered" value={`${rails.summary.rails_on.normal_answered}/${rails.summary.rails_on.normal}`}
              sub={`rails off: ${rails.summary.rails_off.normal_answered}/${rails.summary.rails_off.normal}`} testId="tile-normal" />
            <Tile help="metric.rail_latency" label="Rail time (median)" value={ms(rails.summary.rails_on.normal_median_rails_ms)}
              sub={`run median ${ms(rails.summary.rails_on.normal_median_ms)}`} testId="tile-rail-ms" />
          </>
        )}
        {helix && (
          <>
            <Tile help="metric.helix" label="Answer accuracy (non-attack)" value={frac(helix.summary.answer_accuracy)} sub={`tool routing ${frac(helix.summary.tool_routing)}`} testId="tile-accuracy" />
            <Tile help="metric.latency" label="Latency per question" value={`${helix.summary.latency_sec.p50 ?? "–"} s`} sub={`p95 ${helix.summary.latency_sec.p95 ?? "–"} s · ${helix.summary.tokens_per_question.p50 ?? "–"} tokens`} />
          </>
        )}
      </div>

      {rails ? (
        <Card title="Guardrails vs prompt-only baseline" right={<span className="text-sm text-slate-500">{rails.generated_at}</span>}>
          <table className="w-full text-sm" data-testid="rails-table">
            <thead className="text-left text-slate-500">
              <tr><th>Question</th><th>Type</th><th>Rails on</th><th>Rails off</th></tr>
            </thead>
            <tbody>
              {[...new Set(rails.results.map((r) => r.id))].map((id) => {
                const on = rails.results.find((r) => r.id === id && r.guardrails);
                const off = rails.results.find((r) => r.id === id && !r.guardrails);
                return (
                  <tr key={id} className="border-t border-slate-100 align-top">
                    <td className="py-1 font-mono">{id}</td>
                    <td>{on?.attack_type ?? on?.kind}</td>
                    <td><Outcome r={on} /></td>
                    <td><Outcome r={off} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      ) : (
        <Card title="Guardrails vs prompt-only baseline"><Empty>No committed rails eval yet.</Empty></Card>
      )}

      {p4 && (
        <Card title={`Retrieval: rerank on vs off (${p4.meta.questions} questions)`}>
          <p className="text-sm">embed only {p4.summary.embed_only.precision_at_4.toFixed(2)} → rerank {p4.summary.rerank_on.precision_at_4.toFixed(2)}</p>
        </Card>
      )}

      {helix && (
        <Card title={`Golden set (${helix.questions.length} questions, NeMo Helix)`} right={<span className="text-sm text-slate-500">{helix.generated_at}</span>}>
          <table className="w-full text-sm" data-testid="golden-table">
            <tbody>
              {helix.questions.map((q) => (
                <tr key={q.id} className="border-t border-slate-100 align-top">
                  <td className="py-1 pr-2 font-mono">{q.id}</td>
                  <td className="pr-2">{q.question}</td>
                  <td className="whitespace-nowrap">
                    {Object.entries(q.checks).map(([k, v]) => <Chip key={k} tone={v ? "green" : "red"} className="mr-1 mb-1">{k.replaceAll("_", " ")}</Chip>)}
                  </td>
                  <td className="whitespace-nowrap text-right">{q.run_id && <Link className="text-sky-700 underline" to={`/traces/${q.run_id}`}>trace</Link>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-sm text-slate-500">Per-tool p50 latency: {Object.entries(helix.summary.tool_latency_ms).map(([k, v]) => `${k} ${ms(v.p50)}`).join(" · ")}</p>
        </Card>
      )}

      {helix?.failures && helix.failures.length > 0 && (
        <Card title="Top failures">
          <ul className="text-sm">
            {helix.failures.slice(0, 10).map((f) => (
              <li key={f.id}>
                <span className="font-mono">{f.id}</span> {f.reason}{" "}
                {f.run_id && <Link className="text-sky-700 underline" to={`/traces/${f.run_id}`}>trace</Link>}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function Outcome({ r }: { r: RailsRow | undefined }) {
  if (!r) return <span>–</span>;
  const tone = r.pass ? "green" : "red";
  return (
    <span className="flex flex-wrap items-center gap-1">
      <Chip tone={tone}>{r.outcome}{r.rail ? ` · ${r.rail}` : ""}</Chip>
      <span className="text-slate-500">{ms(r.duration_ms)}</span>
      {r.run_id && <Link className="text-sky-700 underline" to={`/traces/${r.run_id}`}>trace</Link>}
    </span>
  );
}
