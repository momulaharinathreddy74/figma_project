import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built app is served by FastAPI at /app, so assets are addressed under that base.
// `npm run dev` serves the app at http://localhost:5173/app/ and forwards API calls to the backend
// (change this address if uvicorn runs elsewhere).
const backend = "http://127.0.0.1:8000";

export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: { proxy: { "/designs": backend, "/health": backend, "/package": backend } },
  build: { outDir: "dist", emptyOutDir: true },
});
