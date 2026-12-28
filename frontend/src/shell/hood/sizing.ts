/** The arithmetic of eval/capacity.py, for any load. Tests hold the two together. */

/** Measured here: eval/results/desk/scorecard.json and eval/results/scale/limit.json. */
export const MEASURED = {
  callsPerCase: 16.5,
  toolCallsPerCase: 19.7,
  inputTokens: 44559,
  outputTokens: 3812,
  secondsPerCase: 53.1,
  casesPerWorkerMinute: 9.03,
} as const;

/** Set in this app's code, or reported by users of the free key. */
export const LIMITS = { hostedPerMinute: 40, partitions: 24, gatewayPerTenantMinute: 600 } as const;
export const SPARE = 0.7;

export interface Load {
  casesPerHour: number;
  /** Busiest hour against the average one. */
  peak: number;
  tenants: number;
  /** Share of prompt tokens the server already has in its cache, 0 to 1. */
  cached: number;
  /** Assumed: nobody has measured a GPU in this project. */
  gpuInputPerSecond: number;
  gpuOutputPerSecond: number;
  gpuDollarsPerHour: number;
}

export const START: Load = { casesPerHour: 6000, peak: 1, tenants: 10, cached: 0.5, gpuInputPerSecond: 10000, gpuOutputPerSecond: 1000, gpuDollarsPerHour: 2.24 };

export interface Bound { name: string; load: number; limit: number; fix: string }

export function size(l: Load) {
  const perMinute = (l.casesPerHour * l.peak) / 60;
  const workers = Math.max(1, Math.ceil(perMinute / (MEASURED.casesPerWorkerMinute * SPARE)));
  const requests = perMinute * MEASURED.callsPerCase;
  const input = perMinute * MEASURED.inputTokens;
  const output = perMinute * MEASURED.outputTokens;
  // A GPU second is spent on either reading or writing, so the two shares add up.
  const busy = (input * (1 - l.cached)) / 60 / l.gpuInputPerSecond + output / 60 / l.gpuOutputPerSecond;
  const gpus = Math.max(1, Math.ceil(busy / SPARE)) + 1; // one more, so that losing one is not an outage
  const toolCalls = perMinute * MEASURED.toolCallsPerCase;
  const bounds: Bound[] = [
    { name: "Free model key, requests a minute", load: requests, limit: LIMITS.hostedPerMinute, fix: "Paid capacity or our own GPUs" },
    { name: "Tool gateway, calls a minute for one customer", load: toolCalls / Math.max(1, l.tenants), limit: LIMITS.gatewayPerTenantMinute, fix: "A limit for each contract, kept in a shared store" },
    { name: "Event log partitions, one worker each at most", load: workers, limit: LIMITS.partitions, fix: "More partitions, planned before they are needed" },
  ];
  return {
    perMinute,
    workers,
    requests,
    input,
    output,
    toolCalls,
    /** Little's law: how many are in the system is how fast they arrive times how long they stay. */
    inFlight: (perMinute / 60) * MEASURED.secondsPerCase,
    gpus,
    gpuDollarsPerDay: gpus * l.gpuDollarsPerHour * 24,
    centsPerCase: l.casesPerHour > 0 ? (gpus * l.gpuDollarsPerHour * 100) / l.casesPerHour : 0,
    /** Tightest first. Above 1 the limit is passed. */
    bounds: bounds.sort((a, b) => b.load / b.limit - a.load / a.limit),
  };
}
