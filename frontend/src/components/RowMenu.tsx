import { MoreHorizontal } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export interface MenuItem {
  id: string;
  label: string;
  onSelect: () => void;
  disabled?: boolean;
  danger?: boolean; // a destructive action: drawn in red, after a separator
}

const stop = (e: React.SyntheticEvent) => e.stopPropagation();

// The "..." menu of a row. A floating layer: it is drawn in a portal so the table cannot clip it, opens with Enter, Space
// or a click, moves with the arrow keys, and closes on Escape (focus goes back to the button), on a click outside, and on
// scroll or resize.
export function RowMenu({ label, items, disabled = false }: { label: string; items: MenuItem[]; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  const close = useCallback((returnFocus = true) => {
    setOpen(false);
    if (returnFocus) trigger.current?.focus();
  }, []);

  // Place the menu under the button, right edges aligned, or above it when there is no room below.
  useLayoutEffect(() => {
    if (!open || !trigger.current || !menu.current) return;
    const t = trigger.current.getBoundingClientRect();
    const m = menu.current.getBoundingClientRect();
    const below = window.innerHeight - t.bottom >= m.height + 12;
    setPos({ left: Math.max(8, Math.min(t.right - m.width, window.innerWidth - m.width - 8)), top: below ? t.bottom + 4 : Math.max(8, t.top - m.height - 4) });
  }, [open]);

  // Once it is placed (a hidden element cannot take focus), the first item gets the focus.
  useEffect(() => {
    if (open && pos) menu.current?.querySelector<HTMLElement>('[role="menuitem"]:not(:disabled)')?.focus({ preventScroll: true });
  }, [open, pos]);

  useEffect(() => {
    if (!open) return;
    // capture phase: Escape closes this layer and goes no further (the screen's own Escape handler never sees it)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    };
    const onDown = (e: PointerEvent) => {
      const el = e.target as Node;
      if (!menu.current?.contains(el) && !trigger.current?.contains(el)) close(false);
    };
    const onMove = () => close(false);
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("resize", onMove);
      window.removeEventListener("scroll", onMove, true);
    };
  }, [open, close]);

  const onMenuKey = (e: React.KeyboardEvent) => {
    e.stopPropagation();
    const els = [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)') ?? [])];
    const i = els.indexOf(document.activeElement as HTMLElement);
    const go = (n: number) => { e.preventDefault(); els[(n + els.length) % els.length]?.focus(); };
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(els.length - 1);
    else if (e.key === "Tab") close(false);
  };

  return (
    <span className="rowmenu" onClick={stop} onDoubleClick={stop} onMouseDown={stop}>
      <button ref={trigger} type="button" className="icon-btn" aria-label={label} aria-haspopup="menu" aria-expanded={open}
        disabled={disabled} onClick={() => { setPos(null); setOpen(o => !o); }}>
        <MoreHorizontal size={18} aria-hidden="true" />
      </button>
      {open && createPortal(
        <div ref={menu} className="menu" role="menu" aria-label={label} style={pos ? { left: pos.left, top: pos.top } : { left: 0, top: 0, visibility: "hidden" }}
          onKeyDown={onMenuKey} onClick={stop} onDoubleClick={stop} onMouseDown={stop}>
          {items.map((it, i) => (
            <span key={it.id} style={{ display: "contents" }}>
              {it.danger && i > 0 && !items[i - 1].danger && <div className="menu-sep" role="separator" />}
              <button type="button" role="menuitem" className={`menu-item${it.danger ? " danger" : ""}`} disabled={it.disabled}
                onClick={() => { close(); it.onSelect(); }}>
                {it.label}
              </button>
            </span>
          ))}
        </div>,
        document.body,
      )}
    </span>
  );
}
