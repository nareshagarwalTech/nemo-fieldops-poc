import { AGENT } from "./agent";
import { BASE } from "./base";
import { FRONT } from "./front";
import type { Layer } from "./types";

/** Top to bottom, the way a request travels. */
export const LAYERS: Layer[] = [...FRONT, ...AGENT, ...BASE];

export const GROUPS = [
  { title: "Getting in", ids: FRONT.map((l) => l.id) },
  { title: "Thinking and acting", ids: AGENT.map((l) => l.id) },
  { title: "Standing on", ids: BASE.map((l) => l.id) },
];

export const layerById = (id: string | undefined) => LAYERS.find((l) => l.id === id);

/** The layer that explains a box of the architecture diagram. */
export const layerOfNode = (domain: string, node: string) => LAYERS.find((l) => l.nodes[domain]?.includes(node));
