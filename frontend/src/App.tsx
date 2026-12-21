import * as Tooltip from "@radix-ui/react-tooltip";
import { NavLink, Route, Routes } from "react-router";
import { SwitchBar } from "./components/SwitchBar";
import { TracePanel } from "./components/TracePanel";
import { cn } from "./lib/utils";
import { Copilot } from "./screens/Copilot";
import { Dashboard } from "./screens/Dashboard";
import { Data } from "./screens/Data";
import { Evaluation } from "./screens/Evaluation";
import { HowItWorks } from "./screens/HowItWorks";
import { Traces } from "./screens/Traces";
import { WorkOrders } from "./screens/WorkOrders";

const NAV = [
  ["/dashboard", "Dashboard"],
  ["/", "Copilot"],
  ["/work-orders", "Work orders"],
  ["/traces", "Traces"],
  ["/data", "Data"],
  ["/evaluation", "Evaluation"],
  ["/how-it-works", "How it works"],
] as const;

export function App() {
  return (
    <Tooltip.Provider delayDuration={400}>
      <div className="grid h-screen grid-rows-[auto_auto_1fr]">
        <header className="flex items-center gap-6 bg-slate-900 px-4 py-2 text-white">
          <span className="font-semibold"><span className="text-nv">FieldOps</span> Copilot</span>
          <nav className="flex gap-1">
            {NAV.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cn("rounded px-3 py-1", isActive ? "bg-white/15" : "hover:bg-white/10")}>
                {label}
              </NavLink>
            ))}
          </nav>
          <span className="ml-auto text-sm text-slate-300">Synthetic data · learning POC</span>
        </header>
        <SwitchBar />
        <div className="grid min-h-0 grid-cols-1 lg:grid-cols-[1fr_26rem]">
          <main className="min-h-0 overflow-auto p-4">
            <Routes>
              <Route path="/" element={<Copilot />} />
              <Route path="/work-orders" element={<WorkOrders />} />
              <Route path="/work-orders/:id" element={<WorkOrders />} />
              <Route path="/traces" element={<Traces />} />
              <Route path="/traces/:id" element={<Traces />} />
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/data" element={<Data />} />
              <Route path="/evaluation" element={<Evaluation />} />
              <Route path="/how-it-works" element={<HowItWorks />} />
            </Routes>
          </main>
          <TracePanel />
        </div>
      </div>
    </Tooltip.Provider>
  );
}
