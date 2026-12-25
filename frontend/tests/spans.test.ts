import { expect, it } from "vitest";
import { spanRows, type Span } from "../src/shell/lib/spans";

const span = (name: string, span_id: string, parent_id: string | null, start: number, end: number): Span => ({ name, span_id, parent_id, start_ns: start * 1e6, end_ns: end * 1e6, attributes: {} });
const spans = [span("db.query", "d", "a", 10, 11), span("api.stream", "a", "gone", 0, 100), span("tool.check_parts", "t", "h", 20, 40), span("POST", "h", "a", 15, 45)];

it("orders spans as a tree and moves the children of a hidden span up", () => {
  const { rows, hidden, total } = spanRows(spans, false);
  expect(rows.map((r) => [r.span.name, r.depth])).toEqual([["api.stream", 0], ["tool.check_parts", 1]]);
  expect([hidden, total]).toEqual([2, 100]);
  expect(spanRows(spans, true).rows.map((r) => [r.span.name, r.depth])).toEqual([["api.stream", 0], ["db.query", 1], ["POST", 1], ["tool.check_parts", 2]]);
});
