// @lovable.dev/vite-tanstack-config already includes the following — do NOT add them manually
// or the app will break with duplicate plugins:
//   - TanStack devtools (dev-only, first), tanstackStart, viteReact, tailwindcss, tsConfigPaths,
//     nitro (build-only using cloudflare as a default target), VITE_* env injection, @ path alias,
//     React/TanStack dedupe, error logger plugins, and sandbox detection (port/host/strictPort).
// You can pass additional config via defineConfig({ vite: { ... }, etc... }) if needed.
import { defineConfig } from "@lovable.dev/vite-tanstack-config";

// The Vista POC backend (FastAPI). `npm run dev` forwards the backend's paths to it, so the site, the app at /app
// and the API all answer from this dev server's address (same origin, so no CORS is needed). The site's own
// routes (/, /technicality, /limits, /about) are not in this list. To point at another backend:
//   BACKEND_URL=http://host:8000 npm run dev
const backend = process.env["BACKEND_URL"] ?? "http://127.0.0.1:8000";
const backendPaths = ["app", "designs", "health", "package", "figma", "extract", "static", "docs", "openapi.json"];

export default defineConfig({
  tanstackStart: {
    // Redirect TanStack Start's bundled server entry to src/server.ts (our SSR error wrapper).
    // nitro/vite builds from this
    server: { entry: "server" },
  },
  vite: {
    server: {
      proxy: Object.fromEntries(backendPaths.map((p) => [`^/${p.replace(".", "\\.")}(?:/|$|\\?)`, { target: backend }])),
    },
  },
});
