import type { Domain } from "../shell/domain";
import { fieldops } from "./fieldops";
import { supplychain } from "./supplychain";

/** In menu order. The first one lives at "/". */
export const DOMAINS: readonly Domain[] = [fieldops, supplychain];
