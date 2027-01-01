import * as Tooltip from "@radix-ui/react-tooltip";
import { PanelLeft, Presentation } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router";
import { DOMAINS } from "../domains";
import { STOPS } from "../domains/demo";
import { DemoBar, useDemo } from "./components/DemoBar";
import { DomainSwitcher } from "./components/DomainSwitcher";
import { TracePanel } from "./components/TracePanel";
import { Button } from "./components/ui";
import { DomainContext, domainAt, type Domain } from "./domain";
import { cn } from "./lib/utils";

const KEY = "fieldops.sidebar";

function Sidebar({ domain, narrow }: { domain: Domain; narrow: boolean }) {
  return (
    <aside className={cn("flex min-h-0 flex-col border-r bg-sidebar", narrow ? "w-14" : "w-14 lg:w-60")}>
      <div className={cn("px-3 pb-2 pt-3", narrow ? "hidden" : "hidden lg:block")}>
        <DomainSwitcher domains={DOMAINS} current={domain} />
        <p className="mt-1.5 px-1 text-xs leading-snug text-muted-foreground">{domain.tagline}</p>
      </div>
      <nav className="min-h-0 flex-1 space-y-3 overflow-y-auto px-2 py-2" aria-label="Main">
        {domain.nav.map((g, i) => (
          <div key={g.title ?? i}>
            {g.title && <p className={cn("px-2.5 pb-1 text-xs font-medium text-muted-foreground", narrow ? "hidden" : "hidden lg:block")}>{g.title}</p>}
            <ul className="space-y-0.5">
              {g.items.map((n) => (
                <li key={n.to}>
                  <NavLink
                    to={n.to}
                    end={n.to === (domain.base || "/")}
                    title={n.label}
                    aria-label={n.label}
                    className={({ isActive }) => cn(
                      "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                      isActive ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground",
                    )}
                  >
                    <n.icon className="size-4 shrink-0" aria-hidden />
                    <span className={narrow ? "hidden" : "hidden lg:inline"}>{n.label}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <p className={cn("border-t px-4 py-2 text-xs leading-snug text-muted-foreground", narrow ? "hidden" : "hidden lg:block")}>
        <span title="No real company, equipment or customer."><b className="font-semibold text-foreground">Synthetic data · learning POC</b></span>
      </p>
    </aside>
  );
}

export function App() {
  const { pathname } = useLocation();
  const domain = domainAt(pathname, DOMAINS);
  const [narrow, setNarrow] = useState(() => localStorage.getItem(KEY) === "narrow");
  const main = useRef<HTMLElement>(null);
  const demo = useDemo(STOPS);
  // The demo shrinks the menu to leave room, without changing what the visitor chose.
  const presenting = demo.at !== null;
  useEffect(() => setNarrow(presenting || localStorage.getItem(KEY) === "narrow"), [presenting]);
  useEffect(() => { main.current?.scrollTo?.(0, 0); }, [pathname]);
  const label = domain.nav.flatMap((g) => g.items).filter((n) => pathname === n.to || pathname.startsWith(`${n.to}/`)).sort((a, b) => b.to.length - a.to.length)[0]?.label;
  useEffect(() => { document.title = `${label ? `${label} · ` : ""}${domain.title.accent} ${domain.title.rest}`; }, [label, domain]);
  return (
    <DomainContext.Provider value={domain}>
      <Tooltip.Provider delayDuration={400}>
        <div className="grid h-screen grid-cols-[auto_minmax(0,1fr)]">
          <Sidebar domain={domain} narrow={narrow} />
          <div className="flex min-h-0 min-w-0 flex-col">
            <header className="flex min-h-14 flex-wrap items-center gap-2 border-b bg-card px-3 py-2">
              <Button
                variant="quiet"
                size="icon"
                className="hidden lg:inline-flex"
                aria-label={narrow ? "Show the menu" : "Shrink the menu"}
                onClick={() => { if (!presenting) localStorage.setItem(KEY, narrow ? "wide" : "narrow"); setNarrow(!narrow); }}
              >
                <PanelLeft />
              </Button>
              <span className="text-sm font-semibold">{domain.title.accent} {domain.title.rest}</span>
              <span className={cn("rounded-full border px-2 py-0.5 text-xs text-muted-foreground", narrow ? "" : "lg:hidden")}>Synthetic data · learning POC</span>
              <div className="ml-auto flex flex-wrap items-center gap-2" data-testid="switch-bar">
                {!presenting && <Button variant="ghost" className="hidden sm:inline-flex" aria-label="Start the guided demo" onClick={() => demo.go(0)} data-testid="demo-start"><Presentation aria-hidden /> <span className="hidden xl:inline">Demo</span></Button>}
                <domain.SwitchBar />
                <TracePanel />
              </div>
            </header>
            <main ref={main} className="min-h-0 flex-1 overflow-auto p-4 lg:p-6">
              <Routes>
                {DOMAINS.flatMap((d) => d.routes).map((r) => (
                  <Route key={r.path} path={r.path} element={r.element} />
                ))}
              </Routes>
            </main>
            {demo.at !== null && <DemoBar stops={STOPS} at={demo.at} go={demo.go} end={demo.end} />}
          </div>
        </div>
      </Tooltip.Provider>
    </DomainContext.Provider>
  );
}
