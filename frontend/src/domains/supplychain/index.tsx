import { Activity, ChartLine, Cog, Gauge, House, Inbox as InboxIcon, Layers, ShieldCheck, Workflow } from "lucide-react";
import type { Domain } from "../../shell/domain";
import { Architecture } from "../../shell/screens/Architecture";
import { Guardrails } from "../../shell/screens/Guardrails";
import { Overview } from "../../shell/screens/Overview";
import { Stack } from "../../shell/screens/Stack";
import { Traces } from "../../shell/screens/Traces";
import { UnderTheHood } from "../../shell/screens/UnderTheHood";
import { arch } from "./arch";
import { story } from "./story";
import { SwitchBar } from "./components/SwitchBar";
import { API, BASE, describe, stepTech, summary } from "./lib";
import { CasePage } from "./screens/Case";
import { Evaluation } from "./screens/Evaluation";
import { Inbox } from "./screens/Inbox";
import { Scale } from "./screens/Scale";

const traces = <Traces api={API} playAt={story.playAt} />;

export const supplychain: Domain = {
  id: "supplychain",
  title: { accent: "Exception", rest: "Desk" },
  tagline: "Supply chain and order-to-cash problems",
  base: BASE,
  home: `${BASE}/overview`,
  api: API,
  story,
  arch,
  nav: [
    { title: null, items: [{ to: `${BASE}/overview`, label: "Overview", icon: House }] },
    { title: "Work", items: [{ to: BASE, label: "Inbox", icon: InboxIcon }] },
    { title: "Understand", items: [
      { to: `${BASE}/architecture`, label: "Architecture", icon: Workflow },
      { to: `${BASE}/under-the-hood`, label: "Under the hood", icon: Cog },
      { to: `${BASE}/traces`, label: "Traces", icon: Activity },
      { to: `${BASE}/why`, label: "Why this stack", icon: Layers },
    ] },
    { title: "Trust", items: [
      { to: `${BASE}/guardrails`, label: "Guardrails", icon: ShieldCheck },
      { to: `${BASE}/evaluation`, label: "Evaluation", icon: ChartLine },
      { to: `${BASE}/scale`, label: "Scale", icon: Gauge },
    ] },
  ],
  routes: [
    { path: `${BASE}/overview`, element: <Overview /> },
    { path: BASE, element: <Inbox /> },
    { path: `${BASE}/cases/:id`, element: <CasePage /> },
    { path: `${BASE}/traces`, element: traces },
    { path: `${BASE}/traces/:id`, element: traces },
    { path: `${BASE}/guardrails`, element: <Guardrails api={API} /> },
    { path: `${BASE}/evaluation`, element: <Evaluation /> },
    { path: `${BASE}/scale`, element: <Scale /> },
    { path: `${BASE}/why`, element: <Stack /> },
    { path: `${BASE}/architecture`, element: <Architecture /> },
    { path: `${BASE}/under-the-hood`, element: <UnderTheHood /> },
    { path: `${BASE}/under-the-hood/:id`, element: <UnderTheHood /> },
  ],
  SwitchBar,
  describe,
  summary,
  stepTech,
};
