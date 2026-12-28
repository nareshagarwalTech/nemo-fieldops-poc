import type { Actor } from "../lib/actors";

/** The questions a large system is asked at every layer. */
export const CONCERNS = {
  scale: { title: "Scaling", ask: "What happens at a hundred times the load?", rule: "Find what runs out first, and scale on that. For an agent it is nearly always the model, not the processor." },
  latency: { title: "Latency and cost", ask: "Where do the seconds and the money go?", rule: "Most time and nearly all variable cost is model time. Fewer calls, shorter prompts and cached prefixes beat faster web servers." },
  failure: { title: "Failure and fallback", ask: "What does a person see when this part is down?", rule: "Every step has a timeout, a limit on retries, and something weaker to fall back to. The answer says when it was weaker." },
  tenancy: { title: "Many customers", ask: "Can one customer see or slow down another?", rule: "The customer's ID comes from a verified token at every hop. It is never an argument that a model can write." },
  governance: { title: "Data governance", ask: "Where does the data go, who may see it, how long is it kept?", rule: "Know each copy: database, index, prompt, trace, evaluation set. A deletion has to reach all of them." },
  security: { title: "Security", ask: "What can an attacker do who controls the model?", rule: "Treat the model as an untrusted user. What it may do is limited by code and tokens, not by its instructions." },
  release: { title: "Release and rollback", ask: "How does a change go out, and how does it come back?", rule: "A prompt, a model, a policy and an index are releases too. Each has a version, a gate and a way back." },
  reliability: { title: "Reliability and disaster recovery", ask: "What do we promise, and what if a whole region is lost?", rule: "Promise what a person feels: a run starts, a run finishes, a decision is never lost. Then decide how much failure each may have." },
} as const;
export type Concern = keyof typeof CONCERNS;

/** Something true of this app today. `has` must be in the file, so the sentence cannot outlive the code (tests/hood.test.ts). */
export interface Fact { text: string; file: string; has: string }
/** A measured number, from a committed result. */
export interface Measure { value: string; label: string; file: string; has: string }

export type Maker = "NVIDIA" | "AWS" | "Open source" | "Commercial" | "Standard";
export interface Option {
  name: string;
  by: Maker;
  what: string;
  good: string;
  cost: string;
  when: string;
  /** The maker's own page, where the claims were read. */
  doc?: string;
}

export interface Layer {
  id: string;
  title: string;
  /** The short form for the all-layers table. */
  today: string;
  production: string;
  question: string;
  actor: Actor;
  /** Boxes of the architecture diagram this layer explains, by product. */
  nodes: Record<string, string[]>;
  facts: Fact[];
  measured?: Measure[];
  inside: { title: string; text: string }[];
  /** Names from backend/core/source.py. */
  code: string[];
  breaks: { at: string; what: string }[];
  options: Option[];
  pick: { choice: string; because: string; unless: string };
  steps: string[];
  stages: { one: string; many: string };
  concerns: Partial<Record<Concern, string>>;
  ask: { q: string; a: string }[];
  live: { label: string; to: string }[];
}
