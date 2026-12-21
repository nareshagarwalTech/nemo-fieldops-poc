import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const api = process.env.FIELDOPS_API ?? "http://127.0.0.1:8077";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, proxy: { "/api": { target: api, changeOrigin: true } } },
  preview: { port: 4173, proxy: { "/api": { target: api, changeOrigin: true } } },
  test: { environment: "jsdom", include: ["tests/**/*.test.ts?(x)"], setupFiles: ["tests/setup.ts"] },
});
