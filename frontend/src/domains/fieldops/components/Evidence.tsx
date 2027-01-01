import { Link } from "react-router";
import { finalOf, toolOutput } from "../../../shell/lib/derive";
import type { FieldOpsEvent } from "../../../types/events";
import { StatusChip } from "../../../shell/components/StatusChip";
import { Card, Chip } from "../../../shell/components/ui";

interface Passage {
  chunk_id: string;
  title: string;
  section: string;
  vector_rank: number | null;
  vector_score: number | null;
  keyword_score?: number | null;
  rerank_score: number | null;
}
interface History {
  failure_mode_counts: Record<string, number>;
  recent: Array<{ wo_id: string; title: string; failure_mode: string | null; opened?: string; status: string }>;
}
interface Parts {
  parts: Array<{ part_no: string; description: string; stock: number; lead_time_days: number; available: boolean }>;
}

export function PassagesCard({ events }: { events: FieldOpsEvent[] }) {
  const out = toolOutput<{ search?: "vector" | "keyword"; rerank: boolean; note?: string; passages: Passage[] }>(events, "search_manuals");
  if (!out) return null;
  return (
    <Card title={out.search === "keyword" ? "Top passages (keyword search)" : `Top 4 passages (rerank ${out.rerank ? "on" : "off"})`} className="text-sm">
      {out.note && <p className="mb-1 text-muted-foreground" data-testid="search-note">Used {out.note}.</p>}
      <ol className="space-y-1" data-testid="passages">
        {out.passages.map((p, i) => (
          <li key={p.chunk_id} className="flex justify-between gap-2">
            <span>
              {i + 1}. <span className="font-mono">{p.chunk_id}</span> {p.title}: {p.section}
            </span>
            <span className="whitespace-nowrap tabular-nums text-muted-foreground">
              {p.vector_score != null && `vec #${p.vector_rank} ${p.vector_score.toFixed(3)}`}
              {p.keyword_score != null && `match ${p.keyword_score.toFixed(2)}`}
              {p.rerank_score != null && ` · rr ${p.rerank_score.toFixed(2)}`}
            </span>
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function HistoryCard({ events }: { events: FieldOpsEvent[] }) {
  const h = toolOutput<History>(events, "get_work_history");
  if (!h) return null;
  return (
    <Card title="Similar past work orders" className="text-sm">
      <p className="mb-1 text-muted-foreground">
        {Object.entries(h.failure_mode_counts)
          .map(([k, v]) => `${k.replaceAll("_", " ")} ×${v}`)
          .join(" · ")}
      </p>
      <ul className="space-y-0.5" data-testid="history">
        {h.recent.slice(0, 5).map((w) => (
          <li key={w.wo_id}>
            <span className="font-mono">{w.wo_id}</span> {w.title}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function PartsCard({ events }: { events: FieldOpsEvent[] }) {
  const p = toolOutput<Parts>(events, "check_parts");
  if (!p) return null;
  return (
    <Card title="Parts and stock" className="text-sm">
      <ul className="space-y-0.5" data-testid="parts">
        {p.parts.slice(0, 6).map((x) => (
          <li key={x.part_no} className="flex justify-between gap-2">
            <span>
              <span className="font-mono">{x.part_no}</span> {x.description}
            </span>
            <Chip tone={x.stock > 0 ? "green" : "red"}>
              {x.stock > 0 ? `${x.stock} in stock` : `none, ${x.lead_time_days} days`}
            </Chip>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function DraftCard({ events, recorded = false }: { events: FieldOpsEvent[]; recorded?: boolean }) {
  const final = finalOf(events);
  const wo = final?.work_order as { wo_id?: string; status?: string } | null | undefined;
  if (!wo?.wo_id) return null;
  return (
    <Card title="Work order draft" className="border-warning/30" right={<StatusChip status={wo.status ?? "awaiting_approval"} />}>
      <p data-testid="draft-card">
        <span className="font-mono text-lg">{wo.wo_id}</span> {recorded ? "was saved for a planner when this was recorded." : "is saved and waits for a planner."}{" "}
        {/* A recorded draft is not in this copy's queue, so its own page would be an error. */}
        <Link className="link" to={recorded ? "/work-orders" : `/work-orders/${wo.wo_id}`}>{recorded ? "See the planner's queue" : "Open it"}</Link>
      </p>
    </Card>
  );
}

/** "Ranked causes": the numbered list under a heading that mentions causes, if the answer has one. */
export function causesOf(text: string): string[] {
  const lines = text.split("\n");
  const start = lines.findIndex((l) => /cause/i.test(l) && (/^#+/.test(l) || /\*\*/.test(l) || /:$/.test(l.trim())));
  if (start < 0) return [];
  const out: string[] = [];
  for (const l of lines.slice(start + 1)) {
    const m = /^\s*(\d+)[.)]\s+(.*)$/.exec(l);
    if (m) out.push((m[2] ?? "").replace(/\[[^\]]+#s\d+[^\]]*\]/g, "").replace(/\*\*/g, "").trim());
    else if (out.length && /^#+\s/.test(l)) break;
  }
  return out.slice(0, 5);
}

export function CausesCard({ events }: { events: FieldOpsEvent[] }) {
  const final = finalOf(events);
  const causes = final ? causesOf(final.text) : [];
  if (!causes.length) return null;
  return (
    <Card title="Ranked causes">
      <ol className="list-decimal space-y-1 pl-5" data-testid="causes">
        {causes.map((c, i) => (
          <li key={i} className={i === 0 ? "font-semibold" : ""}>
            {c}
          </li>
        ))}
      </ol>
    </Card>
  );
}
