import * as Dialog from "@radix-ui/react-dialog";
import { Fragment, useEffect, useState } from "react";
import { getJson } from "../../../shell/lib/api";
import { HelpTip } from "../../../shell/components/HelpTip";

const CITE = /\[([A-Z0-9][A-Z0-9-]+#s\d+(?:-\d+)?)\]/g;

interface Chunk {
  chunk_id: string;
  doc_id: string;
  title: string;
  section: string;
  text: string;
}

/** Renders the answer as light markdown (headings, lists, bold) with each [chunk_id] as a clickable chip. */
export function Answer({ text }: { text: string }) {
  const [open, setOpen] = useState<string | null>(null);
  const lines = text.split("\n");
  return (
    <div className="space-y-1 leading-relaxed" data-testid="answer">
      {lines.map((line, i) => {
        const h = /^(#{1,4})\s+(.*)$/.exec(line);
        if (h) return <h3 key={i} className="pt-2 font-semibold">{inline(h[2] ?? "", setOpen)}</h3>;
        if (/^\s*([-*]|\d+\.)\s+/.test(line))
          return <p key={i} className="pl-4">{inline(line.trim(), setOpen)}</p>;
        if (!line.trim()) return <div key={i} className="h-1" />;
        return <p key={i}>{inline(line, setOpen)}</p>;
      })}
      <SourceDrawer chunkId={open} onClose={() => setOpen(null)} />
    </div>
  );
}

function inline(text: string, open: (id: string) => void) {
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(CITE)) {
    parts.push(<Bold key={`t${last}`} text={text.slice(last, m.index)} />);
    const id = m[1] ?? "";
    parts.push(
      <HelpTip key={`c${m.index}`} id="chip.citation">
        <button
          onClick={() => open(id)}
          data-testid="citation-chip"
          className="mx-0.5 rounded bg-primary/10 px-1.5 font-mono text-sm text-primary hover:bg-primary/20"
        >
          {id}
        </button>
      </HelpTip>,
    );
    last = (m.index ?? 0) + m[0].length;
  }
  parts.push(<Bold key="end" text={text.slice(last)} />);
  return parts;
}

function Bold({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*)/).map((p, i) =>
        p.startsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong> : <Fragment key={i}>{p}</Fragment>,
      )}
    </>
  );
}

export function SourceDrawer({ chunkId, onClose }: { chunkId: string | null; onClose: () => void }) {
  const [chunk, setChunk] = useState<Chunk | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setChunk(null);
    setError(null);
    if (chunkId) getJson<Chunk>(`/api/chunks/${encodeURIComponent(chunkId)}`).then(setChunk, (e: Error) => setError(e.message));
  }, [chunkId]);
  return (
    <Dialog.Root open={chunkId != null} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-overlay" />
        <Dialog.Content className="fixed right-0 top-0 h-full w-[32rem] max-w-full overflow-auto bg-card p-5 shadow-lg" data-testid="source-drawer">
          <Dialog.Title className="font-mono text-sm text-muted-foreground">{chunkId}</Dialog.Title>
          {chunk && (
            <>
              <h3 className="mt-2 text-lg font-semibold">{chunk.title}</h3>
              <p className="text-sm font-medium text-muted-foreground">Section: {chunk.section}</p>
              <p className="mt-3 whitespace-pre-wrap leading-relaxed">{chunk.text}</p>
              <p className="mt-4 text-xs text-muted-foreground">Synthetic manual written for this demo.</p>
            </>
          )}
          {error && <p className="mt-3 text-destructive">{error}</p>}
          {!chunk && !error && <p className="mt-3 text-muted-foreground">Loading…</p>}
          <Dialog.Close className="absolute right-4 top-4 rounded-md border px-2">Close</Dialog.Close>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
