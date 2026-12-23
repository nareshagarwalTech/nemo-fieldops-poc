import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App } from "./shell/App";
import { AccessGate } from "./shell/components/AccessGate";
import { RunProvider } from "./shell/lib/run-context";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AccessGate>
        <RunProvider>
          <App />
        </RunProvider>
      </AccessGate>
    </BrowserRouter>
  </StrictMode>,
);
