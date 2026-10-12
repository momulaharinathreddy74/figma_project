// After `vite build --mode landing`: make every landing route work as a direct visit on any static host.
//   - technicality/index.html, limits/index.html, about/index.html: the built page with that route's own title and
//     description, so a visit works with no host rewrite rules at all (and shows the right title before any script runs)
//   - 404.html and _redirects: the fallback some hosts use for any other path (the router then shows its own 404 page)
// Run with: node --experimental-strip-types scripts/static-routes.mjs   (it reads the page titles from content.ts)
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { meta } from "../src/landing/content.ts";

const out = "dist-landing";
const index = readFileSync(join(out, "index.html"), "utf8");
const esc = (s) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

function withMeta(html, { title, description }) {
  return html
    .replace(/<title>[^<]*<\/title>/, `<title>${esc(title)}</title>`)
    .replace(/(<meta name="description" content=")[^"]*(")/, `$1${esc(description)}$2`)
    .replace(/(<meta property="og:title" content=")[^"]*(")/, `$1${esc(title)}$2`)
    .replace(/(<meta property="og:description" content=")[^"]*(")/, `$1${esc(description)}$2`);
}

const routes = ["technicality", "limits", "about"];
for (const route of routes) {
  mkdirSync(join(out, route), { recursive: true });
  writeFileSync(join(out, route, "index.html"), withMeta(index, meta[route]));
}
writeFileSync(join(out, "404.html"), index);
writeFileSync(join(out, "_redirects"), "/*    /index.html   200\n");
console.log(`landing routes written: /, ${routes.map((r) => "/" + r).join(", ")} (+ 404.html, _redirects)`);
