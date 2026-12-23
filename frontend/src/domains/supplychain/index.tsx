import type { Domain } from "../../shell/domain";
import { Guardrails } from "../../shell/screens/Guardrails";
import { Traces } from "../../shell/screens/Traces";
import { SwitchBar } from "./components/SwitchBar";
import { API, BASE, describe, stepTech, summary } from "./lib";
import { CasePage } from "./screens/Case";
import { Evaluation } from "./screens/Evaluation";
import { Inbox } from "./screens/Inbox";
import { Scale } from "./screens/Scale";

const traces = (
  <Traces
    api={API}
    playAt={(run) => {
      const started = run.events[0];
      return started?.type === "run_started" ? `${BASE}/cases/${String(started.options.exception_id)}` : BASE;
    }}
  />
);

export const supplychain: Domain = {
  id: "supplychain",
  title: { accent: "Exception", rest: "Desk" },
  base: BASE,
  nav: [
    [BASE, "Inbox"],
    [`${BASE}/traces`, "Traces"],
    [`${BASE}/guardrails`, "Guardrails"],
    [`${BASE}/evaluation`, "Evaluation"],
    [`${BASE}/scale`, "Scale"],
  ],
  routes: [
    { path: BASE, element: <Inbox /> },
    { path: `${BASE}/cases/:id`, element: <CasePage /> },
    { path: `${BASE}/traces`, element: traces },
    { path: `${BASE}/traces/:id`, element: traces },
    { path: `${BASE}/guardrails`, element: <Guardrails api={API} /> },
    { path: `${BASE}/evaluation`, element: <Evaluation /> },
    { path: `${BASE}/scale`, element: <Scale /> },
  ],
  SwitchBar,
  describe,
  summary,
  stepTech,
};
