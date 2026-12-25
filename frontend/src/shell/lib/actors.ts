import { Bot, Database, ShieldCheck, UserRound, Wrench, type LucideIcon } from "lucide-react";
import type { TraceRow } from "./derive";

/** Who does a step. One colour and one icon each, everywhere in the app. */
export type Actor = "system" | "ai" | "safety" | "tool" | "person";

export const ACTOR: Record<Actor, { label: string; icon: LucideIcon; color: string; text: string; bg: string; soft: string; border: string }> = {
  system: { label: "System", icon: Database, color: "#5b6474", text: "text-system", bg: "bg-system", soft: "bg-system/10", border: "border-system" },
  ai: { label: "AI model", icon: Bot, color: "#6d5ce8", text: "text-ai", bg: "bg-ai", soft: "bg-ai/10", border: "border-ai" },
  safety: { label: "Safety check", icon: ShieldCheck, color: "#0f8a7e", text: "text-safety", bg: "bg-safety", soft: "bg-safety/10", border: "border-safety" },
  tool: { label: "Tool", icon: Wrench, color: "#2f6fde", text: "text-tool", bg: "bg-tool", soft: "bg-tool/10", border: "border-tool" },
  person: { label: "Person", icon: UserRound, color: "#c8590f", text: "text-person", bg: "bg-person", soft: "bg-person/10", border: "border-person" },
};

const BY_KIND: Record<TraceRow["kind"], Actor> = { rail: "safety", llm: "ai", tool: "tool", approval: "person", node: "system" };
export const actorOf = (row: Pick<TraceRow, "kind">): Actor => BY_KIND[row.kind];
