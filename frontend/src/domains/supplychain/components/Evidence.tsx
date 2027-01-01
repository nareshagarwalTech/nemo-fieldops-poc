import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { HelpTip } from "../../../shell/components/HelpTip";
import { getJson } from "../../../shell/lib/api";
import { cn } from "../../../shell/lib/utils";
import { API, words } from "../lib";

export function EvidenceChips({ ids, open, onOpen }: { ids: string[]; open: string | null; onOpen: (id: string) => void }) {
  return (
    <span className="mt-1 flex flex-wrap gap-1">
      {ids.map((id) => (
        <HelpTip key={id} id="desk.evidence">
          <button
            className={cn("rounded-md border px-1.5 py-0.5 font-mono text-xs", open === id ? "border-violet bg-violet/10 text-violet" : "border-border bg-card text-foreground hover:border-violet")}
            onClick={() => onOpen(id)}
            data-testid="evidence-chip"
          >
            {id}
          </button>
        </HelpTip>
      ))}
    </span>
  );
}

/** The row or section behind an ID, as the tools returned it in this run. */
export function EvidencePanel({ id, row, onClose }: { id: string; row: Record<string, unknown> | undefined; onClose: () => void }) {
  const [found, setFound] = useState<Record<string, unknown> | null>(row ?? null);
  const [error, setError] = useState(false);
  useEffect(() => {
    setFound(row ?? null);
    setError(false);
    if (!row) getJson<Record<string, unknown>>(`${API}/passages/${encodeURIComponent(id)}`).then(setFound, () => setError(true));
  }, [id, row]);
  const isPassage = typeof found?.text === "string" && "section" in found;
  return (
    <div className="sticky bottom-0 z-10 rounded-xl border border-violet/40 bg-card p-3 shadow-lg" data-testid="evidence-panel">
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="font-mono text-sm font-semibold">{id}</span>
        <button aria-label="Close evidence" onClick={onClose}><X size={18} /></button>
      </div>
      {error && <p className="text-sm text-destructive">This row is not in the run on screen.</p>}
      {!found && !error && <div className="h-10 animate-pulse rounded-lg bg-secondary-hover/70" />}
      {found && isPassage && (
        <div className="text-sm">
          <p className="font-semibold">{String(found.title ?? "")} · {String(found.section)}</p>
          <p className="mt-1 whitespace-pre-wrap">{String(found.text)}</p>
        </div>
      )}
      {found && !isPassage && (
        <dl className="grid max-h-56 grid-cols-[repeat(auto-fill,minmax(12rem,1fr))] gap-x-4 gap-y-1 overflow-auto text-sm">
          {Object.entries(found).filter(([k, v]) => k !== "evidence_id" && (v === null || typeof v !== "object")).map(([k, v]) => (
            <div key={k}><dt className="text-xs text-muted-foreground">{words(k)}</dt><dd className="break-words">{v === null || v === "" ? "–" : String(v)}</dd></div>
          ))}
        </dl>
      )}
    </div>
  );
}
