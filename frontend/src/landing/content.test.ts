import { describe, expect, it } from "vitest";
import * as c from "./content";

// The landing pages are public. These checks keep the rules for their content from drifting: no placeholders, no
// invented numbers, no secrets, and only the facts that were traced to the repository.
const everything = JSON.stringify(c);

describe("landing content", () => {
  it("has no placeholders, no company wording and no retired claims", () => {
    expect(everything).not.toMatch(/\[PLACEHOLDER|sample value|Screenshot slot|Lovable/); // the marker, not the word "placeholders"
    expect(everything).not.toMatch(/~?\s?90\s?%\s+(complete|of exercise)/i);
    expect(everything).not.toMatch(/\bcompany\b/i);
  });

  it("names the four routes and sends “Runs locally” to the run steps", () => {
    expect(c.nav.map(n => n.to)).toEqual(["/", "/technicality", "/limits", "/about"]);
    expect(c.APP_URL).toBe("/about#run");
    expect(c.site.openApp).toBe("Runs locally");
  });

  it("lists the 22 classifier labels once each, and the three structures", () => {
    expect(c.technicality.labels).toHaveLength(22);
    expect(new Set(c.technicality.labels).size).toBe(22);
    expect(c.technicality.structures.map(s => s.name)).toEqual(["single_widget", "layout_container", "widget_part"]);
  });

  it("shows only the names of the settings, never a value", () => {
    expect(c.technicality.env.map(e => e.name)).toEqual(["SUPABASE_URL", "SUPABASE_KEY", "JEV_API_KEY", "FIGMA_TOKEN"]);
    expect(everything).not.toMatch(/figd_|sb_publishable|eyJ[A-Za-z0-9]{10,}|supabase\.co|github\.com/);
    for (const step of c.about.runSteps) expect(step.code).not.toMatch(/=\S/); // KEY= with nothing after it
  });

  it("has the eight pipeline steps, in order, including regroup and the ML model", () => {
    expect(c.pipeline.map(s => s.n)).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
    expect(c.pipeline.map(s => s.name)).toEqual(expect.arrayContaining(["Regroup", "Jev classifier", "ML model", "Generator"]));
    expect(new Set(c.pipeline.map(s => s.illus)).size).toBe(8);
  });

  it("shows the measured results that were supplied, and lists everything else as not measured yet", () => {
    expect(c.measured.items.map(m => m.id)).toEqual(["rest", "chart-audit", "ml-recall"]);
    const text = JSON.stringify(c.measured.items);
    for (const fact of ["22,184", "7,641", "72 saved designs", "30 live frames", "53 of 69", "25 designs", "6 October 2026", "re-run"]) {
      expect(text).toContain(fact);
    }
    expect(c.measured.notMeasured.length).toBeGreaterThanOrEqual(5);
  });

  it("labels the model's recall as held-out recall and says where it comes from", () => {
    const ml = c.measured.items.find(m => m.id === "ml-recall")!;
    expect(ml.name).toBe("Model recall on held-out kits");
    expect(ml.detail.join(" ")).toContain("171 of 230");
    expect(ml.note).toContain("ml.walk evaluate");
  });

  it("lists the eight known limits and the team by name only", () => {
    expect(c.limits.items).toHaveLength(8);
    expect(c.about.team).toEqual(["Kaki Maneesh", "Momula Harinath Reddy", "Rameneni Manikanta"]);
  });
});
