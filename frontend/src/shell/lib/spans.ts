export interface Span { name: string; span_id: string; parent_id: string | null; start_ns: number; end_ns: number; attributes: Record<string, unknown> }
export interface SpanRow { span: Span; depth: number; startMs: number; durationMs: number }

const NOISE = /^(db\.query|GET|POST|DELETE|guardrails\.(request|rail|action))$/;

/** Spans in tree order with their depth. A hidden span's children move up to its parent, so nothing is orphaned. */
export function spanRows(spans: readonly Span[], all: boolean): { rows: SpanRow[]; hidden: number; total: number } {
  const known = new Set(spans.map((s) => s.span_id));
  const children = new Map<string | null, Span[]>();
  for (const s of [...spans].sort((a, b) => a.start_ns - b.start_ns)) {
    const parent = s.parent_id && known.has(s.parent_id) ? s.parent_id : null;
    children.set(parent, [...(children.get(parent) ?? []), s]);
  }
  const t0 = Math.min(...spans.map((s) => s.start_ns));
  const total = Math.max(1, (Math.max(...spans.map((s) => s.end_ns)) - t0) / 1e6);
  const rows: SpanRow[] = [];
  let hidden = 0;
  const walk = (parent: string | null, depth: number) => {
    for (const span of children.get(parent) ?? []) {
      const show = all || !NOISE.test(span.name);
      if (show) rows.push({ span, depth, startMs: (span.start_ns - t0) / 1e6, durationMs: (span.end_ns - span.start_ns) / 1e6 });
      else hidden += 1;
      walk(span.span_id, show ? depth + 1 : depth);
    }
  };
  walk(null, 0);
  return { rows, hidden, total };
}
