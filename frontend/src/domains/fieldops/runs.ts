import { useMemo } from "react";
import { useRun } from "../../shell/lib/run-context";

/** The three ways to start a FieldOps run, on the shell's shared run state. */
export function useFieldOpsRuns() {
  const { start, options: all } = useRun();
  // The switch list is shared between domains, and this API refuses a rail it does not have.
  const options = useMemo(() => ({ ...all, rails_off: all.rails_off.filter((r) => r !== "injection_screen") }), [all]);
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
