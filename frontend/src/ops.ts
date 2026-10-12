// Normalize, Classify and Generate against the real endpoints, with the words each screen shows (all numbers are
// read from the responses; timings are measured here).
import { api, type PackageParams } from "./api";
import { classifierWords, countNodes, plural } from "./format";
import type { ClassifyResponse, GenResult, NormalizeResponse } from "./types";

export type OpName = "normalize" | "classify" | "generate";

export const OP_VERB: Record<OpName, string> = { normalize: "Normalize", classify: "Classify", generate: "Generate" };
export const OP_ING: Record<OpName, string> = { normalize: "Normalizing…", classify: "Classifying…", generate: "Generating…" };

export interface OpOutcome {
  attention: boolean; // generate only: some items need attention
  row: string; // the line under a design in the list
  ws: string; // the message in the workspace
  result?: GenResult; // generate only
  normalized?: NormalizeResponse; // normalize only: what its output drawer shows
  classified?: ClassifyResponse; // classify only
}

export async function runOp(
  id: string, op: OpName, o: { reclassify: boolean; includeChrome: boolean; pkg?: PackageParams },
): Promise<OpOutcome> {
  if (op === "normalize") {
    const { data, ms } = await api.normalize(id);
    const nodes = plural(countNodes(data.normalized_design), "node", "nodes");
    return { attention: false, row: `Normalized · ${nodes} · ${ms} ms`, ws: `Normalized in ${ms} ms. ${nodes} in the normalized tree.`, normalized: data };
  }
  if (op === "classify") {
    const { data, ms } = await api.classify(id, o.reclassify);
    const n = plural(data.classifications.length, "component", "components");
    const how = classifierWords(data.classifier);
    return { attention: false, row: `Classified · ${n} · ${ms} ms · ${how}`, ws: `Classified ${n} in ${ms} ms (${how}).`, classified: data };
  }
  const { data, ms } = await api.generate(id, o);
  const attention = data.flags.counts.attention_items;
  const tiles = plural(data.page.tiles.length, "tile", "tiles");
  return {
    attention: attention > 0,
    row: `Generated · ${tiles} · ${attention} need attention · ${ms} ms`,
    ws: `Generated page.json in ${ms} ms.`,
    result: { data, ms, includeChrome: o.includeChrome },
  };
}

export const failText = (op: OpName, message: string) => `${OP_VERB[op]} didn’t finish. ${message}`;
