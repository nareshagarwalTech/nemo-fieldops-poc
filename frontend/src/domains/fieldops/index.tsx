import type { Domain } from "../../shell/domain";
import { SwitchBar } from "./components/SwitchBar";
import { Assets } from "./screens/Assets";
import { Copilot } from "./screens/Copilot";
import { Dashboard } from "./screens/Dashboard";
import { Data } from "./screens/Data";
import { Evaluation } from "./screens/Evaluation";
import { Guardrails } from "../../shell/screens/Guardrails";
import { HowItWorks } from "./screens/HowItWorks";
import { Traces } from "../../shell/screens/Traces";
import { WorkOrders } from "./screens/WorkOrders";

export const fieldops: Domain = {
  id: "fieldops",
  title: { accent: "FieldOps", rest: "Copilot" },
  base: "",
  nav: [
    ["/dashboard", "Dashboard"],
    ["/", "Copilot"],
    ["/work-orders", "Work orders"],
    ["/equipment", "Assets"],
    ["/traces", "Traces"],
    ["/guardrails", "Guardrails"],
    ["/data", "Data"],
    ["/evaluation", "Evaluation"],
    ["/how-it-works", "How it works"],
  ],
  routes: [
    { path: "/", element: <Copilot /> },
    { path: "/work-orders", element: <WorkOrders /> },
    { path: "/work-orders/:id", element: <WorkOrders /> },
    { path: "/equipment", element: <Assets /> },
    { path: "/equipment/:id", element: <Assets /> },
    { path: "/traces", element: <Traces playAt={() => "/"} /> },
    { path: "/traces/:id", element: <Traces playAt={() => "/"} /> },
    { path: "/dashboard", element: <Dashboard /> },
    { path: "/guardrails", element: <Guardrails /> },
    { path: "/data", element: <Data /> },
    { path: "/evaluation", element: <Evaluation /> },
    { path: "/how-it-works", element: <HowItWorks /> },
  ],
  SwitchBar,
};
