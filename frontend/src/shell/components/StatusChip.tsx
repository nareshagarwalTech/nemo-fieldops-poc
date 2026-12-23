import type { HelpId } from "../../help/help-content";
import { Chip } from "./ui";
import { HelpTip } from "./HelpTip";

const KNOWN: Record<string, { tone: "amber" | "green" | "red"; help: HelpId }> = {
  awaiting_approval: { tone: "amber", help: "chip.status.awaiting_approval" },
  approved: { tone: "green", help: "chip.status.approved" },
  rejected: { tone: "red", help: "chip.status.rejected" },
};

export function StatusChip({ status }: { status: string }) {
  const k = KNOWN[status];
  return (
    <HelpTip id={k?.help ?? "chip.status.other"}>
      <Chip tone={k?.tone ?? "slate"} className="font-medium" >
        <span data-testid="status-chip">{status.replaceAll("_", " ")}</span>
      </Chip>
    </HelpTip>
  );
}
