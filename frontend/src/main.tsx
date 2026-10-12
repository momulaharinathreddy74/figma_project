import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router";

// Each side is its own chunk with its own CSS: the landing site (Tailwind) and the Vista UI (hand-written CSS) are
// never on the same page.  The links between them are plain <a href>, a full page load, so their styles cannot mix.
// The landing-only build (`npm run build:landing`, the one that is deployed as a static site) leaves the Vista UI out
// entirely: the app talks to a backend that holds keys and has no login, so it only runs locally.
const Landing = lazy(() => import("./landing/LandingApp"));
const Vista = __LANDING_ONLY__ ? null : lazy(() => import("./VistaApp"));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Suspense fallback={null}>
        <Routes>
          {Vista && <Route path="/app/*" element={<Vista />} />}
          <Route path="/*" element={<Landing />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  </StrictMode>,
);
