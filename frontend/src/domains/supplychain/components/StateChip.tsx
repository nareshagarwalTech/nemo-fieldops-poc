import { HelpTip } from "../../../shell/components/HelpTip";
import { Chip } from "../../../shell/components/ui";
import { STATE, words } from "../lib";

export function StateChip({ state }: { state: string }) {
  const s = STATE[state];
  return (
    <HelpTip id="desk.state">
      <Chip tone={s?.tone ?? "slate"} className="whitespace-nowrap font-medium"><span data-testid="case-state">{s?.label ?? words(state)}</span></Chip>
    </HelpTip>
  );
}
