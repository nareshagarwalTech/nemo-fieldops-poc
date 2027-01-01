import { Bot, Database, ShieldCheck, UserRound, Wrench, type LucideIcon } from "lucide-react";
import type { TraceRow } from "./derive";

/** Who does a step. One colour and one icon each, everywhere in the app. */
export type Actor = "system" | "ai" | "safety" | "tool" | "person";

export const ACTOR: Record<Actor, { label: string; icon: LucideIcon; color: string; text: string; bg: string; soft: string; border: string }> = {
  system: { label: "System", icon: Database, color: "var(--muted-foreground)", text: "text-muted-foreground", bg: "bg-muted-foreground", soft: "bg-muted-foreground/10", border: "border-muted-foreground" },
  ai: { label: "AI model", icon: Bot, color: "var(--violet)", text: "text-violet", bg: "bg-violet", soft: "bg-violet/10", border: "border-violet" },
  safety: { label: "Safety check", icon: ShieldCheck, color: "var(--success)", text: "text-success", bg: "bg-success", soft: "bg-success/10", border: "border-success" },
  tool: { label: "Tool", icon: Wrench, color: "var(--primary)", text: "text-primary", bg: "bg-primary", soft: "bg-primary/10", border: "border-primary" },
  person: { label: "Person", icon: UserRound, color: "var(--warning)", text: "text-orange", bg: "bg-orange", soft: "bg-orange/10", border: "border-orange" },
};

const BY_KIND: Record<TraceRow["kind"], Actor> = { rail: "safety", llm: "ai", tool: "tool", approval: "person", node: "system" };
export const actorOf = (row: Pick<TraceRow, "kind">): Actor => BY_KIND[row.kind];
