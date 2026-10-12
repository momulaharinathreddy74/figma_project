export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
export const fmtMs = (ms: number) => `${ms.toLocaleString("en-US")} ms`;
export const shortId = (id: string, n = 8) => (id.length > n ? id.slice(0, n) + "…" : id);
export const clock = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

// Displayed JSON is cut here (a design tree can be megabytes); Copy and Download always use the full text.
export const MAX_SHOW = 150000;
export const pretty = (value: unknown) => JSON.stringify(value, null, 2) ?? "";   // undefined (a missing field) is empty text, not a crash
export function capped(text: string, max = MAX_SHOW) {
  return text.length > max ? { shown: text.slice(0, max), truncated: true } : { shown: text, truncated: false };
}
export const kb = (chars: number) => Math.round(chars / 1024).toLocaleString("en-US") + " KB";

// Nodes in a normalized design tree (every object, following `children`).
export function countNodes(tree: unknown): number {
  let n = 0;
  const stack: unknown[] = [tree];
  while (stack.length) {
    const node = stack.pop();
    if (!node || typeof node !== "object") continue;
    n++;
    const children = (node as { children?: unknown }).children;
    if (Array.isArray(children)) stack.push(...children);
  }
  return n;
}

// "cached" / "fresh" / "fresh (cache outdated)" / "ml" / "labels" as words; a " + ml" suffix means Jev picked
// the components (cached or fresh) and the trained model labelled them.
const jevWords = (c: string) =>
  c === "cached" ? "cached result"
  : c === "fresh" ? "classifier ran"
  : `classifier ran (${c.replace(/^fresh \(|\)$/g, "")})`;
export const classifierWords = (c: string) =>
  c === "ml" ? "ML model ran"
  : c === "labels" ? "stored labels used"
  : c.endsWith(" + ml") ? `${jevWords(c.slice(0, -5))}, labels from the ML model`
  : jevWords(c);

// Page numbers with ellipses: first, last, and the neighbours of the current page.
export type PageItem = { ellipsis: true } | { page: number };
export function pageItems(current: number, pages: number): PageItem[] {
  const want = new Set([1, pages, current - 1, current, current + 1]);
  if (current <= 3) [2, 3, 4].forEach(n => want.add(n));
  if (current >= pages - 2) [pages - 3, pages - 2, pages - 1].forEach(n => want.add(n));
  const nums = [...want].filter(n => n >= 1 && n <= pages).sort((a, b) => a - b);
  const items: PageItem[] = [];
  nums.forEach((n, i) => {
    if (i && n - nums[i - 1] === 2) items.push({ page: n - 1 });
    else if (i && n - nums[i - 1] > 2) items.push({ ellipsis: true });
    items.push({ page: n });
  });
  return items;
}

export function saveFile(text: string, filename: string, type = "application/json") {
  saveBlob(new Blob([text], { type }), filename);
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function copyText(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } finally { ta.remove(); }
  }
}

export const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "page";

// "A, B, C and 2 more" for messages that name designs.
export function nameList(names: string[], shown = 3): string {
  return names.slice(0, shown).join(", ") + (names.length > shown ? ` and ${names.length - shown} more` : "");
}
