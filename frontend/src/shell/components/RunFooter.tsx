import { Link } from "react-router";
import { blockOf, finalOf, totalTokens, traceRows } from "../lib/derive";
import { useBase } from "../domain";
import { ms } from "../lib/utils";
import type { FieldOpsEvent } from "../../types/events";
import { HelpTip } from "./HelpTip";
import { Chip } from "./ui";

export function RunFooter({ events, replaying }: { events: FieldOpsEvent[]; replaying: boolean }) {
  const base = useBase();
  const final = finalOf(events);
  const block = blockOf(events);
  const first = events[0];
  if (!first || (!final && !block)) return null;
  const rails = traceRows(events).filter((r) => r.kind === "rail");
  const passed = rails.filter((r) => r.status === "ok").length;
  const skipped = rails.filter((r) => r.status === "skipped").length;
  const guardrailsOn = (first.type === "run_started" && (first.options as { guardrails?: boolean }).guardrails) ?? false;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-border pt-2 text-sm text-muted-foreground" data-testid="run-footer">
      {replaying && <Chip tone="amber">Replay</Chip>}
      <Link to={`${base}/traces/${first.run_id}`} className="font-mono link">
        trace {first.trace_id?.slice(0, 12) ?? first.run_id}
      </Link>
      <span>{ms(final?.duration_ms ?? block?.duration_ms ?? null)}</span>
      {totalTokens(events) != null && <span>{totalTokens(events)?.toLocaleString()} tokens</span>}
      {final && <span>tools: {final.tools_called.join(", ") || "none"}</span>}
      <HelpTip id="chip.rail">
        <Chip tone={block ? "red" : "green"}>
          {!guardrailsOn ? "rails off" : block ? `blocked by ${block.rail}` : `${passed} of ${rails.length - skipped} checks passed${skipped ? `, ${skipped} not needed` : ""}`}
        </Chip>
      </HelpTip>
    </div>
  );
}
