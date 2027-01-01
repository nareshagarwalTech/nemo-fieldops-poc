import { Check, Hourglass, OctagonX } from "lucide-react";
import { ACTOR } from "../lib/actors";
import type { JourneyStep } from "../lib/story";
import { cn, ms } from "../lib/utils";

const STATE = { done: "Done", now: "Happening now", waiting: "Waits for a person", stopped: "Stopped here", todo: "Not reached" };

/** The business flow as one row of steps: what happens, who does it, and how far this run is. */
export function Journey({ steps, selected, onSelect, testId = "journey", compact = false }: { steps: JourneyStep[]; selected?: string | null; onSelect?: (id: string) => void; testId?: string; compact?: boolean }) {
  return (
    <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:flex xl:gap-0" data-testid={testId}>
      {steps.map(({ step, state, ms: took }, i) => {
        const actor = ACTOR[step.actor];
        const on = selected === step.id;
        const reached = state !== "todo";
        const Icon = state === "waiting" ? Hourglass : state === "stopped" ? OctagonX : actor.icon;
        const body = (
          <>
            <span className="flex items-center">
              <span className={cn(
                "relative grid size-9 shrink-0 place-items-center rounded-full border-2 transition-colors",
                state === "stopped" ? "border-destructive bg-destructive text-destructive-foreground" : reached ? cn(actor.border, actor.bg, "text-background") : "border-input bg-card text-muted-foreground",
                state === "now" && "animate-pulse",
                on && "ring-4 ring-ring/20",
              )}>
                <Icon className="size-4" aria-hidden />
                {state === "done" && <span className="absolute -bottom-1 -right-1 grid size-4 place-items-center rounded-full border border-background bg-lime text-lime-foreground"><Check className="size-2.5" strokeWidth={3} aria-hidden /></span>}
              </span>
              {i < steps.length - 1 && <span className={cn("ml-2 hidden h-0.5 flex-1 rounded xl:block", steps[i + 1]!.state !== "todo" ? "bg-foreground/50" : "bg-border")} aria-hidden />}
            </span>
            <span className="mt-2 block pr-3 text-left">
              <span className="block text-sm font-semibold leading-tight">{step.title}</span>
              {!compact && <span className={cn("mt-0.5 block text-xs leading-snug", actor.text)}>{step.who}</span>}
              {(took != null && took > 0) || state === "waiting" || state === "now" || state === "stopped" ? (
                <span className="mt-0.5 block text-xs tabular-nums text-muted-foreground">{state === "done" ? ms(took) : STATE[state]}</span>
              ) : null}
            </span>
          </>
        );
        return (
          <li key={step.id} data-testid={`journey-${step.id}`} data-state={state} className="min-w-0 xl:flex-1">
            {onSelect ? (
              <button className={cn("block w-full rounded-lg p-1.5 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring", on && "bg-accent")} onClick={() => onSelect(step.id)} aria-pressed={on} aria-label={`${step.title}: ${STATE[state]}`}>
                {body}
              </button>
            ) : <div className="p-1.5">{body}</div>}
          </li>
        );
      })}
    </ol>
  );
}
