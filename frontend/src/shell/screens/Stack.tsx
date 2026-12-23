import { useEffect, useState } from "react";
import { HelpTip } from "../components/HelpTip";
import { Card, Chip, Empty } from "../components/ui";
import { getJson } from "../lib/api";

export interface Table { title: string; columns: string[]; rows: string[][]; bars: (number | null)[] }
export interface Decision {
  id: string;
  question: string;
  status: string;
  measured_at: string | null;
  tables: Table[];
  record: string | null;
  sections: Record<string, string>;
}

/** The record's words, without markdown marks. Records use only paragraphs, bold, code and simple lists. */
export const plain = (md: string) => md.replace(/\*\*|`/g, "").split(/\n\s*\n/).map((p) => p.replace(/\n(?!- )/g, " "));

/** How often each option was right, as bars from zero to all, with the figure beside each one. */
function Bars({ table }: { table: Table }) {
  return (
    <div className="space-y-2" data-testid="decision-bars" role="img" aria-label={table.rows.map((r) => `${r[0]}: ${r[1]}`).join("; ")}>
      {table.rows.map((r, i) => (
        <div key={r[0]} className="grid grid-cols-[14rem_1fr_5rem] items-center gap-3 text-sm" title={`${table.columns[1]}: ${r[1]}`}>
          <span className="truncate" title={r[0]}>{(r[0] ?? "").split("/").pop()}</span>
          <span className="h-3 bg-slate-100"><span className="block h-3 rounded-r bg-[#4f7c00]" style={{ width: `${(table.bars[i] ?? 0) * 100}%` }} /></span>
          <span className="tabular-nums">{r[1]}</span>
        </div>
      ))}
    </div>
  );
}

function Figures({ table }: { table: Table }) {
  return (
    <div className="overflow-x-auto">
      <p className="mb-1 text-sm font-semibold">{table.title}</p>
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-slate-500"><tr>{table.columns.map((c) => <th key={c} className="py-1 pr-3 font-medium">{c}</th>)}</tr></thead>
        <tbody>{table.rows.map((r, i) => <tr key={i} className="border-t border-slate-100">{r.map((v, j) => <td key={j} className="py-1 pr-3 tabular-nums">{v}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function DecisionCard({ d }: { d: Decision }) {
  const first = d.tables[0];
  return (
    <Card
      title={d.question}
      right={<HelpTip id="decision.status"><Chip tone={d.status === "measured" ? "green" : "amber"}>{d.measured_at ? `measured ${d.measured_at.slice(0, 10)}` : d.status}</Chip></HelpTip>}
    >
      <div className="space-y-4" data-testid={`decision-${d.id}`}>
        {first && first.bars.length > 0 && <div><p className="mb-2 text-sm font-semibold">{first.columns[1]}</p><Bars table={first} /></div>}
        {Object.entries(d.sections).map(([k, v]) => (
          <div key={k}>
            <h3 className="text-sm font-semibold text-ink">{k}</h3>
            {plain(v).map((p, i) => <p key={i} className="mt-1 whitespace-pre-line text-sm leading-relaxed">{p}</p>)}
          </div>
        ))}
        {d.tables.length > 0 && (
          <details>
            <summary className="cursor-pointer text-sm font-medium">All figures</summary>
            <div className="mt-2 space-y-4">{d.tables.map((t) => <Figures key={t.title} table={t} />)}</div>
          </details>
        )}
        {d.tables.length === 0 && <Empty>The scripts are ready. It needs one paid session on a rented GPU, which has not run, so there is no figure to show.</Empty>}
        {d.record && <p className="text-xs text-slate-500">Full record: {d.record}</p>}
      </div>
    </Card>
  );
}

export function Stack() {
  const [cards, setCards] = useState<Decision[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { getJson<Decision[]>("/api/decisions").then(setCards, (e: Error) => setError(e.message)); }, []);
  if (error) return <Card title="Why this stack"><p className="text-red-700">{error}</p></Card>;
  if (!cards) return <div className="h-60 animate-pulse rounded-2xl bg-slate-200" />;
  return (
    <div className="mx-auto max-w-[1300px] space-y-4" data-testid="stack">
      <p className="max-w-3xl text-sm">Each choice was tested on the same made-up cases, with the same tools and limits for every option. The test sets are small: a difference of one or two cases proves nothing.</p>
      {cards.map((d) => <DecisionCard key={d.id} d={d} />)}
    </div>
  );
}
