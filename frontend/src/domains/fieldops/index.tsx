import { Activity, BookOpen, ChartLine, Cog, ClipboardList, Database, House, LayoutDashboard, SearchCheck, ShieldCheck, Skull, Workflow, Wrench } from "lucide-react";
import type { Domain } from "../../shell/domain";
import { Architecture } from "../../shell/screens/Architecture";
import { Overview } from "../../shell/screens/Overview";
import { arch } from "./arch";
import { story } from "./story";
import { SwitchBar } from "./components/SwitchBar";
import { Assets } from "./screens/Assets";
import { Copilot } from "./screens/Copilot";
import { Dashboard } from "./screens/Dashboard";
import { Data } from "./screens/Data";
import { Evaluation } from "./screens/Evaluation";
import { Guardrails } from "../../shell/screens/Guardrails";
import { HackedModel } from "./screens/HackedModel";
import { HowItWorks } from "./screens/HowItWorks";
import { Traces } from "../../shell/screens/Traces";
import { UnderTheHood } from "../../shell/screens/UnderTheHood";
import { WorkOrders } from "./screens/WorkOrders";

export const fieldops: Domain = {
  id: "fieldops",
  title: { accent: "FieldOps", rest: "Copilot" },
  tagline: "Maintenance triage for equipment alarms",
  base: "",
  home: "/",
  api: "/api",
  story,
  arch,
  nav: [
    { title: null, items: [{ to: "/", label: "Overview", icon: House }] },
    { title: "Work", items: [
      { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { to: "/copilot", label: "Investigate", icon: SearchCheck },
      { to: "/work-orders", label: "Work orders", icon: ClipboardList },
      { to: "/equipment", label: "Assets", icon: Wrench },
    ] },
    { title: "Understand", items: [
      { to: "/architecture", label: "Architecture", icon: Workflow },
      { to: "/under-the-hood", label: "Under the hood", icon: Cog },
      { to: "/traces", label: "Traces", icon: Activity },
      { to: "/how-it-works", label: "How it works", icon: BookOpen },
    ] },
    { title: "Trust", items: [
      { to: "/guardrails", label: "Guardrails", icon: ShieldCheck },
      { to: "/hacked-model", label: "Hacked model", icon: Skull },
      { to: "/evaluation", label: "Evaluation", icon: ChartLine },
      { to: "/data", label: "Data", icon: Database },
    ] },
  ],
  routes: [
    { path: "/", element: <Overview /> },
    { path: "/copilot", element: <Copilot /> },
    { path: "/architecture", element: <Architecture /> },
    { path: "/work-orders", element: <WorkOrders /> },
    { path: "/work-orders/:id", element: <WorkOrders /> },
    { path: "/equipment", element: <Assets /> },
    { path: "/equipment/:id", element: <Assets /> },
    { path: "/traces", element: <Traces playAt={story.playAt} /> },
    { path: "/traces/:id", element: <Traces playAt={story.playAt} /> },
    { path: "/dashboard", element: <Dashboard /> },
    { path: "/guardrails", element: <Guardrails /> },
    { path: "/hacked-model", element: <HackedModel /> },
    { path: "/data", element: <Data /> },
    { path: "/evaluation", element: <Evaluation /> },
    { path: "/how-it-works", element: <HowItWorks /> },
    { path: "/under-the-hood", element: <UnderTheHood /> },
    { path: "/under-the-hood/:id", element: <UnderTheHood /> },
  ],
  SwitchBar,
};
