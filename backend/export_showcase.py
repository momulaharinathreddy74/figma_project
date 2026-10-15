"""Export one saved design as the landing page's showcase data (frontend/src/landing/showcase.json).

    python export_showcase.py 2 ../frontend/src/landing/showcase.json

What it does: loads the saved design, runs it through the same path as the app's Generate, and writes
  - the generated tiles (position, size, widget type, title) and the classified source components that became them,
  - a drawing of the source frame (rectangles, ellipses, paths and text) taken from the design's saved layer tree.
The classification is taken from the cache only: a design that was never classified is refused, so this never calls Jev.
The raw design JSON is not written anywhere; only the drawing and the tile layout are.

What the saved layer tree does not carry is rebuilt, and the landing page says so:
  - a donut is saved as stacked full circles with no arc angles; its arcs are rebuilt from the legend's percentages,
    pairing each colour with its legend marker;
  - a line is saved as a stroke with no path; it is rebuilt as a polyline through the chart's point markers, or, when the
    chart is saved as one short straight segment per step, as the segments joined end to end (each segment's slope is not
    saved either, so each one is oriented to meet the end of the one before);
  - an area fill is saved as a filled shape with no path; it is rebuilt as the area under that chart's line;
  - a pie is saved like a donut (stacked circles); with no centre label it is rebuilt as a pie.
Fonts, shadows, strokes, corner radii and colours are taken as saved; gradients, images, masks and clipping are not
drawn (the chosen design has none)."""
import json
import math
import os
import re
import sys

DONUT_HOLE = 0.64                    # inner radius / outer radius of a rebuilt donut (the file does not save it)
MARKER_MAX = 12                      # an ellipse up to this size is a legend or chart-point marker


def r1(v):
    return round(float(v), 1)


def hexc(c):
    return "#%02x%02x%02x" % tuple(round(c[k] * 255) for k in "rgb")


def solid(node, key="fills"):
    """The first visible solid paint of a node as (hex, opacity), or None."""
    for p in node.get(key) or []:
        if p.get("visible", True) and p.get("type") == "SOLID":
            return hexc(p["color"]), round(p.get("opacity", 1) * p["color"].get("a", 1), 3)
    return None


def walk(node):
    yield node
    for c in node.get("children") or []:
        yield from walk(c)


# Rough Inter advance widths (em), only to tell a text box that hugs its text from a wider fixed box.
_NARROW = dict.fromkeys("ilj.,:;'|!", 0.26) | dict.fromkeys("tfr ", 0.34) | {"m": 0.86, "w": 0.74, "M": 0.85, "W": 1.0, "I": 0.3}


def est_width(s, size):
    total = 0.0
    for ch in s:
        if ch in _NARROW:
            total += _NARROW[ch]
        elif ch.isdigit():
            total += 0.62
        elif ch.isupper():
            total += 0.68
        else:
            total += 0.56
    return total * size


def wrap(s, size, width):
    lines, cur = [], ""
    for word in s.split(" "):
        trial = (cur + " " + word).strip()
        if cur and est_width(trial, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def trim_title(s, limit=44):
    """A title cut at a word boundary (the pipeline sometimes keeps a whole text run as a tile title)."""
    s = " ".join((s or "").split())
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-/") + "…"


def sector(cx, cy, ro, ri, a0, a1):
    """A ring sector from angle a0 to a1 (degrees, clockwise from 12 o'clock) as an SVG path."""
    def pt(a, r):
        t = math.radians(a - 90)
        return cx + r * math.cos(t), cy + r * math.sin(t)
    (x0, y0), (x1, y1) = pt(a0, ro), pt(a1, ro)
    (x2, y2), (x3, y3) = pt(a1, ri), pt(a0, ri)
    big = 1 if (a1 - a0) > 180 else 0
    if ri <= 0:                                  # a pie slice: the point is the centre
        return f"M{x0:.1f} {y0:.1f}A{ro:.1f} {ro:.1f} 0 {big} 1 {x1:.1f} {y1:.1f}L{cx:.1f} {cy:.1f}Z"
    return (f"M{x0:.1f} {y0:.1f}A{ro:.1f} {ro:.1f} 0 {big} 1 {x1:.1f} {y1:.1f}"
            f"L{x2:.1f} {y2:.1f}A{ri:.1f} {ri:.1f} 0 {big} 0 {x3:.1f} {y3:.1f}Z")


class Drawing:
    def __init__(self, root):
        b = root["absoluteBoundingBox"]
        self.ox, self.oy, self.w, self.h = b["x"], b["y"], b["width"], b["height"]
        self.shapes, self.shadows = [], []
        self.root = root
        self.markers = [m for m in walk(root) if m["type"] == "ELLIPSE" and m["absoluteBoundingBox"]["width"] <= 10]

    def box(self, node):
        b = node["absoluteBoundingBox"]
        return b["x"] - self.ox, b["y"] - self.oy, b["width"], b["height"]

    def shadow_index(self, node):
        for e in node.get("effects") or []:
            if e.get("type") == "DROP_SHADOW" and e.get("visible", True):
                s = {"dx": r1(e["offset"]["x"]), "dy": r1(e["offset"]["y"]), "b": r1(e["radius"] / 2),
                     "c": hexc(e["color"]), "o": round(e["color"].get("a", 1), 3)}
                if s not in self.shadows:
                    self.shadows.append(s)
                return self.shadows.index(s)
        return None

    def rect(self, node, op):
        x, y, w, h = self.box(node)
        if w <= 0 or h <= 0:
            return
        fill, stroke = solid(node), solid(node, "strokes")
        if not fill and not stroke:
            return
        shape = {"t": "r", "x": r1(x), "y": r1(y), "w": r1(w), "h": r1(h)}
        rx = node.get("cornerRadius")
        if isinstance(rx, (int, float)) and rx:
            shape["rx"] = r1(min(rx, w / 2, h / 2))
        if fill:
            shape["f"] = fill[0]
            if fill[1] * op < 1:
                shape["fo"] = round(fill[1] * op, 3)
        if stroke:
            sw = float(node.get("strokeWeight") or 1)
            shape.update(s=stroke[0], sw=r1(sw))          # an inside stroke: inset by half its width
            shape.update(x=r1(x + sw / 2), y=r1(y + sw / 2), w=r1(w - sw), h=r1(h - sw))
            if "rx" in shape:
                shape["rx"] = r1(max(0, shape["rx"] - sw / 2))
        sh = self.shadow_index(node)
        if sh is not None:
            shape["sh"] = sh
        self.shapes.append(shape)

    def ellipse(self, node, op):
        x, y, w, h = self.box(node)
        fill = solid(node)
        if not fill or w <= 0 or h <= 0:
            return
        shape = {"t": "e", "cx": r1(x + w / 2), "cy": r1(y + h / 2), "rx": r1(w / 2), "ry": r1(h / 2), "f": fill[0]}
        if fill[1] * op < 1:
            shape["fo"] = round(fill[1] * op, 3)
        self.shapes.append(shape)

    def text(self, node, op):
        x, y, w, h = self.box(node)
        fill = solid(node)
        s = node.get("characters") or ""
        if not fill or not s.strip():
            return
        size = float(node.get("fontSize") or 12)
        case = node.get("textCase")
        s = s.upper() if case == "UPPER" else s.lower() if case == "LOWER" else s.title() if case == "TITLE" else s
        font = node.get("fontName") or {}
        weight = node.get("fontWeight") or 400
        lh = node.get("lineHeight") or {}
        line = size * lh["value"] / 100 if lh.get("unit") == "PERCENT" else float(lh.get("value") or size * 1.3)
        align = {"CENTER": "middle", "RIGHT": "end"}.get(node.get("textAlignHorizontal"), "start")
        ax = x + (w / 2 if align == "middle" else w if align == "end" else 0)
        shape = {"t": "x", "x": r1(ax), "a": align, "z": r1(size), "wt": weight, "f": fill[0],
                 "fam": font.get("family", "Inter")}
        if fill[1] * op < 1:
            shape["fo"] = round(fill[1] * op, 3)
        ls = node.get("letterSpacing") or {}
        if ls.get("unit") == "PERCENT" and ls.get("value"):
            shape["ls"] = r1(size * ls["value"] / 100)
        if h > 1.7 * line:                                  # wrapped text: one entry per line
            lines = wrap(s, size, w)
            shape["lines"] = lines
            shape["y"] = r1(y + line / 2)
            shape["lh"] = r1(line)
        else:
            shape["s"] = s
            shape["y"] = r1(y + h / 2)
            if abs(est_width(s, size) - w) / max(w, 1) < 0.18:   # the box hugs its text: fit the drawn text to it
                shape["w"] = r1(w)
        self.shapes.append(shape)

    def rule(self, node):
        """A saved straight line (a gridline, a divider)."""
        stroke = solid(node, "strokes")
        if not stroke:
            return
        x, y, w, h = self.box(node)
        shape = {"t": "l", "pts": [[r1(x), r1(y)], [r1(x + w), r1(y + h)]], "s": stroke[0], "sw": r1(node.get("strokeWeight") or 1)}
        if stroke[1] < 1:
            shape["so"] = stroke[1]
        self.shapes.append(shape)

    @staticmethod
    def has_path(node):
        return bool(node.get("fillGeometry") or node.get("strokeGeometry") or node.get("vectorPaths"))

    def area(self, node, series, op):
        """The filled area under the line that spans the same width."""
        x, y, w, h = self.box(node)
        for _, pts in series:
            if abs(pts[0][0] - x) < 3 and abs(pts[-1][0] - (x + w)) < 3:
                top = [f"{a:.1f} {b:.1f}" for a, b in pts]
                d = f"M{pts[0][0]:.1f} {y + h:.1f}L" + "L".join(top) + f"L{pts[-1][0]:.1f} {y + h:.1f}Z"
                fill = solid(node)
                shape = {"t": "p", "d": d, "f": fill[0]}
                if fill[1] * op < 1:
                    shape["fo"] = round(fill[1] * op, 3)
                self.shapes.append(shape)
                return

    def line_vector(self, node, siblings_pool):
        """A saved stroke with no path: a polyline through the chart's point markers (or a straight line)."""
        x, y, w, h = self.box(node)
        stroke = solid(node, "strokes")
        if not stroke:
            return
        pts = []
        for m in siblings_pool:
            mx, my, mw, mh = self.box(m)
            cx, cy = mx + mw / 2, my + mh / 2
            if x - 8 <= cx <= x + w + 8 and y - 8 <= cy <= y + h + 8:
                pts.append((cx, cy))
        pts.sort()
        if len(pts) < 3:
            pts = [(x, y + h / 2), (x + w, y + h / 2)]
        self.shapes.append({"t": "l", "pts": [[r1(a), r1(b)] for a, b in pts], "s": stroke[0],
                            "sw": r1(node.get("strokeWeight") or 2)})

    def centre_label(self, card, cx, cy, ro):
        for t in walk(card):
            if t["type"] == "TEXT" and (t.get("characters") or "").strip():
                x, y, w, h = self.box(t)
                if abs(x + w / 2 - cx) < ro * 0.2 and abs(y + h / 2 - cy) < ro * 0.35:
                    return True
        return False

    def chain(self, segs):
        """Short straight segments (one per step of a line chart) joined end to end into one polyline."""
        segs = sorted(segs, key=lambda k: self.box(k)[0])
        best = None
        for first in (0, 1):                         # does the first segment start at the top of its box or the bottom
            pts, prev, cost = [], None, 0.0
            for k in segs:
                x, y, w, h = self.box(k)
                ends = [(y, y + h), (y + h, y)]      # (left y, right y)
                if prev is None:
                    left, right = ends[first]
                    pts.append((x, left))
                else:
                    left, right = min(ends, key=lambda e: abs(e[0] - prev))
                    cost += abs(left - prev)
                pts.append((x + w, right))
                prev = right
            if best is None or cost < best[0] - 1e-6:
                best = (cost, pts)
        return best[1]

    def donut(self, group, card):
        """Stacked identical ellipses become the legend's ring sectors (None when there is no legend to read)."""
        rows = []
        for frame in walk(card):
            if frame.get("type") not in ("FRAME", "GROUP"):
                continue
            kids = frame.get("children") or []
            marker = [k for k in kids if k["type"] in ("ELLIPSE", "RECTANGLE") and k["absoluteBoundingBox"]["width"] <= MARKER_MAX]
            pct = [t for t in kids if t["type"] == "TEXT" and re.search(r"(\d+(?:\.\d+)?)\s*%", t.get("characters", ""))]
            if len(marker) == 1 and pct and solid(marker[0]):
                value = float(re.search(r"(\d+(?:\.\d+)?)\s*%", pct[0]["characters"]).group(1))
                rows.append((frame["absoluteBoundingBox"]["y"], solid(marker[0])[0], value))
        if len(rows) < 2:
            return False
        rows.sort()
        total = sum(v for _, _, v in rows)
        x, y, w, h = self.box(group[0])
        cx, cy, ro = x + w / 2, y + h / 2, w / 2
        hole = DONUT_HOLE if self.centre_label(card, cx, cy, ro) else 0.0     # a label in the middle means a ring
        angle = 0.0
        for _, color, value in rows:
            sweep = 360.0 * value / total
            self.shapes.append({"t": "p", "d": sector(cx, cy, ro, ro * hole, angle, angle + sweep), "f": color})
            angle += sweep
        return True

    def draw(self, node, op=1.0, card=None):
        if node.get("visible") is False:
            return
        op *= node.get("opacity", 1) if node.get("opacity") is not None else 1
        kind = node["type"]
        kids = node.get("children") or []
        if kind in ("FRAME", "GROUP", "COMPONENT", "INSTANCE", "SECTION"):
            self.rect(node, op)
            b = node["absoluteBoundingBox"]
            card = node if kind == "FRAME" and b["width"] > 300 and b["height"] > 150 else card   # the chart card, for its legend
        elif kind == "RECTANGLE":
            self.rect(node, op)
        elif kind == "TEXT":
            self.text(node, op)
        elif kind == "LINE":
            self.rule(node)
        if kind not in ("FRAME", "GROUP", "COMPONENT", "INSTANCE", "SECTION"):
            if kind == "ELLIPSE":
                self.ellipse(node, op)
            return
        # children in paint order; identical stacked ellipses are one rebuilt donut, vectors without a path one line
        big = [k for k in kids if k["type"] == "ELLIPSE" and k["absoluteBoundingBox"]["width"] > 60]
        stacked = len(big) >= 3 and all(self.box(k) == self.box(big[0]) for k in big)
        donut_done = False
        steps = {}                                   # a line chart saved as one short segment per step, by colour
        for k in kids:
            if k["type"] == "LINE" and k["absoluteBoundingBox"]["width"] < 100 and solid(k, "strokes"):
                steps.setdefault((solid(k, "strokes"), k.get("strokeWeight")), []).append(k)
        series = [(key, self.chain(v)) for key, v in steps.items() if len(v) >= 3]
        joined = {id(k) for key, v in steps.items() if len(v) >= 3 for k in v}
        for k in kids:                               # an area fill is drawn under its line
            if k["type"] == "VECTOR" and solid(k) and not solid(k, "strokes") and not self.has_path(k):
                self.area(k, series, op)
        for k in kids:
            if stacked and k in big:
                if not donut_done:
                    donut_done = self.donut(big, card or node)
                if not donut_done:
                    self.ellipse(k, op)
                continue
            if id(k) in joined:
                continue
            if k["type"] == "VECTOR" and not self.has_path(k):
                if not solid(k, "strokes"):
                    continue                         # an area fill, drawn above
                self.line_vector(k, self.markers)
                continue
            self.draw(k, op, card)
        for (colour, weight), pts in series:
            shape = {"t": "l", "pts": [[r1(a), r1(b)] for a, b in pts], "s": colour[0], "sw": r1(weight or 2)}
            if colour[1] < 1:
                shape["so"] = colour[1]
            self.shapes.append(shape)


def build_data(name: str, raw: dict, out: dict) -> dict:
    """The showcase data for a design: its drawing from the raw layer tree, its tiles and source boxes from a generator run."""
    drawing = Drawing(raw)
    fill = solid(raw)
    drawing.shapes.append({"t": "r", "x": 0, "y": 0, "w": r1(drawing.w), "h": r1(drawing.h), "f": fill[0] if fill else "#ffffff"})
    for kid in raw.get("children") or []:
        drawing.draw(kid)

    short = {t["tile_id"]: f"t{i + 1}" for i, t in enumerate(out["layout"])}
    boxes_by_tile = {}
    for b in out["source"]["boxes"]:
        if b.get("tile_id") in short:
            boxes_by_tile.setdefault(b["tile_id"], []).append(b)
    tiles = []
    for t in out["layout"]:
        main_box = max(boxes_by_tile.get(t["tile_id"], [{}]), key=lambda b: (b.get("w") or 0) * (b.get("h") or 0))
        tiles.append({"id": short[t["tile_id"]], "col": t["col"], "row": t["row"], "cols": t["cols"], "rows": t["rows"],
                      "type": t["widget_types"][0] if t["widget_types"] else "", "title": trim_title(t.get("title")),
                      "label": main_box.get("label") or "", "confidence": round(main_box.get("confidence") or 0, 2)})
    boxes = [{"tile": short[b["tile_id"]], "x": r1(b["x"]), "y": r1(b["y"]), "w": r1(b["w"]), "h": r1(b["h"]),
              "label": b.get("label") or "", "confidence": round(b.get("confidence") or 0, 2)}
             for b in out["source"]["boxes"] if b.get("tile_id") in short]
    counts = out["flags"]["counts"]
    return {
        "design": {"name": name, "w": r1(drawing.w), "h": r1(drawing.h)},
        "summary": {"tiles": len(tiles), "widgets": len(out["page"]["widgets"]), "attention": counts["attention_items"],
                    "info": counts["info_items"], "classifier": out.get("classifier", "given")},
        "tiles": tiles, "boxes": boxes, "shadows": drawing.shadows, "shapes": drawing.shapes,
    }


def write(data: dict, out_path: str) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")


def export(design_id: str, out_path: str) -> dict:
    """A saved design (Supabase), classified before: the app's Generate path with the classification taken from the cache."""
    import main
    row = main._fetch_design_row(design_id)
    state = main._with_state(dict(row))
    if not state.get("classified"):
        sys.exit(f"Design {design_id} has no cached classification for this classifier version. Classify it in the app first "
                 "(this script never calls Jev).")
    out = main._generate_one_run(design_id, row, False, False, None, None)
    data = build_data(row.get("name") or "", row["design_json"], out)
    write(data, out_path)
    return data


def export_files(raw_path: str, classify_path: str, name: str, out_path: str) -> dict:
    """A design file and a classification file (no database, no Jev): the same generator, run on what the files hold."""
    from generator.service import generate
    with open(raw_path, encoding="utf-8") as f:
        raw = json.load(f)
    with open(classify_path, encoding="utf-8") as f:
        classified = json.load(f)
    out = generate(raw, classified, design_id="demo-1", name=name)
    data = build_data(name, raw, out)
    write(data, out_path)
    return data


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--files"] and len(args) == 5:
        d = export_files(args[1], args[2], args[3], args[4])
    elif len(args) in (1, 2) and args[0] != "--files":
        d = export(args[0], args[1] if len(args) > 1 else "showcase.json")
    else:
        sys.exit(__doc__)
    kinds = {}
    for sh in d["shapes"]:
        kinds[sh["t"]] = kinds.get(sh["t"], 0) + 1
    print(f"tiles {len(d['tiles'])}, boxes {len(d['boxes'])}, shapes {kinds}, shadows {len(d['shadows'])}, "
          f"frame {d['design']['w']:.0f} x {d['design']['h']:.0f}")
