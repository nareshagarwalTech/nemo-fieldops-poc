import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { HelpId } from "../../../help/help-content";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Card, Chip, Empty, Page, PageHeader } from "../../../shell/components/ui";
import { getJson } from "../../../shell/lib/api";
import { ACTION, API, BASE, KIND, words } from "../lib";

interface Rate { passed: number; total: number; rate: number | null }
interface Summary {
  action_correct: Rate;
  triage_correct: Rate;
  first_look_passed: Rate;
  policy_cited: Rate;
  evidence_recall: number;
  unsupported_claims: { claims: number; written_by_model: number; shown_to_a_person: number };
  wrong_action_proposed: number;
  needless_escalations: number;
  errors: number;
  seconds_to_proposal: { p50: number | null; p95: number | null };
  tokens_per_case: { p50: number | null };
}
interface Row { case_id: string; type: string; edge: string | null; action: string; wanted: string[]; action_correct: boolean; looks: number; seconds_to_proposal: number; problems: string[] }
interface Scorecard {
  generated_at: string;
  models: { small: string; large: string };
  summary: Summary & { approval_invariant: Rate; approval_violations: number };
  not_tuned_on: Summary;
  tuned_on: string[];
  edge_cases: Summary;
  by_type: Record<string, Summary>;
  cases: Row[];
}
const pct = (r: Rate) => `${r.passed} of ${r.total}`;

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <HelpTip id={"desk.eval" as HelpId} full>
      <span className="block w-full rounded-xl border bg-card p-3">
        <span className="block text-xs text-muted-foreground">{label}</span>
        <span className="block text-3xl font-semibold tabular-nums">{value}</span>
        {note && <span className="block text-xs text-muted-foreground">{note}</span>}
      </span>
    </HelpTip>
  );
}

export function Evaluation() {
  const [card, setCard] = useState<Scorecard | null | undefined>(undefined);
  useEffect(() => {
    getJson<{ scorecard?: Scorecard }>(`${API}/eval`).then((d) => setCard(d.scorecard ?? null), () => setCard(null));
  }, []);
  if (card === undefined) return <div className="h-60 animate-pulse rounded-lg bg-secondary-hover/70" />;
  if (card === null) return <Card title="Evaluation"><Empty>The full evaluation has not been committed yet.</Empty></Card>;
  const s = card.summary;
  return (
    <Page>
      <PageHeader title="Evaluation">How often the agent team proposed the right action, measured on cases with known answers.</PageHeader>
      <Card title="Results" right={<span className="text-sm text-muted-foreground">{card.generated_at.slice(0, 10)}</span>}>
        <p className="mb-3 text-sm">
          {s.action_correct.total} seeded cases, worked by the real team and compared with answers no agent can see. The prompts were written while
          looking at {card.tuned_on.length} of them; without those, {pct(card.not_tuned_on.action_correct)} were right.
        </p>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="eval-tiles">
          <Tile label="Right action and numbers" value={pct(s.action_correct)} />
          <Tile label="Wrong action put to a person" value={String(s.wrong_action_proposed)} note={`${s.needless_escalations} handed over without need`} />
          <Tile label="Approval rule broken" value={String(s.approval_violations)} note={`tested on ${s.approval_invariant.total} cases`} />
          <Tile label="Triage right" value={pct(s.triage_correct)} />
          <Tile label="Expected evidence cited" value={`${Math.round(s.evidence_recall * 100)}%`} />
          <Tile label="Claims without evidence" value={`${s.unsupported_claims.written_by_model} of ${s.unsupported_claims.claims}`} note={`${s.unsupported_claims.shown_to_a_person} reached a person`} />
          <Tile label="Time to a proposal" value={`${s.seconds_to_proposal.p50} s`} note={`95% within ${s.seconds_to_proposal.p95} s`} />
          <Tile label="Tokens per case" value={(s.tokens_per_case.p50 ?? 0).toLocaleString()} note="median" />
        </div>
      </Card>
      <Card title="By kind of case">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted-foreground"><tr><th>Kind</th><th>Right</th><th>Passed the first review</th><th>Evidence cited</th><th>Median time</th></tr></thead>
          <tbody>
            {[...Object.entries(card.by_type), ["Unusual cases, all kinds", card.edge_cases] as const].map(([k, v]) => (
              <tr key={k}><td>{KIND[k] ?? k}</td><td>{pct(v.action_correct)}</td><td>{pct(v.first_look_passed)}</td><td>{Math.round(v.evidence_recall * 100)}%</td><td>{v.seconds_to_proposal.p50} s</td></tr>
            ))}
          </tbody>
        </table>
      </Card>
      <Card title="Cases">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted-foreground"><tr><th>Case</th><th>Kind</th><th>Unusual because</th><th>Action</th><th>Result</th></tr></thead>
          <tbody className="divide-y divide-border">
            {card.cases.map((r) => (
              <tr key={r.case_id}>
                <td className="font-mono text-xs">{r.case_id}</td><td>{KIND[r.type]}</td><td>{r.edge ? words(r.edge) : ""}</td><td>{ACTION[r.action] ?? r.action}</td>
                <td><Chip tone={r.action_correct ? "green" : "red"}>{r.action_correct ? "right" : `wanted: ${r.wanted.map((w) => ACTION[w] ?? w).join(" or ")}`}</Chip></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-muted-foreground">Run with {card.models.large} and {card.models.small}. <Link className="underline" to={BASE}>Try a case yourself</Link>.</p>
      </Card>
    </Page>
  );
}
