import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import type { Stop } from "../../domains/demo";
import type { FieldOpsEvent } from "../../types/events";
import { getJson } from "../lib/api";
import { useRun } from "../lib/run-context";
import { Button } from "./ui";

const KEY = "fieldops.demo";

/** The guided demo: which stop is on, and how to move. A reload keeps the stop. */
export function useDemo(stops: readonly Stop[]) {
  const { setSwitch, stop: stopRun, replay } = useRun();
  const navigate = useNavigate();
  const [at, setAt] = useState<number | null>(() => {
    const kept = sessionStorage.getItem(KEY);
    return kept !== null && stops[Number(kept)] ? Number(kept) : null;
  });
  const moves = useRef(0);

  const go = useCallback((to: number) => {
    const s = stops[to];
    if (!s) return;
    const move = ++moves.current;
    sessionStorage.setItem(KEY, String(to));
    setAt(to);
    // Every stop starts from the same settings, whatever was changed at the one before.
    stopRun();
    setSwitch("replay", false);
    setSwitch("role", "technician");
    setSwitch("deskRole", "analyst");
    setSwitch("guardrails", true);
    setSwitch("railsOff", []);
    if (!s.play) return void navigate(s.to);
    getJson<{ events: FieldOpsEvent[] }>(`/api/demo-runs/${s.play}`).then(
      (r) => {
        if (move !== moves.current) return;
        void replay(r.events, s.title);
        void navigate(s.to);
      },
      () => move === moves.current && void navigate(s.to),
    );
  }, [stops, stopRun, setSwitch, navigate, replay]);

  const end = useCallback(() => {
    moves.current += 1;
    sessionStorage.removeItem(KEY);
    setAt(null);
  }, []);

  // Presentation remotes send Page Down and Page Up.
  useEffect(() => {
    if (at === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "PageDown" && e.key !== "PageUp") return;
      if (e.target instanceof HTMLElement && e.target.closest("input, textarea, select, [role=dialog]")) return;
      e.preventDefault();
      if (!e.repeat) go(at + (e.key === "PageDown" ? 1 : -1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [at, go]);

  return { at, go, end };
}

export function DemoBar({ stops, at, go, end }: { stops: readonly Stop[]; at: number; go: (to: number) => void; end: () => void }) {
  const s = stops[at]!;
  const next = stops[at + 1];
  return (
    <section className="flex items-center gap-3 border-t bg-foreground px-3 py-2 text-background" aria-label="Guided demo" data-testid="demo-bar">
      <Button size="icon" className="bg-background/10 hover:bg-background/20" aria-label="Previous stop" disabled={at === 0} onClick={() => go(at - 1)} data-testid="demo-back"><ChevronLeft /></Button>
      <p className="min-w-0 flex-1" aria-live="polite">
        <span className="block truncate font-semibold leading-tight"><span className="mr-2 tabular-nums text-background/60">{at + 1} of {stops.length}</span>{s.title}</span>
        <span className="hidden truncate text-sm text-background/75 sm:block">{s.point}</span>
      </p>
      {next
        ? <Button className="bg-card text-foreground hover:bg-background/85" onClick={() => go(at + 1)} data-testid="demo-next"><span className="hidden md:inline">Next: {next.title}</span><span className="md:hidden">Next</span> <ChevronRight aria-hidden /></Button>
        : <Button className="bg-card text-foreground hover:bg-background/85" onClick={end} data-testid="demo-finish">Finish</Button>}
      <Button size="icon" className="bg-transparent hover:bg-background/20" aria-label="Leave the demo" onClick={end} data-testid="demo-end"><X /></Button>
    </section>
  );
}
