import * as Popover from "@radix-ui/react-popover";
import { SlidersHorizontal } from "lucide-react";
import type { ReactNode } from "react";
import type { HelpId } from "../../help/help-content";
import { useRun } from "../lib/run-context";
import { HelpTip } from "./HelpTip";
import { buttonVariants, Toggle } from "./ui";

/** One setting: its name with help, and its control on the right. */
export function Setting({ help, label, note, children }: { help: HelpId; label: string; note?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2">
      <div className="min-w-0 text-sm">
        <HelpTip id={help} icon><span className="font-medium">{label}</span></HelpTip>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </div>
      {children}
    </div>
  );
}

/** Everything that changes how the next run behaves, behind one button that says what is set now. */
export function RunSettings({ summary, changed, children }: { summary: string; changed: boolean; children: ReactNode }) {
  const { switches, setSwitch } = useRun();
  return (
    <Popover.Root>
      <Popover.Trigger className={buttonVariants({ variant: "ghost" })} data-testid="run-settings" aria-label="Run settings">
        <SlidersHorizontal aria-hidden />
        <span className="hidden xl:inline">{summary}</span>
        {changed && <span className="size-2 rounded-full bg-orange" title="Changed from the defaults" />}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content onOpenAutoFocus={(e) => { e.preventDefault(); (e.currentTarget as HTMLElement).focus(); }} align="end" sideOffset={8} className="z-30 w-88 rounded-xl outline-none border bg-card p-4 shadow-lg data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95" data-testid="run-settings-panel">
          <p className="text-sm font-semibold">Run settings</p>
          <p className="mb-1 text-xs text-muted-foreground">They apply to your own runs, from the next one you start.</p>
          <div className="divide-y">
            {children}
            <Setting help="switch.present" label="Large type">
              <Toggle hideLabel label="Large type" checked={switches.present} onChange={(v) => setSwitch("present", v)} testId="switch-present" />
            </Setting>
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
