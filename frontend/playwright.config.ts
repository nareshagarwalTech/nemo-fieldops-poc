import { defineConfig } from "@playwright/test";

// Scene tests drive the real UI against the running API (make tools-server, make api).
// They use the installed Chrome (channel "chrome"), so no browser download is needed.
export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5173",
    channel: "chrome",
    headless: true,
    viewport: { width: 1600, height: 1000 },
    trace: "off",
  },
  webServer: {
    command: "npx vite --port 5173 --host 127.0.0.1 --strictPort",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: true,
    timeout: 30_000,
  },
});
