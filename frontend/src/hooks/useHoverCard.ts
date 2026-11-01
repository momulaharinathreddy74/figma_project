import { useEffect, useRef, useState } from "react";
import type { ComponentInfo } from "../types";

// The hover logic shared by the Source boxes and the Generated tiles: which item has its popover open, with a short delay
// before opening and before closing so the pointer can travel from the item into the popover. `at` is whatever the item
// needs to place its popover. Answers fetched for an item are kept in `cache` until `resetKey` changes.
export function useHoverCard<A = undefined>(resetKey: unknown) {
  const [hover, setHover] = useState<{ id: string; at: A } | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const cache = useRef(new Map<string, ComponentInfo>());
  const clear = () => window.clearTimeout(timer.current);
  const later = (next: { id: string; at: A } | null, ms: number) => { clear(); timer.current = window.setTimeout(() => setHover(next), ms); };

  useEffect(() => clear, []);
  useEffect(() => { setHover(null); cache.current.clear(); }, [resetKey]);
  useEffect(() => {
    if (!hover) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setHover(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hover]);

  return {
    hover,
    cache: cache.current,
    show: (id: string, at: A) => later({ id, at }, 150),
    showNow: (id: string, at: A) => { clear(); setHover({ id, at }); },
    hide: () => later(null, 250),
    keep: clear,
  };
}
