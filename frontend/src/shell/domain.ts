import { createContext, useContext, type ComponentType, type ReactElement } from "react";
import type { TraceRow } from "./lib/derive";
import type { RunFacts, StepTech } from "./lib/step-tech";

/** What a domain gives the shell. Each one exports this from domains/<id>/index.tsx. */
export interface Domain {
  /** Same as the pack's id in the API. */
  id: string;
  /** Shown in the header; `accent` is the highlighted first word. */
  title: { accent: string; rest: string };
  /** "" for the first domain, "/<id>" for the others, so FieldOps links never changed. */
  base: string;
  nav: readonly (readonly [path: string, label: string])[];
  routes: readonly { path: string; element: ReactElement }[];
  SwitchBar: ComponentType;
  /** Words for this domain's tool steps. Null leaves a step to the shell. */
  describe?: (row: TraceRow) => string | null;
  summary?: (row: TraceRow) => string | null;
  stepTech?: (row: TraceRow, facts: RunFacts) => StepTech | null;
}

export const DomainContext = createContext<Domain | null>(null);
/** The domain on screen; shared components use it for links and wording. Null outside the app, as in unit tests. */
export const useDomain = (): Domain | null => useContext(DomainContext);
export const useBase = (): string => useDomain()?.base ?? "";

/** The domain whose base the path is under; the first one (base "") takes everything else. */
export function domainAt(path: string, domains: readonly Domain[]): Domain {
  const first = domains[0];
  if (!first) throw new Error("no domains");
  return domains.find((d) => d.base && (path === d.base || path.startsWith(`${d.base}/`))) ?? first;
}

/** Domains this UI has screens for and the API has loaded. Until the API answers, only the current one. */
export function available(domains: readonly Domain[], loaded: readonly string[] | null, current: Domain): Domain[] {
  return domains.filter((d) => d.id === current.id || loaded?.includes(d.id));
}
