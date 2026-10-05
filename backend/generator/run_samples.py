"""Run the generator over the saved design responses in backend/samples/.

    python -m generator.run_samples            # all designs found in samples/
    python -m generator.run_samples 36 44      # only these

Classifier output is read from samples/classify/designs_{id}_classify.json when it exists;
otherwise the classifier runs ONCE (calls Jev) and the result is saved there for reuse.
Outputs go to samples/out/: designs_{id}_page.json, designs_{id}_overlay.png, summary.json.
"""
import glob
import json
import os
import re
import sys
from collections import Counter

from .build_page import build_page
from .grid import components_from_result
from .mapping import map_components

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SAMPLES = os.path.join(BACKEND, "samples")
CLS_DIR = os.path.join(SAMPLES, "classify")
OUT_DIR = os.path.join(SAMPLES, "out")


def find_samples(ids=None):
    found = {}
    for p in sorted(glob.glob(os.path.join(SAMPLES, "designs_*_*.json"))):
        m = re.match(r"designs_(\d+)_", os.path.basename(p))
        if m and (not ids or m.group(1) in ids):
            found[m.group(1)] = p
    return found


def classify_cached(design_id, raw):
    path = os.path.join(CLS_DIR, f"designs_{design_id}_classify.json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8")), False
    sys.path.insert(0, BACKEND)
    from classifier import classify_design
    from normalizer import normalize_figma_document
    normalized = normalize_figma_document(raw, max_depth=8)
    res = classify_design(normalized, raw_document=raw)
    saved = {"design_id": design_id, "classifications": res["widgets"],
             "parts": res["parts"], "skeleton": res["skeleton"]}
    os.makedirs(CLS_DIR, exist_ok=True)
    json.dump(saved, open(path, "w", encoding="utf-8"), indent=1)
    return saved, True


def _walk(n, f):
    f(n)
    for c in n.get("children") or []:
        _walk(c, f)


def render_overlay(page, comps, page_box, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.patches as P
    import matplotlib.pyplot as plt
    from .validate_page import flow_positions
    _, _, pos = flow_positions(page["tiles"])
    wmap = {w["widgetId"]: w for w in page["widgets"]}
    W, H = page_box.w, page_box.h
    fig, axes = plt.subplots(1, 2, figsize=(18, 18 * H / W / 2 + 1.2))
    cw, rh = W / 12, H / 12
    for a in axes:
        a.set_xlim(0, W); a.set_ylim(H, 0); a.set_aspect("equal"); a.set_xticks([]); a.set_yticks([])
    a = axes[0]
    a.set_title("component boxes (from splitter) + labels", fontsize=10)
    for c in comps:
        b = c["box"]
        a.add_patch(P.Rectangle((b.x - page_box.x, b.y - page_box.y), b.w, b.h, fc="#4f8fe8", alpha=.3, ec="#123", lw=1))
        a.text(b.x - page_box.x + b.w / 2, b.y - page_box.y + b.h / 2, f"{c['label']}\n{c['name'][:18]}",
               ha="center", va="center", fontsize=6)
    a = axes[1]
    a.set_title(f"generated tiles on 12x12 grid: {title}", fontsize=10)
    for x in range(13):
        a.plot([x * cw] * 2, [0, H], color="#ccc", lw=.5, zorder=0)
    for y in range(13):
        a.plot([0, W], [y * rh] * 2, color="#ccc", lw=.5, zorder=0)
    for t, (r, c) in zip(page["tiles"], pos):
        kinds = "+".join(wmap[i]["type"] for i in t["widgetIds"])
        a.add_patch(P.Rectangle((c * cw + 3, r * rh + 3), t["cols"] * cw - 6, t["rows"] * rh - 6,
                                fc="#f4b942", alpha=.45, ec="#333", lw=1.2))
        a.text((c + t["cols"] / 2) * cw, (r + t["rows"] / 2) * rh, f"{kinds}\n{t['cols']}x{t['rows']}",
               ha="center", va="center", fontsize=7, weight="bold")
    fig.savefig(path, dpi=80, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def analyse(page, comps, raw):
    """Facts a human needs to judge the output (no judgement baked in)."""
    by_id = {}
    _walk(raw, lambda n: by_id.__setitem__(n.get("id"), n))
    rows = []
    for c in comps:
        texts = []
        _walk(by_id.get(c["id"]) or {},
              lambda n: texts.append(n) if n.get("type") == "TEXT" and (n.get("characters") or "").strip() else None)
        b = c["box"]
        rows.append({"id": c["id"], "name": c["name"], "label": c["label"], "family": c["family"],
                     "confidence": round(c["confidence"] or 0, 2), "needs_review": c["needs_review"],
                     "box": [round(b.x), round(b.y), round(b.w), round(b.h)], "raw_text_nodes": len(texts)})
    wmap = {w["widgetId"]: w for w in page["widgets"]}
    tiles = []
    for t in page["tiles"]:
        for wid in t["widgetIds"]:
            w = wmap[wid]
            n_items = sum(len(g.get("items", [])) for g in (w.get("annotations") or {}).get("groups", []))
            tiles.append({"cols": t["cols"], "rows": t["rows"], "type": w["type"],
                          "annotation_items": n_items, "stack": bool(t.get("isHorizontalStack"))})
    return rows, tiles


def main(argv):
    ids = set(argv[1:]) or None
    os.makedirs(OUT_DIR, exist_ok=True)
    summary = {}
    for did, path in find_samples(ids).items():
        env = json.load(open(path, encoding="utf-8"))
        raw = env["data"]["design_json"]
        result_in, ran = classify_cached(did, raw)
        result = {"widgets": result_in["classifications"], "parts": result_in.get("parts", []),
                  "skeleton": result_in.get("skeleton", [])}
        page, report = build_page(result, raw, slide_id=f"D{int(did):04d}"[:5], title=env["data"].get("name"))
        comps, page_box, missing = components_from_result(result, raw)
        comps, _ = map_components(comps)
        json.dump(page, open(os.path.join(OUT_DIR, f"designs_{did}_page.json"), "w", encoding="utf-8"), indent=2)
        render_overlay(page, comps, page_box, os.path.join(OUT_DIR, f"designs_{did}_overlay.png"),
                       f"design {did}")
        rows, tiles = analyse(page, comps, raw)
        summary[did] = {"classified_now": ran, "page_box": [page_box.w, page_box.h], "report": report,
                        "types": dict(Counter(w["type"] for w in page["widgets"])),
                        "labels": dict(Counter(c["label"] for c in comps)),
                        "components": rows, "tiles": tiles,
                        "n_parts": len(result["parts"]), "missing_boxes": missing}
        json.dump({"design_id": did, "needs_review": report["needs_review"],
                   "unverified_templates": report["unverified_templates"], **report},
                  open(os.path.join(OUT_DIR, f"designs_{did}_report.json"), "w", encoding="utf-8"), indent=2)
        print(f"design {did}: {len(page['widgets'])} widgets, {len(page['tiles'])} tiles, "
              f"validation errors {len(report['validation_errors'])}, classified now: {ran}\n"
              f"   needs_review {len(report['needs_review'])} | unverified {report['unverified_templates']} | "
              f"invisible text {sum(v['count'] for v in report['light_text_without_dark_surface'].values())}, "
              f"low contrast {sum(v['count'] for v in report['low_contrast_text'].values())} | "
              f"parts placed {len(report['parts_placed'])}, not placed {len(report['parts_not_placed'])}")
    json.dump(summary, open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main(sys.argv)
