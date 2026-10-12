import "@fontsource/geist-sans/400.css";
import "@fontsource/geist-sans/500.css";
import "@fontsource/geist-sans/600.css";
import "@fontsource/geist-mono/400.css";
import "@fontsource/geist-mono/500.css";
import "@fontsource/poppins/600.css"; // the wordmark only
import "./landing.css";
import { useEffect } from "react";
import { Link, Route, Routes, useLocation } from "react-router";
import { SiteFooter, SiteNav } from "./components/Shell";
import { About } from "./pages/About";
import { Home } from "./pages/Home";
import { Limits } from "./pages/Limits";
import { Technicality } from "./pages/Technicality";

function NotFound() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center px-4">
      <div className="max-w-md text-center">
        <h1 className="text-7xl font-bold text-foreground">404</h1>
        <h2 className="mt-4 text-xl font-semibold text-foreground">Page not found</h2>
        <p className="mt-2 text-sm text-muted-foreground">The page you're looking for doesn't exist or has been moved.</p>
        <div className="mt-6">
          <Link
            to="/"
            className="inline-flex items-center justify-center rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            Go home
          </Link>
        </div>
      </div>
    </div>
  );
}

// A new page starts at the top, like a normal page load; a #hash link (/about#run) scrolls to its element once the page
// has rendered.
function ScrollToTop() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (!hash) {
      window.scrollTo(0, 0);
      return;
    }
    const id = decodeURIComponent(hash.slice(1));
    const t = setTimeout(() => document.getElementById(id)?.scrollIntoView(), 50);
    return () => clearTimeout(t);
  }, [pathname, hash]);
  return null;
}

// The marketing site: /, /technicality, /limits, /about.  It is only ever loaded on those paths, so its Tailwind
// styles (preflight included) never reach the Vista UI at /app.
export default function LandingApp() {
  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-background focus:px-3 focus:py-2">Skip to content</a>
      <ScrollToTop />
      <SiteNav />
      <main id="main">
        <Routes>
          <Route index element={<Home />} />
          <Route path="technicality" element={<Technicality />} />
          <Route path="limits" element={<Limits />} />
          <Route path="about" element={<About />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <SiteFooter />
    </>
  );
}
