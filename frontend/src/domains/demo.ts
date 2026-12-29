/** One stop of the guided demo. The words to say are in docs/DEMO_RUNBOOK.md: this text is on the shared screen. */
export interface Stop {
  title: string;
  /** What the audience should take from this screen, in one line. */
  point: string;
  to: string;
  /** A FieldOps recording to play on arrival. */
  play?: string;
}

/** The main path, in the order of docs/DEMO_RUNBOOK.md. It uses recordings, so it needs no hosted model. */
export const STOPS: readonly Stop[] = [
  { title: "The problem", point: "A machine alarm becomes a drafted repair, and a person decides.", to: "/" },
  { title: "The agent investigates", point: "It reads the sensors, the repair history, the manual and the parts, with a source for each claim.", to: "/copilot", play: "run-20261223-004049-a37aed" },
  { title: "A planner decides", point: "The AI has no way to approve its own work.", to: "/work-orders" },
  { title: "An unsafe request", point: "Separate checks refuse it before the agent starts.", to: "/copilot", play: "run-20261221-034416-91affa" },
  { title: "Assume the model is hacked", point: "Five layers stand between a bad model and real harm.", to: "/hacked-model" },
  { title: "Where each step runs", point: "Every step is traced, part by part.", to: "/architecture?run=demo:run-20261223-004049-a37aed" },
  { title: "A second product, same platform", point: "A team of agents works order and price problems. A person still decides.", to: "/supplychain/cases/EX-0f8d79aab1?replay=run-20261223-051301-b28fd9" },
  { title: "How good is it?", point: "Measured, with the misses shown.", to: "/evaluation" },
  { title: "What production would need", point: "What runs today, beside what I would build at scale.", to: "/under-the-hood" },
];
