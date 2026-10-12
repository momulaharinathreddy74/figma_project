import { Link, NavLink } from "react-router";
import { useState } from "react";
import { APP_URL, nav, site } from "@/landing/content";

export function SiteNav() {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-40 border-b bg-background/90 backdrop-blur">
      <div className="canvas flex h-16 items-center justify-between gap-4">
        <Link to="/" className="font-wordmark text-lg font-semibold tracking-tight">
          {site.name}
        </Link>
        <nav aria-label="Main" className="hidden items-center gap-7 md:flex">
          {nav.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end
              className={({ isActive }) =>
                isActive ? "text-sm text-foreground font-medium" : "text-sm text-muted-foreground hover:text-foreground"
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <a href={APP_URL} title={site.openAppHint} className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90">
            {site.openApp}
          </a>
          <button
            className="rounded-md border px-3 py-2 text-sm md:hidden"
            aria-expanded={open}
            aria-controls="mobile-nav"
            onClick={() => setOpen((o) => !o)}
          >
            Menu
          </button>
        </div>
      </div>
      {open && (
        <nav id="mobile-nav" aria-label="Mobile" className="canvas flex flex-col gap-1 pb-4 md:hidden">
          {nav.map((n) => (
            <Link key={n.to} to={n.to} onClick={() => setOpen(false)} className="py-2 text-sm">
              {n.label}
            </Link>
          ))}
        </nav>
      )}
      <div className="scroll-progress h-0.5 origin-left bg-primary" aria-hidden />
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="mt-24 border-t">
      <div className="canvas flex flex-col gap-4 py-10 text-sm text-muted-foreground md:flex-row md:items-center md:justify-between">
        <p>{site.footer}</p>
        <nav aria-label="Footer" className="flex flex-wrap gap-5">
          {nav.map((n) => (
            <Link key={n.to} to={n.to} className="hover:text-foreground">
              {n.label}
            </Link>
          ))}
          <a href={APP_URL} className="hover:text-foreground">{site.openApp}</a>
        </nav>
      </div>
    </footer>
  );
}
