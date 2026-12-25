import type { LucideIcon } from "lucide-react";
import { createContext, useContext, type ComponentType, type ReactElement } from "react";
import type { ArchModel } from "./lib/arch";
import type { TraceRow } from "./lib/derive";
import type { RunFacts, StepTech } from "./lib/step-tech";
import type { Story } from "./lib/story";

export interface NavItem { to: string; label: string; icon: LucideIcon }
export interface NavGroup { title: string | null; items: readonly NavItem[] }

/** What a domain gives the shell. Each one exports this from domains/<id>/index.tsx. */
export interface Domain {
  /** Same as the pack's id in the API. */
  id: string;
  title: { accent: string; rest: string };
  /** One line under the name in the product menu. */
  tagline: string;
  /** "" for the first domain, "/<id>" for the others, so FieldOps links never changed. */
  base: string;
  /** Where a newcomer starts: the business story. */
  home: string;
  nav: readonly NavGroup[];
  routes: readonly { path: string; element: ReactElement }[];
  /** Role, replay and run settings, shown in the top bar. */
  SwitchBar: ComponentType;
  /** Where this domain's runs are served. */
  api: string;
  /** The business flow, and which trace steps belong to each part of it. */
  story: Story;
  /** The components, and which of them each trace step touches. */
  arch: ArchModel;
  /** Words for this domain's tool steps. Null leaves a step to the shell. */
  describe?: (row: TraceRow) => string | null;
  summary?: (row: TraceRow) => string | null;
  stepTech?: (row: TraceRow, facts: RunFacts) => StepTech | null;
}

export const DomainContext = createContext<Domain | null>(null);
/** The domain on screen; shared components use it for links and wording. Null outside the app, as in unit tests. */
export const useDomain = (): Domain | null => useContext(DomainContext);
export const useBase = (): string => useDomain()?.base ?? "";

export const navPaths = (d: Domain): string[] => d.nav.flatMap((g) => g.items.map((i) => i.to));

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
