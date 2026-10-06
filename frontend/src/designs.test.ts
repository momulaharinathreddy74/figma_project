import { describe, expect, it } from "vitest";
import { filterDesigns, matchesQuery, paginate } from "./designs";
import type { DesignRow } from "./types";

const row = (id: string, name: string | null, node: string | null): DesignRow => ({ id, name, figma_node_id: node, created_at: "2026-01-01T00:00:00Z" });
const designs = [
  row("6afba896-faa4-5d8c-9337-f7b512590d47", "Sample dashboard A", "1100:2000"),
  row("c5eff76b-9de3-5e1e-95e5-bb3c40dc6d9f", "Weekly metrics A", "1237:2919"),
  row("00000000-0000-4000-8000-000000000003", null, null),
];

describe("search filtering", () => {
  it("matches the name, ignoring case and blanks around the query", () => {
    expect(filterDesigns(designs, "  WEEKLY ").map(d => d.name)).toEqual(["Weekly metrics A"]);
    expect(filterDesigns(designs, "dashboard")).toHaveLength(1);
  });

  it("matches the node id", () => {
    expect(filterDesigns(designs, "1237:2919").map(d => d.id)).toEqual(["c5eff76b-9de3-5e1e-95e5-bb3c40dc6d9f"]);
    expect(filterDesigns(designs, "2919")).toHaveLength(1);
  });

  it("matches the full design id, including a part of it that is not shown in the list", () => {
    expect(filterDesigns(designs, "6afba896-faa4-5d8c-9337-f7b512590d47")).toHaveLength(1);
    expect(filterDesigns(designs, "f7b512590d47")).toHaveLength(1);
  });

  it("returns everything for an empty or blank query and nothing for a miss", () => {
    expect(filterDesigns(designs, "")).toHaveLength(3);
    expect(filterDesigns(designs, "   ")).toHaveLength(3);
    expect(filterDesigns(designs, "no-such-design")).toEqual([]);
  });

  it("copes with a design that has no name or node id", () => {
    expect(matchesQuery(designs[2], "000000000003")).toBe(true);
    expect(matchesQuery(designs[2], "null")).toBe(false);
  });
});

describe("pagination", () => {
  const items = Array.from({ length: 45 }, (_, i) => i);
  it("cuts pages and clamps the page number", () => {
    expect(paginate(items, 0, 20)).toMatchObject({ page: 0, pages: 3, rows: items.slice(0, 20) });
    expect(paginate(items, 2, 20).rows).toEqual(items.slice(40));
    expect(paginate(items, 9, 20).page).toBe(2);                 // past the end: the last page
    expect(paginate(items, -3, 20).page).toBe(0);
    expect(paginate([], 0, 20)).toEqual({ rows: [], page: 0, pages: 1 });
  });
});
