import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import type { FieldOpsEvent } from "../../types/events";
import { streamRun, type Role } from "./api";

export const MODELS = [
  { id: "nvidia/nemotron-3.5-super-vl-120b-a12b", label: "Nemotron 3.5 Super" },
  { id: "nvidia/nemotron-3.5-lightning-30b-a3b", label: "Nemotron 3.5 Lightning" },
] as const;

export interface Switches {
  rerank: boolean;
  guardrails: boolean;
  /** Single rails switched off for this visitor's runs (Guardrails page). Sent with each run, never stored server-side. */
  railsOff: string[];
  model: string;
  role: Role;
  replay: boolean;
  present: boolean;
}

export interface RunState {
  events: FieldOpsEvent[];
  running: boolean;
  replaying: boolean;
  error: string | null;
  label: string | null;
}

interface Ctx {
  switches: Switches;
  setSwitch: <K extends keyof Switches>(key: K, value: Switches[K]) => void;
  run: RunState;
  /** Starts a run on any domain's streaming endpoint and shows its events. */
  start: (path: string, body: unknown, label: string) => Promise<void>;
  /** The run options the switches add up to, as every run endpoint takes them. */
  options: { rerank: boolean; guardrails: boolean; rails_off: string[]; model: string };
  replay: (events: FieldOpsEvent[], label: string) => Promise<void>;
  stop: () => void;
}

const RunContext = createContext<Ctx | null>(null);
const EMPTY: RunState = { events: [], running: false, replaying: false, error: null, label: null };

export function RunProvider({ children }: { children: ReactNode }) {
  const [switches, setSwitches] = useState<Switches>({
    rerank: true,
    guardrails: true,
    railsOff: [],
    model: MODELS[0].id,
    role: "technician",
    replay: false,
    present: false,
  });
  const [run, setRun] = useState<RunState>(EMPTY);
  const abort = useRef<AbortController | null>(null);

  const setSwitch = useCallback(<K extends keyof Switches>(key: K, value: Switches[K]) => {
    setSwitches((s) => ({ ...s, [key]: value }));
    if (key === "present") document.documentElement.classList.toggle("present", Boolean(value));
  }, []);

  const start = useCallback(
    async (path: string, body: unknown, label: string) => {
      abort.current?.abort();
      const controller = new AbortController();
      abort.current = controller;
      setRun({ events: [], running: true, replaying: false, error: null, label });
      try {
        await streamRun(
          path,
          body,
          switches.role,
          (ev) => {
            if (ev.type === "heartbeat") return;
            setRun((r) => ({ ...r, events: [...r.events, ev] }));
          },
          controller.signal,
        );
      } catch (e) {
        if (!controller.signal.aborted) setRun((r) => ({ ...r, error: (e as Error).message }));
      } finally {
        setRun((r) => ({ ...r, running: false }));
      }
    },
    [switches.role],
  );

  const options = useMemo(
    () => ({ rerank: switches.rerank, guardrails: switches.guardrails, rails_off: switches.railsOff, model: switches.model }),
    [switches.rerank, switches.guardrails, switches.railsOff, switches.model],
  );

  /** Replays stored events at their original pace (gaps capped at 4 s so a slow model call does not stall). */
  const replay = useCallback(async (events: FieldOpsEvent[], label: string) => {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setRun({ events: [], running: true, replaying: true, error: null, label });
    let prev = events[0]?.ts ?? 0;
    for (const ev of events) {
      if (ev.type === "heartbeat") continue;
      const gap = Math.min(4000, Math.max(0, (ev.ts - prev) * 1000));
      prev = ev.ts;
      await new Promise((r) => setTimeout(r, gap));
      if (controller.signal.aborted) return;
      setRun((r) => ({ ...r, events: [...r.events, ev] }));
    }
    setRun((r) => ({ ...r, running: false }));
  }, []);

  const stop = useCallback(() => {
    abort.current?.abort();
    setRun((r) => ({ ...r, running: false }));
  }, []);

  const value = useMemo(
    () => ({ switches, setSwitch, run, start, options, replay, stop }),
    [switches, setSwitch, run, start, options, replay, stop],
  );
  return <RunContext.Provider value={value}>{children}</RunContext.Provider>;
}

export function useRun(): Ctx {
  const ctx = useContext(RunContext);
  if (!ctx) throw new Error("useRun outside RunProvider");
  return ctx;
}
