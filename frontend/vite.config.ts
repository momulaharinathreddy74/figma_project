import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// One codebase, two builds:
//   npm run build           -> dist/          the landing site at / and the Vista UI at /app, served by FastAPI (local use)
//   npm run build:landing   -> dist-landing/  the landing site only, for a static host (no Vista UI, no API)
// `npm run dev` serves http://localhost:5173/ and forwards /api to the backend (default: a local backend on port 8001;
// change it with BACKEND_URL=http://host:port npm run dev).  `npm test` runs the unit tests (pure logic).
const backend = process.env["BACKEND_URL"] ?? "http://127.0.0.1:8001";

export default defineConfig(({ mode }) => {
  const landingOnly = mode === "landing";
  return {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    define: { __LANDING_ONLY__: JSON.stringify(landingOnly) },
    server: { proxy: { "/api": backend } },
    build: { outDir: landingOnly ? "dist-landing" : "dist", emptyOutDir: true },
    test: { environment: "node", include: ["src/**/*.test.ts"] },
  };
});
