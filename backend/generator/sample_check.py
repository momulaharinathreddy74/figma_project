"""Diff the generator against the company sample, and render the tiles over the sample frame.

    python -m generator.sample_check [out.png]

Input is HAND-WRITTEN classifier-style output (labels + pixel boxes measured from
handoff/company/sample_frame.png, shown at 2000x933).  It is NOT real splitter output:
the company gave us no Figma JSON for this frame, so this checks the generator only.
"""
import json
import os
import sys

from .build_page import build_page
from .validate_page import flow_positions

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANY = os.path.join(HERE, "..", "..", "handoff", "company")
SAMPLE_PATH = os.path.join(COMPANY, "sample_page.json")
PAGE_W, PAGE_H = 2000, 933

# (name, label, x0, y0, x1, y1, [texts: (text, x, y, size, bold)])
COMPONENTS = [
    ("Title", "header", 45, 22, 430, 58, [("E-commerce Revenue by Category", 55, 28, 16, True)]),
    ("Opportunities", "promo_card", 843, 16, 1322, 234,
     [("Opportunities to Grow Revenue", 920, 48, 14, True),
      ("12.4% lift via free-shipping threshold (min-order guarantee).", 858, 110, 12, False),
      ("$24.6K revenue from AI recommendations.", 858, 153, 12, False),
      ("$11.3K recovered via abandoned-cart emails.", 858, 175, 12, False),
      ("$9.7K revenue from loyalty rewards.", 858, 196, 12, False)]),
    ("Top Selling Products", "donut_chart", 1355, 38, 1978, 447,
     [("Top Selling Products", 1355, 60, 16, True), ("Smartphones", 1713, 178, 11, True),
      ("Laptops", 1713, 235, 11, True), ("Headphones", 1713, 292, 11, True), ("All Other", 1713, 349, 11, True)]),
    ("Electronics", "ranked_list", 44, 66, 833, 234, [("Electronics", 78, 142, 11, True), ("30.0%", 666, 142, 13, True)]),
    ("Fashion", "ranked_list", 44, 285, 833, 456,
     [("Fashion Web", 78, 326, 11, True), ("Fashion App", 78, 401, 11, True)]),
    ("Brand deals", "promo_card", 843, 285, 1322, 456, [("Exclusive brand deals with better margins.", 858, 362, 12, False)]),
    ("Home", "ranked_list", 44, 518, 833, 690, [("Home Web", 78, 559, 11, True), ("Home App", 78, 634, 11, True)]),
    ("Bundles", "promo_card", 843, 518, 1322, 690,
     [("$4.25 AOV lift via product bundles.", 858, 576, 12, False),
      ("$5.2K savings per month from faster fulfillment.", 858, 598, 12, False)]),
    ("Fashion Top Categories", "donut_chart", 1355, 478, 1978, 885,
     [("Fashion: Top Categories", 1355, 497, 16, True), ("Footwear", 1713, 616, 11, True),
      ("Women's Wear", 1713, 673, 11, True), ("Men's Wear", 1713, 730, 11, True), ("All Other", 1713, 787, 11, True)]),
    ("All Other", "ranked_list", 44, 735, 833, 907, [("All Other", 78, 813, 11, True)]),
    ("Pricing", "promo_card", 843, 735, 1322, 907,
     [("Dynamic pricing and promos for accessories, gift cards, subscriptions.", 858, 753, 12, False)]),
]


def _raw():
    kids = []
    for i, (name, _, x0, y0, x1, y1, texts) in enumerate(COMPONENTS):
        kids.append({"id": str(i), "name": name, "type": "FRAME",
                     "absoluteBoundingBox": {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0},
                     "children": [{"id": f"{i}.{k}", "type": "TEXT", "characters": t,
                                   "absoluteBoundingBox": {"x": x, "y": y, "width": len(t) * size * 0.55, "height": size + 4},
                                   "style": {"fontSize": size, "fontFamily": "Montserrat",
                                             "fontWeight": 700 if b else 400}}
                                  for k, (t, x, y, size, b) in enumerate(texts)]})
    return {"id": "root", "name": "Sample frame", "type": "FRAME",
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": PAGE_W, "height": PAGE_H}, "children": kids}


def generate():
    result = {"widgets": [{"id": str(i), "name": c[0], "label": c[1], "confidence": 0.9, "needs_review": False}
                          for i, c in enumerate(COMPONENTS)], "parts": [], "skeleton": []}
    return build_page(result, _raw(), slide_id="EC001", title="E-commerce Revenue Summary")


def _tiles_with_pos(page):
    _, _, pos = flow_positions(page["tiles"])
    wtype = {w["widgetId"]: w for w in page["widgets"]}
    return [{"row": r, "col": c, "cols": t["cols"], "rows": t["rows"],
             "types": [wtype[i]["type"] for i in t["widgetIds"]]} for t, (r, c) in zip(page["tiles"], pos)]


def diff(mine, sample):
    a, b = _tiles_with_pos(mine), _tiles_with_pos(sample)
    lines = [f"tiles: generated {len(a)} vs sample {len(b)}",
             f"widgets: generated {len(mine['widgets'])} vs sample {len(sample['widgets'])}",
             f"backgroundPaths: generated {len(mine['backgroundPaths'])} vs sample {len(sample['backgroundPaths'])}",
             "", f"{'#':>2}  {'generated (cols x rows @row,col)':<42}{'sample':<42}match"]
    exact = 0
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else None
        y = b[i] if i < len(b) else None
        fx = f"{x['cols']}x{x['rows']} @{x['row']},{x['col']} {'+'.join(x['types'])}" if x else "-"
        fy = f"{y['cols']}x{y['rows']} @{y['row']},{y['col']} {'+'.join(y['types'])}" if y else "-"
        same = bool(x and y and (x['cols'], x['rows'], x['row'], x['col']) == (y['cols'], y['rows'], y['row'], y['col']))
        exact += same
        lines.append(f"{i + 1:>2}  {fx:<42}{fy:<42}{'yes' if same else 'NO'}")
    lines.append(f"\ngeometry matches: {exact}/{len(b)}")
    return lines, a, b


def overlay(tiles_mine, tiles_sample, png, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.image as mpimg
    import matplotlib.patches as P
    import matplotlib.pyplot as plt
    img = mpimg.imread(png)
    H, W = img.shape[:2]
    cw, rh = W / 12, H / 12
    fig, ax = plt.subplots(figsize=(16, 7.5))
    ax.imshow(img)
    for x in range(13):
        ax.plot([x * cw] * 2, [0, H], color="#999", lw=.4)
    for y in range(13):
        ax.plot([0, W], [y * rh] * 2, color="#999", lw=.4)
    for t in tiles_sample:
        ax.add_patch(P.Rectangle((t["col"] * cw + 6, t["row"] * rh + 6), t["cols"] * cw - 12, t["rows"] * rh - 12,
                                 fill=False, ec="#d22", lw=1.6, ls="--"))
    for t in tiles_mine:
        ax.add_patch(P.Rectangle((t["col"] * cw + 12, t["row"] * rh + 12), t["cols"] * cw - 24, t["rows"] * rh - 24,
                                 fc="#2a7fff", alpha=.18, ec="#0a3d99", lw=1.6))
        ax.text((t["col"] + t["cols"] / 2) * cw, (t["row"] + t["rows"] / 2) * rh,
                f"{t['cols']}x{t['rows']}\n{'+'.join(t['types'])}", ha="center", va="center", fontsize=8,
                weight="bold", color="#0a3d99")
    ax.set_title("blue = generated tiles | red dashed = company sample tiles | 12x12 grid", fontsize=11)
    ax.axis("off")
    fig.savefig(out, dpi=110, bbox_inches="tight", facecolor="white")


def require_company_files():
    """Exit with a clear message (not a traceback) when the company sample is not available."""
    missing = [f for f in ("sample_page.json", "sample_frame.png")
               if not os.path.exists(os.path.join(COMPANY, f))]
    if missing:
        raise SystemExit(
            "\n".join([
                "sample_check needs the company sample, which is not part of the repo.",
                f"Missing in {os.path.abspath(COMPANY)}: {', '.join(missing)}",
                "Put the 'handoff/company/' folder (sample_page.json, sample_frame.png) next to the "
                "repo root and run again."]))


def main(argv):
    require_company_files()
    out = argv[1] if len(argv) > 1 else os.path.join(COMPANY, "..", "prototypes", "sample_overlay.png")
    sample = json.load(open(os.path.join(COMPANY, "sample_page.json"), encoding="utf-8"))
    page, report = generate()
    lines, a, b = diff(page, sample)
    print("\n".join(lines))
    print("\nreport:", json.dumps({k: v for k, v in report.items()}, indent=1))
    overlay(a, b, os.path.join(COMPANY, "sample_frame.png"), out)
    print("overlay ->", os.path.abspath(out))


if __name__ == "__main__":
    main(sys.argv)
