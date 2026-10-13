"""Build an invented design for the landing page: a made-up café's sales dashboard.

    python make_demo_design.py            # writes fixtures/design_demo.json and fixtures/design_demo_classify.json

Everything here is invented: the brand, the names, the figures and the text.  The two files are a Figma-style layer tree
and the classification a person would give it (which component is a KPI card, a chart, a table ...), so the real
generator can run on them without a database or Jev:

    python export_showcase.py --files fixtures/design_demo.json fixtures/design_demo_classify.json \\
        "Sample café dashboard" ../frontend/src/landing/showcase.json
"""
import json
import math
import os

from export_showcase import est_width

HERE = os.path.dirname(os.path.abspath(__file__))

# a warm, invented palette
BG, CARD, INK, MUTED, BORDER = (0.965, 0.949, 0.918), (1, 1, 1), (0.165, 0.129, 0.110), (0.541, 0.490, 0.447), (0.910, 0.875, 0.824)
ESPRESSO, TERRACOTTA, CARAMEL, SAGE, SAND = (0.227, 0.165, 0.133), (0.710, 0.325, 0.176), (0.878, 0.663, 0.427), (0.420, 0.561, 0.443), (0.914, 0.863, 0.796)
WHITE = (1, 1, 1)

_n = [0]


def nid():
    _n[0] += 1
    return f"1:{_n[0]}"


def paint(c, a=1.0):
    return [{"type": "SOLID", "color": {"r": c[0], "g": c[1], "b": c[2]}, "opacity": a, "visible": True}]


def geom(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h, "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}}


def frame(x, y, w, h, fill=None, stroke=None, radius=0, shadow=False, children=None, name="Frame", fill_a=1.0):
    node = {"type": "FRAME", "id": nid(), "name": name, **geom(x, y, w, h), "fills": paint(fill, fill_a) if fill else [],
            "strokes": paint(stroke) if stroke else [], "strokeWeight": 1, "opacity": 1, "visible": True, "clipsContent": True,
            "children": children or []}
    if radius:
        node["cornerRadius"] = radius
    if shadow:
        node["effects"] = [{"type": "DROP_SHADOW", "visible": True, "offset": {"x": 0, "y": 6}, "radius": 24,
                            "color": {"r": 0.23, "g": 0.16, "b": 0.12, "a": 0.07}}]
    return node


def rect(x, y, w, h, fill, radius=0, a=1.0):
    node = {"type": "RECTANGLE", "id": nid(), "name": "Rectangle", **geom(x, y, w, h), "fills": paint(fill, a), "strokes": [],
            "opacity": 1, "visible": True}
    if radius:
        node["cornerRadius"] = radius
    return node


def dot(x, y, size, fill):
    return {"type": "ELLIPSE", "id": nid(), "name": "Ellipse", **geom(x, y, size, size), "fills": paint(fill), "strokes": [],
            "opacity": 1, "visible": True}


def text(x, y, s, size=14, weight=400, color=INK, family="Inter", align="LEFT", w=None, h=None, spacing=0):
    width = w if w is not None else math.ceil(est_width(s, size)) + 1
    node = {"type": "TEXT", "id": nid(), "name": s[:24], **geom(x, y, width, h or round(size * 1.3)), "characters": s,
            "fontSize": size, "fontWeight": weight, "fontName": {"family": family, "style": "Regular"}, "fills": paint(color),
            "strokes": [], "textAlignHorizontal": align, "textAlignVertical": "TOP", "textCase": "ORIGINAL",
            "lineHeight": {"unit": "PERCENT", "value": 130}, "letterSpacing": {"unit": "PERCENT", "value": spacing},
            "opacity": 1, "visible": True}
    return node


def right(rx, y, s, **kw):
    """Text whose right edge is at rx."""
    size = kw.get("size", 14)
    width = math.ceil(est_width(s, size)) + 1
    return text(rx - width, y, s, align="RIGHT", w=width, **kw)


def build():
    comps = []                                   # (node, label, name) of every component the person would label
    root_children = []

    # header
    header = frame(0, 0, 1440, 72, fill=CARD, name="Header", children=[
        text(40, 22, "Sample Roastery", 20, 400, ESPRESSO, "Lora"),
        text(360, 26, "Overview", 14, 600), text(452, 26, "Menu", 14, 400, MUTED),
        text(520, 26, "Stores", 14, 400, MUTED), text(596, 26, "Insights", 14, 400, MUTED),
        frame(1180, 20, 220, 32, fill=SAND, radius=16, children=[text(1196, 28, "Last 30 days · sample data", 12, 500, ESPRESSO)])])
    comps.append((header, "header", "Header"))
    root_children.append(header)

    # page title (loose text on the page)
    root_children += [text(40, 100, "Sales overview", 34, 400, INK, "Lora"),
                      text(40, 148, "Invented figures for a made-up café chain", 14, 400, MUTED)]

    # four KPI cards
    kpis = [("Net sales", "$128.4k", "+6.2% vs last month", True), ("Orders", "9,820", "+3.1% vs last month", False),
            ("Average basket", "$13.07", "-1.4% vs last month", False), ("Repeat guests", "41%", "+2.8 pts vs last month", False)]
    for i, (label, value, delta, dark) in enumerate(kpis):
        x = 40 + i * 350
        fg, sub = (WHITE, (0.86, 0.80, 0.74)) if dark else (INK, MUTED)
        good = delta.startswith("+")
        card = frame(x, 184, 330, 120, fill=ESPRESSO if dark else CARD, stroke=None if dark else BORDER, radius=14, shadow=not dark,
                     name=f"KPI {i}", children=[
                         text(x + 20, 204, label, 12, 500, sub), text(x + 20, 228, value, 32, 600, fg),
                         text(x + 20, 274, delta, 12, 500, (0.62, 0.78, 0.64) if dark and good else SAGE if good else TERRACOTTA)])
        comps.append((card, "kpi_card", f"KPI {i}"))
        root_children.append(card)

    # line chart: a stroke with no saved path, its points marked with small circles
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    vals = [8.2, 9.4, 8.9, 11.6, 13.8, 16.9, 15.2]
    px = [130 + i * 123.3 for i in range(7)]
    py = [620 - v / 20 * 210 for v in vals]
    chart = [text(64, 348, "Daily sales", 18, 600), text(64, 374, "Last 7 days, $ thousands", 12, 400, MUTED)]
    for k in range(5):
        gy = 620 - k * 52.5
        chart.append(rect(110, gy, 770, 1, SAND))
        chart.append(right(96, gy - 8, f"{k * 5}k", size=11, color=MUTED))
    chart += [text(px[i] - 12, 636, d, 11, 400, MUTED) for i, d in enumerate(days)]
    line = {"type": "VECTOR", "id": nid(), "name": "Line", **geom(px[0], min(py), px[-1] - px[0], max(py) - min(py)),
            "fills": [], "strokes": paint(TERRACOTTA), "strokeWeight": 3, "opacity": 1, "visible": True}
    chart.append(line)
    chart += [dot(px[i] - 3, py[i] - 3, 6, TERRACOTTA) for i in range(7)]
    line_card = frame(40, 324, 880, 340, fill=CARD, stroke=BORDER, radius=14, shadow=True, name="Daily sales", children=chart)
    comps.append((line_card, "line_chart", "Daily sales"))
    root_children.append(line_card)

    # donut: four identical stacked circles (arc angles are not saved) and a legend that carries the shares
    drinks = [("Espresso", "35%", "$44.9k", TERRACOTTA), ("Filter", "27%", "$34.7k", CARAMEL),
              ("Cold brew", "22%", "$28.2k", SAGE), ("Tea", "16%", "$20.6k", SAND)]
    ring = frame(964, 420, 176, 176, name="Donut", children=[
        text(964, 482, "$128k", 30, 600, INK, align="CENTER", w=176, h=41), text(964, 520, "total sales", 10, 400, MUTED, align="CENTER", w=176, h=14),
        *[dot(964, 420, 176, c) for c in (SAND, SAGE, CARAMEL, TERRACOTTA)]])
    legend = []
    for i, (name, pct, amount, c) in enumerate(drinks):
        y = 436 + i * 44
        legend.append(frame(1170, y, 210, 40, name="Legend row", children=[
            text(1186, y, name, 12, 500), text(1186, y + 19, f"{pct} · {amount}", 11, 400, MUTED), dot(1170, y + 4, 7, c)]))
    donut_card = frame(940, 324, 460, 340, fill=CARD, stroke=BORDER, radius=14, shadow=True, name="Sales by drink", children=[
        text(964, 348, "Sales by drink", 18, 600), text(964, 374, "Share of $128.4k", 12, 400, MUTED), ring, *legend])
    comps.append((donut_card, "donut_chart", "Sales by drink"))
    root_children.append(donut_card)

    # a table drawn as rows with a bar in each
    items = [("Oat flat white", 2140), ("Cortado", 1730), ("Cold brew", 1520), ("Pour over", 1180), ("Mocha", 960), ("Chai latte", 840)]
    rows = [text(64, 708, "Top items", 18, 600), text(64, 734, "Units sold, last 30 days", 12, 400, MUTED),
            text(64, 772, "#", 11, 500, MUTED), text(100, 772, "Item", 11, 500, MUTED), right(896, 772, "Units", size=11, weight=500, color=MUTED)]
    for i, (name, units) in enumerate(items):
        y = 806 + i * 44
        rows += [text(64, y, str(i + 1), 13, 400, MUTED), text(100, y, name, 14, 500),
                 rect(330, y + 5, 420, 8, SAND, 4), rect(330, y + 5, 420 * units / items[0][1], 8, TERRACOTTA if i == 0 else CARAMEL, 4),
                 right(896, y, f"{units:,}", size=14, weight=500)]
    table_card = frame(40, 684, 880, 396, fill=CARD, stroke=BORDER, radius=14, shadow=True, name="Top items", children=rows)
    comps.append((table_card, "table", "Top items"))
    root_children.append(table_card)

    # a highlight card
    promo = frame(940, 684, 460, 396, fill=TERRACOTTA, radius=14, name="Weekend rush", children=[
        text(972, 716, "WEEKEND RUSH", 11, 600, (0.98, 0.84, 0.74), spacing=8),
        text(972, 748, "Saturdays carry the week.", 26, 400, WHITE, "Lora", w=396, h=70),
        text(972, 834, "Sales on Saturday ran 31% above the weekly average, led by cold drinks.", 13, 400, (0.99, 0.91, 0.86), w=396, h=44),
        text(972, 968, "GOAL REACHED", 11, 600, (0.98, 0.84, 0.74), spacing=8), right(1368, 944, "82%", size=26, weight=600, color=WHITE),
        rect(972, 1000, 396, 10, WHITE, 5, 0.28), rect(972, 1000, 396 * 0.82, 10, WHITE, 5)])
    comps.append((promo, "promo_card", "Weekend rush"))
    root_children.append(promo)

    root_children.append(text(40, 1096, "All figures are invented for this demo.", 11, 400, MUTED))
    root = {"type": "FRAME", "id": nid(), "name": "Sample café dashboard", **geom(0, 0, 1440, 1120), "fills": paint(BG), "strokes": [],
            "opacity": 1, "visible": True, "clipsContent": True, "children": root_children}
    classification = {
        "widgets": [{"id": node["id"], "name": name, "label": label, "confidence": 0.95, "needs_review": False,
                     "structure": "single_widget", "role": "widget"} for node, label, name in comps],
        "parts": [], "skeleton": []}
    return root, classification


if __name__ == "__main__":
    tree, cls = build()
    for name, data in (("design_demo.json", tree), ("design_demo_classify.json", cls)):
        with open(os.path.join(HERE, "fixtures", name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write("\n")
    print(f"wrote fixtures/design_demo.json and fixtures/design_demo_classify.json ({len(cls['widgets'])} components)")
