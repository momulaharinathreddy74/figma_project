import { describe, expect, it } from "vitest";
import { noSelection, pick, selectedInOrder, selectPage, togglePage } from "./selection";

const ids = ["a", "b", "c", "d", "e"];
const sel = (...s: string[]) => ({ selected: new Set(s), anchor: null as string | null });

describe("clicking rows", () => {
  it("toggles a row and remembers it as the anchor", () => {
    const one = pick(noSelection(), ids, "b", false);
    expect([...one.selected]).toEqual(["b"]);
    expect(one.anchor).toBe("b");
    const none = pick(one, ids, "b", false);
    expect(none.selected.size).toBe(0);
  });

  it("does not change the selection it was given", () => {
    const before = sel("a");
    pick(before, ids, "b", false);
    expect([...before.selected]).toEqual(["a"]);
  });
});

describe("shift-click range", () => {
  it("adds every row from the anchor to the clicked row, in either direction", () => {
    const down = pick(pick(noSelection(), ids, "b", false), ids, "d", true);
    expect([...down.selected].sort()).toEqual(["b", "c", "d"]);
    expect(down.anchor).toBe("d");
    const up = pick(pick(noSelection(), ids, "d", false), ids, "b", true);
    expect([...up.selected].sort()).toEqual(["b", "c", "d"]);
  });

  it("keeps what was selected before and only adds", () => {
    const start = { selected: new Set(["a"]), anchor: "c" as string | null };
    expect([...pick(start, ids, "e", true).selected].sort()).toEqual(["a", "c", "d", "e"]);
  });

  it("falls back to a plain toggle when there is no anchor on the page", () => {
    expect([...pick(noSelection(), ids, "c", true).selected]).toEqual(["c"]);
    const stale = { selected: new Set<string>(), anchor: "gone" as string | null };       // anchor from another page
    expect([...pick(stale, ids, "c", true).selected]).toEqual(["c"]);
  });
});

describe("select the page", () => {
  it("Ctrl+A adds every row of the page and keeps the rest", () => {
    const out = selectPage(sel("x"), ids);
    expect([...out.selected].sort()).toEqual(["a", "b", "c", "d", "e", "x"]);
  });

  it("the header checkbox selects the page, then clears it", () => {
    const all = togglePage(sel("b"), ids);
    expect(ids.every(id => all.selected.has(id))).toBe(true);
    const none = togglePage(all, ids);
    expect(none.selected.size).toBe(0);
    expect(togglePage(sel(), []).selected.size).toBe(0);                                // an empty page does nothing
  });

  it("the header checkbox leaves rows of other pages alone", () => {
    const out = togglePage({ selected: new Set(["a", "b", "c", "d", "e", "other-page"]), anchor: null }, ids);
    expect([...out.selected]).toEqual(["other-page"]);
  });
});

describe("selected designs in list order", () => {
  it("returns the ticked designs in the order of the list, not the order they were ticked", () => {
    const designs = ids.map(id => ({ id }));
    expect(selectedInOrder(designs, new Set(["d", "a", "c"]))).toEqual(["a", "c", "d"]);
    expect(selectedInOrder(designs, new Set())).toEqual([]);
  });
});
