// Row selection on the Designs tab. `ids` is always the rows of the current page, in order.
export interface Selection {
  selected: Set<string>;
  anchor: string | null; // the last row clicked: where a shift-click range starts
}

export const noSelection = (): Selection => ({ selected: new Set(), anchor: null });

// Click on a row: toggles it. Shift-click: adds every row between the anchor and this one (when both are on the page).
export function pick(sel: Selection, ids: string[], id: string, shift: boolean): Selection {
  const selected = new Set(sel.selected);
  const a = sel.anchor === null ? -1 : ids.indexOf(sel.anchor);
  const b = ids.indexOf(id);
  if (shift && a >= 0 && b >= 0) {
    for (let i = Math.min(a, b); i <= Math.max(a, b); i++) selected.add(ids[i]);
  } else if (!selected.delete(id)) {
    selected.add(id);
  }
  return { selected, anchor: id };
}

// Header checkbox: select every row of the page, or, when they all are selected, none of them.
export function togglePage(sel: Selection, ids: string[]): Selection {
  const selected = new Set(sel.selected);
  const all = ids.length > 0 && ids.every(id => selected.has(id));
  ids.forEach(id => (all ? selected.delete(id) : selected.add(id)));
  return { selected, anchor: sel.anchor };
}

// Ctrl+A: every row of the page is added.
export function selectPage(sel: Selection, ids: string[]): Selection {
  const selected = new Set(sel.selected);
  ids.forEach(id => selected.add(id));
  return { selected, anchor: sel.anchor };
}

// The selected designs in list order (bulk actions run in this order).
export const selectedInOrder = (designs: { id: string }[], selected: Set<string>): string[] =>
  designs.map(d => d.id).filter(id => selected.has(id));
