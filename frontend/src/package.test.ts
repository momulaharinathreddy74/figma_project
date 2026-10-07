import { describe, expect, it } from "vitest";
import examples from "../../backend/fixtures/package_payloads.json";
import { filterDesigns, normalizeRow, normalizeRows } from "./designs";
import { emptyPk, planBody, zipBody, type PkValues, type Shared } from "./package";
import { selectedInOrder } from "./selection";
import type { PlanEntry, RawDesignRow } from "./types";

// The backend suite posts these same bodies to the real app (test_api.py), so a builder that matches them is a builder
// the backend's schema accepts.
interface Case {
  name: string;
  api_rows: RawDesignRow[];
  ticked: (string | number)[];
  typed: Record<string, Partial<PkValues>>;
  shared_state: Shared;
  failed: Record<string, string>;
  plan: unknown;
  plan_response: { design_id: string; slide_id: string; slide_name: string }[];
  zip: unknown;
}
const cases = examples.cases as unknown as Case[];

// What the app holds after the list has loaded and rows are ticked, built the way App.tsx builds it.
function appState(c: Case) {
  const rows = normalizeRows(c.api_rows);
  const selected = new Set(rows.filter((_, i) => c.ticked.includes(c.api_rows[i].id)).map(r => r.id));
  const ids = selectedInOrder(rows, selected);
  const names = Object.fromEntries(rows.filter(r => selected.has(r.id)).map(r => [r.id, r.name]));
  const pk = Object.fromEntries(Object.entries(c.typed).map(([id, v]) => [id, { ...emptyPk(), ...v }]));
  const plan = Object.fromEntries(c.plan_response.map(e => [e.design_id, e as unknown as PlanEntry]));
  return { rows, ids, names, pk, plan };
}

describe.each(cases)("payloads: $name", c => {
  it("POST /package/plan body is the shared example", () => {
    const s = appState(c);
    expect(planBody(s.ids, s.names, s.pk, c.shared_state)).toEqual(c.plan);
  });

  it("POST /package/zip body is the shared example", () => {
    const s = appState(c);
    expect(zipBody(s.ids, s.plan, s.pk, c.shared_state, c.failed)).toEqual(c.zip);
  });

  it("survives the trip through JSON, as it is sent", () => {
    const s = appState(c);
    const plan = planBody(s.ids, s.names, s.pk, c.shared_state);
    expect(JSON.parse(JSON.stringify(plan))).toEqual(plan);
  });
});

// The schema's rules, stated once: design_id is a string; no field is ever null or an empty string.
function walk(value: unknown, path: string, visit: (v: unknown, path: string) => void) {
  visit(value, path);
  if (Array.isArray(value)) value.forEach((v, i) => walk(v, `${path}[${i}]`, visit));
  else if (value && typeof value === "object") Object.entries(value).forEach(([k, v]) => walk(v, `${path}.${k}`, visit));
}

describe("what is sent", () => {
  it("always has a string design_id, and never a null or an empty string", () => {
    for (const c of cases) {
      const s = appState(c);
      for (const body of [planBody(s.ids, s.names, s.pk, c.shared_state), zipBody(s.ids, s.plan, s.pk, c.shared_state, c.failed)]) {
        walk(body, "body", (v, path) => {
          expect(v, `${c.name}: ${path}`).not.toBeNull();
          expect(v, `${c.name}: ${path}`).not.toBe("");
          if (path.endsWith(".design_id")) expect(typeof v, `${c.name}: ${path}`).toBe("string");
        });
      }
    }
  });

  it("makes design_id a string even if a number reaches the builder", () => {
    const body = planBody([52, 51] as unknown as string[], {}, {}, { subject_area: "", topic: "" });
    expect(body.entries.map(e => e.design_id)).toEqual(["52", "51"]);
    expect(zipBody([52] as unknown as string[], {}, {}, { subject_area: "", topic: "" }, { "52": "failed" }).entries[0].design_id).toBe("52");
  });

  it("leaves out blanks and trims what was typed", () => {
    const pk = { "1": { ...emptyPk(), slide_name: "  ", slide_id: " ab12c ", topic: "web " } };
    const body = planBody(["1"], { "1": null }, pk, { subject_area: "  ", topic: " t " });
    expect(body).toEqual({ entries: [{ design_id: "1", slide_id: "ab12c", topic: "web" }], shared: { topic: "t" } });
  });
});

describe("ids from the API", () => {
  const raw: RawDesignRow[] = [
    { id: 52, name: "Sample dashboard A", figma_node_id: "1100:2000", created_at: "2026-10-01T10:00:00+00:00" },
    { id: "d68a3f89-8d74-4ec5-85db-2bfe35d115e8", name: null, figma_node_id: null, created_at: "2026-10-01T09:00:00+00:00" },
  ];

  it("become strings as the response comes in, whatever the table's id type is", () => {
    const rows = normalizeRows(raw);
    expect(rows.map(r => r.id)).toEqual(["52", "d68a3f89-8d74-4ec5-85db-2bfe35d115e8"]);
    expect(rows.every(r => typeof r.id === "string")).toBe(true);
    expect(rows[0]).toMatchObject({ name: "Sample dashboard A", figma_node_id: "1100:2000" });   // nothing else changes
  });

  it("keep search working: an integer id has no toLowerCase, a string id does", () => {
    const rows = normalizeRows(raw);
    expect(filterDesigns(rows, "52").map(r => r.name)).toEqual(["Sample dashboard A"]);
    expect(filterDesigns(rows, "d68a3f89")).toHaveLength(1);
  });

  it("are converted for a single row too (GET /designs/{id}, POST /designs)", () => {
    expect(normalizeRow({ id: 7, name: "x" }).id).toBe("7");
  });
});
