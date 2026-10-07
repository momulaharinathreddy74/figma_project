import { describe, expect, it } from "vitest";
import { addErrors, checkJson, isNodeId, normalizeNodeId, SAMPLE_DESIGN, withSample } from "./addDesign";

describe("node id check", () => {
  it("accepts plain ids", () => {
    for (const id of ["1:2", "1234:5678", "0:1", " 1:600 "]) expect(isNodeId(id), id).toBe(true);
  });

  it("accepts instance ids such as I1:2;3:4", () => {
    for (const id of ["I1:2;3:4", "I5666:180910;1:10515", "I1:2;3:4;5:6"]) expect(isNodeId(id), id).toBe(true);
  });

  it("accepts the dashed form from Figma URLs and saves it with colons", () => {
    expect(isNodeId("1234-5678")).toBe(true);
    expect(normalizeNodeId("1234-5678")).toBe("1234:5678");
    expect(normalizeNodeId(" I1-2;3-4 ")).toBe("I1:2;3:4");
  });

  it("rejects what is not a node id", () => {
    for (const id of ["", "  ", "abc", "1", "1:", ":2", "1:2:3", "I", "I1:2;", "1:2;", "x1:2", "1 : 2", "1:2;;3:4", "-1:2"]) {
      expect(isNodeId(id), JSON.stringify(id)).toBe(false);
    }
  });
});

describe("JSON check", () => {
  it("asks for JSON when empty", () => {
    expect(checkJson("  ").kind).toBe("empty");
  });

  it("counts the nodes of a valid design", () => {
    const c = checkJson(JSON.stringify({ id: "1:1", children: [{ id: "2:1" }, { id: "2:2", children: [{ id: "3:1" }] }] }));
    expect(c.kind).toBe("ok");
    expect(c.text).toMatch(/Valid JSON · [\d.]+ KB · 4 nodes/);
  });

  it("warns, but does not refuse, when there is no children list", () => {
    expect(checkJson('{"id":"1:1"}').kind).toBe("warn");
  });

  it("refuses JSON that is not an object, which POST /designs would only answer with a 422", () => {
    for (const text of ["[1,2]", "[]", "5", '"text"', "null", "true"]) {
      const c = checkJson(text);
      expect(c.kind, text).toBe("error");
      expect(c.text).toMatch(/must be a JSON object/);
    }
  });

  it("reports a syntax error", () => {
    const c = checkJson('{"id": "1:1", "children": [');
    expect(c.kind).toBe("error");
    expect(c.text).toMatch(/^Invalid JSON/);
  });
});

describe("the form as a whole", () => {
  const good = { name: "Sales", nodeId: "I1:2;3:4", json: '{"id":"1:1","children":[]}' };

  it("has no errors for a name, an instance node id and a design", () => {
    expect(addErrors(good)).toEqual({});
  });

  it("names each problem", () => {
    expect(addErrors({ name: " ", nodeId: "nope", json: "" })).toEqual({
      name: "Enter a design name.", nodeId: expect.stringContaining("1234:5678"), json: "Paste the design JSON." });
    expect(addErrors({ ...good, json: "{" }).json).toMatch(/^Invalid JSON/);
    expect(addErrors({ ...good, json: '{"id":"1:1"}' })).toEqual({});                    // no children is only a warning
  });
});

describe("the sample design", () => {
  it("is shaped like the plugin export: id, type, absoluteBoundingBox, fills, children", () => {
    const root = SAMPLE_DESIGN as Record<string, unknown>;
    for (const key of ["id", "name", "type", "absoluteBoundingBox", "fills", "children"]) expect(root, key).toHaveProperty(key);
    const first = (root.children as Record<string, unknown>[])[0];
    for (const key of ["id", "type", "absoluteBoundingBox", "fills"]) expect(first, key).toHaveProperty(key);
  });

  it("fills an empty form with a name, a valid node id and valid JSON, and keeps what was typed", () => {
    const d = withSample({ name: "", nodeId: "", json: "" });
    expect(addErrors(d)).toEqual({});
    expect(checkJson(d.json).kind).toBe("ok");
    expect(withSample({ name: "Mine", nodeId: "9:9", json: "" })).toMatchObject({ name: "Mine", nodeId: "9:9" });
  });
});
