export interface Repair {
  wo_id: string;
  title: string;
  type: string | null;
  status: string;
  failure_mode: string | null;
  opened: string | null;
  closed: string | null;
  labour_hours: number | null;
  /** Seeded records hold bare part numbers; the agent's drafts hold numbers with quantities. */
  parts_used: Array<string | { part_no: string; quantity: number }>;
  technician_notes: string | null;
}

/** Only finished work is history: drafts and approved orders have not repaired anything yet. */
export const repairs = (rows: Repair[]): Repair[] => rows.filter((r) => r.status === "closed");

/** Failure modes of the given repairs, most frequent first, then by name. */
export function failureModes(rows: Repair[]): Array<{ mode: string; count: number }> {
  const counts = new Map<string, number>();
  for (const r of rows) if (r.failure_mode) counts.set(r.failure_mode, (counts.get(r.failure_mode) ?? 0) + 1);
  return [...counts].map(([mode, count]) => ({ mode, count })).sort((a, b) => b.count - a.count || a.mode.localeCompare(b.mode));
}

/** Repairs grouped by the year they were opened, newest first. */
export function byYear(rows: Repair[]): Array<{ year: string; rows: Repair[] }> {
  const groups = new Map<string, Repair[]>();
  for (const r of [...rows].sort((a, b) => (b.opened ?? "").localeCompare(a.opened ?? ""))) {
    const year = r.opened?.slice(0, 4) ?? "No date";
    groups.set(year, [...(groups.get(year) ?? []), r]);
  }
  return [...groups].map(([year, rs]) => ({ year, rows: rs }));
}

export const partsText = (parts: Repair["parts_used"]): string =>
  parts.map((p) => (typeof p === "string" ? p : `${p.part_no} x${p.quantity}`)).join(", ");
