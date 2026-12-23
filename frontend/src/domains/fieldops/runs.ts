import { useMemo } from "react";
import { useRun } from "../../shell/lib/run-context";

/** The three ways to start a FieldOps run, on the shell's shared run state. */
export function useFieldOpsRuns() {
  const { start, options } = useRun();
  return useMemo(
    () => ({
      ask: (question: string) => start("/api/ask", { question, options }, question),
      investigate: (alertId: string, label: string) =>
        start(`/api/alerts/${encodeURIComponent(alertId)}/investigate`, { options, draft: true }, label),
      workOrderRun: (woId: string, kind: "brief" | "summary", label: string) =>
        start(`/api/work-orders/${encodeURIComponent(woId)}/${kind}`, { options }, label),
    }),
    [start, options],
  );
}
