import * as Tooltip from "@radix-ui/react-tooltip";
import { NavLink, Route, Routes, useLocation } from "react-router";
import { DOMAINS } from "../domains";
import { DomainSwitcher } from "./components/DomainSwitcher";
import { TracePanel } from "./components/TracePanel";
import { DomainContext, domainAt } from "./domain";
import { cn } from "./lib/utils";

export function App() {
  const domain = domainAt(useLocation().pathname, DOMAINS);
  return (
    <DomainContext.Provider value={domain}>
    <Tooltip.Provider delayDuration={400}>
      <div className="grid h-screen grid-rows-[auto_auto_1fr]">
        <header className="flex items-center gap-6 border-b border-white/10 bg-ink px-4 py-2 text-white">
          <span className="font-display text-xl font-bold uppercase tracking-wide"><span className="text-ember">{domain.title.accent}</span> {domain.title.rest}</span>
          <DomainSwitcher domains={DOMAINS} current={domain} />
          <nav className="flex gap-1">
            {domain.nav.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === (domain.base || "/")} className={({ isActive }) => cn("rounded-md px-3 py-1 text-sm font-medium", isActive ? "bg-white/15 text-white shadow-[inset_0_-2px_0_var(--color-ember)]" : "text-slate-300 hover:bg-white/10 hover:text-white")}>
                {label}
              </NavLink>
            ))}
          </nav>
          <span className="ml-auto text-sm text-slate-300">Synthetic data · learning POC</span>
        </header>
        <domain.SwitchBar />
        <div className="grid min-h-0 grid-cols-1 lg:grid-cols-[1fr_26rem]">
          <main className="min-h-0 overflow-auto p-4">
            <Routes>
              {DOMAINS.flatMap((d) => d.routes).map((r) => (
                <Route key={r.path} path={r.path} element={r.element} />
              ))}
            </Routes>
          </main>
          <TracePanel />
        </div>
      </div>
    </Tooltip.Provider>
    </DomainContext.Provider>
  );
}
