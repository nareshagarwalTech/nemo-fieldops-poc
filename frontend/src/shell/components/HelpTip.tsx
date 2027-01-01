import * as Popover from "@radix-ui/react-popover";
import * as Tooltip from "@radix-ui/react-tooltip";
import { CircleHelp } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { HELP, type HelpId } from "../../help/help-content";

function Body({ id }: { id: HelpId }) {
  const h = HELP[id];
  return (
    <div className="max-w-xs space-y-1 text-sm">
      <p className="font-semibold">{h.title}</p>
      <p>
        {h.what} {h.why}
      </p>
      <p className="text-muted-foreground">Behind this: {h.behind}</p>
    </div>
  );
}

/** Accessible tooltip on hover, focus and long-press, 400 ms delay. `icon` adds a help icon with a popover. */
export function HelpTip({ id, children, icon = false, full = false }: { id: HelpId; children: ReactNode; icon?: boolean; full?: boolean }) {
  const press = useRef<number | null>(null);
  return (
    <span className={full ? "flex w-full" : "inline-flex items-center gap-1"} data-help-id={id}>
      <Tooltip.Root delayDuration={400}>
        <Tooltip.Trigger asChild>
          <span
            tabIndex={0}
            className={`${full ? "flex w-full" : "inline-flex"} rounded outline-none focus-visible:ring-2 focus-visible:ring-lime`}
            onTouchStart={() => {
              press.current = window.setTimeout(() => undefined, 500);
            }}
            onTouchEnd={() => press.current && window.clearTimeout(press.current)}
          >
            {children}
          </span>
        </Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content sideOffset={6} className="z-50 rounded-md bg-foreground px-3 py-2 text-background shadow-lg">
            <Body id={id} />
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
      {icon && (
        <Popover.Root>
          <Popover.Trigger aria-label={`About ${HELP[id].title}`} className="text-muted-foreground hover:text-foreground">
            <CircleHelp size={16} />
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content sideOffset={6} className="z-50 rounded-md bg-foreground px-3 py-2 text-background shadow-lg">
              <Body id={id} />
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>
      )}
    </span>
  );
}
