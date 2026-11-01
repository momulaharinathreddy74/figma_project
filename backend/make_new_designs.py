"""Build four invented dashboards in the Figma plugin's JSON format, to try the review -> batch -> train loop on new material.

    python make_new_designs.py            # writes ../new_designs/*.json and ../new_designs/README.md

Everything is invented (brands, names, figures).  Each file is a Figma-style layer tree like the ones the plugin saves:
paste it into the app's Add design tab.  The four differ on purpose: a dark sidebar, a top nav with a filter bar, a light
sidebar with a calendar and a to-do list, and a stacked finance page; they use KPI cards and strips, bar / line / donut
charts, tables, ranked lists, progress bars, an activity feed, pagination and a text panel.  No labels are included: the
point is that a person reviews what the classifier says.
"""
import json
import os

import make_demo_design as m

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "new_designs")
WHITE = (1, 1, 1)


# ---------------------------------------------------------------------------------------------------------------- widgets
class Theme:
    def __init__(self, bg, card, ink, muted, line, accent, accent2, good, bad, font="Inter", radius=12):
        self.bg, self.card, self.ink, self.muted, self.line = bg, card, ink, muted, line
        self.accent, self.accent2, self.good, self.bad, self.font, self.radius = accent, accent2, good, bad, font, radius


def T(t, x, y, s, size=13, weight=400, color=None, **kw):
    return m.text(x, y, s, size, weight, color or t.ink, t.font, **kw)


def card(t, x, y, w, h, name, kids, fill=None, stroke=True, shadow=False):
    return m.frame(x, y, w, h, fill=fill or t.card, stroke=t.line if stroke and fill is None else None, radius=t.radius,
                   shadow=shadow, name=name, children=kids)


def heading(t, x, y, title, sub=None):
    return [T(t, x, y, title, 16, 600)] + ([T(t, x, y + 24, sub, 11, 400, t.muted)] if sub else [])


def kpi(t, x, y, w, label, value, delta, up=True, h=112, dark=False):
    fg, sub = (WHITE, (0.8, 0.82, 0.86)) if dark else (t.ink, t.muted)
    return card(t, x, y, w, h, f"KPI {label}", [
        T(t, x + 20, y + 18, label, 12, 500, sub), T(t, x + 20, y + 40, value, 30, 600, fg),
        T(t, x + 20, y + h - 28, delta, 11, 500, (0.8, 0.95, 0.92) if dark else t.good if up else t.bad)], fill=t.accent if dark else None)


def kpi_strip(t, x, y, w, items, h=110):
    cell = w / len(items)
    kids = []
    for i, (label, value, delta, up) in enumerate(items):
        cx = x + 24 + i * cell
        kids += [T(t, cx, y + 20, label, 12, 500, t.muted), T(t, cx, y + 42, value, 28, 600), T(t, cx, y + 80, delta, 11, 500, t.good if up else t.bad)]
        if i:
            kids.append(m.rect(x + i * cell - 12, y + 20, 1, h - 40, t.line))
    return card(t, x, y, w, h, "Key metrics", kids)


def bar_chart(t, x, y, w, h, title, sub, labels, vals, hi=None):
    top, bot, left = 78, 34, 52
    ph = h - top - bot
    top_v = max(vals) * 1.15
    kids = heading(t, x + 24, y + 20, title, sub)
    for k in range(5):
        gy = y + top + ph - k * ph / 4
        kids += [m.rect(x + left, gy, w - left - 24, 1, t.line), m.right(x + left - 10, gy - 7, f"{top_v * k / 4:.0f}", size=10, color=t.muted)]
    slot = (w - left - 24) / len(vals)
    for i, (lab, v) in enumerate(zip(labels, vals)):
        bh = ph * v / top_v
        bx = x + left + i * slot + slot * 0.25
        kids += [m.rect(bx, y + top + ph - bh, slot * 0.5, bh, t.accent if i == hi else t.accent2, 3), T(t, bx - 4, y + h - 24, lab, 10, 400, t.muted)]
    return card(t, x, y, w, h, title, kids)


def line_chart(t, x, y, w, h, title, sub, labels, vals):
    top, bot, left = 78, 34, 52
    ph, pw = h - top - bot, w - left - 28
    top_v = max(vals) * 1.15
    kids = heading(t, x + 24, y + 20, title, sub)
    for k in range(5):
        gy = y + top + ph - k * ph / 4
        kids += [m.rect(x + left, gy, pw, 1, t.line), m.right(x + left - 10, gy - 7, f"{top_v * k / 4:.0f}", size=10, color=t.muted)]
    px = [x + left + 12 + i * (pw - 24) / (len(vals) - 1) for i in range(len(vals))]
    py = [y + top + ph - ph * v / top_v for v in vals]
    kids += [T(t, px[i] - 10, y + h - 24, lab, 10, 400, t.muted) for i, lab in enumerate(labels)]
    kids.append({"type": "VECTOR", "id": m.nid(), "name": "Line", **m.geom(px[0], min(py), px[-1] - px[0], max(py) - min(py)), "fills": [],
                 "strokes": m.paint(t.accent), "strokeWeight": 3, "opacity": 1, "visible": True})
    kids += [m.dot(px[i] - 3, py[i] - 3, 6, t.accent) for i in range(len(vals))]
    return card(t, x, y, w, h, title, kids)


def donut(t, x, y, w, h, title, sub, total, parts):
    size = min(h - 110, 168)
    cx, cy = x + 28, y + 76
    ring = m.frame(cx, cy, size, size, name="Donut", children=[
        T(t, cx, cy + size / 2 - 18, total, 24, 600, align="CENTER", w=size, h=30),
        T(t, cx, cy + size / 2 + 12, "total", 10, 400, t.muted, align="CENTER", w=size, h=14),
        *[m.dot(cx, cy, size, c) for c in list(reversed([p[2] for p in parts]))]])
    kids = heading(t, x + 24, y + 20, title, sub) + [ring]
    for i, (name, pct, c) in enumerate(parts):
        ly = y + 84 + i * 34
        kids += [m.dot(x + size + 52, ly + 3, 8, c), T(t, x + size + 68, ly, name, 12, 500), m.right(x + w - 24, ly, pct, size=12, weight=600)]
    return card(t, x, y, w, h, title, kids)


def table(t, x, y, w, title, sub, cols, rows, row_h=36, status_col=None, pager=None):
    """cols: [(header, x offset, align)]; rows: tuples of strings."""
    kids = heading(t, x + 24, y + 20, title, sub)
    hy = y + 64
    kids.append(m.rect(x + 16, hy - 6, w - 32, 28, t.bg, 6))
    for h, off, al in cols:
        kids.append(m.right(x + off, hy, h.upper(), size=10, weight=600, color=t.muted) if al == "R" else T(t, x + off, hy, h.upper(), 10, 600, t.muted))
    for r, row in enumerate(rows):
        ry = hy + 38 + r * row_h
        if r:
            kids.append(m.rect(x + 16, ry - 10, w - 32, 1, t.line))
        for c, ((_, off, al), val) in enumerate(zip(cols, row)):
            colr = t.ink
            if c == status_col:
                colr = t.good if val in ("On time", "Paid", "Completed", "Delivered") else t.bad if val in ("Delayed", "Failed", "Overdue") else t.accent2
            kids.append(m.right(x + off, ry, val, size=12, color=colr) if al == "R" else T(t, x + off, ry, val, 12, 500 if c == 0 else 400, colr))
    h = 64 + 38 + len(rows) * row_h + (52 if pager else 16)
    if pager:
        py = y + h - 40
        kids.append(T(t, x + 24, py + 6, pager[0], 11, 400, t.muted))
        for i, lab in enumerate(pager[1]):
            bx = x + w - 24 - (len(pager[1]) - i) * 34
            kids += [m.frame(bx, py, 28, 28, fill=t.accent if i == pager[2] else None, stroke=None if i == pager[2] else t.line, radius=6, name="Page"),
                     T(t, bx + 8, py + 7, lab, 12, 500, WHITE if i == pager[2] else t.muted)]
    return card(t, x, y, w, h, title, kids), h


def ranked(t, x, y, w, title, sub, items):
    kids = heading(t, x + 24, y + 20, title, sub)
    for i, (name, val) in enumerate(items):
        ry = y + 68 + i * 34
        kids += [T(t, x + 24, ry, f"{i + 1}", 12, 500, t.muted), T(t, x + 48, ry, name, 13, 500), m.right(x + w - 24, ry, val, size=13, weight=600)]
        if i:
            kids.append(m.rect(x + 24, ry - 9, w - 48, 1, t.line))
    return card(t, x, y, w, 68 + len(items) * 34 + 10, title, kids)


def progress_list(t, x, y, w, title, sub, items):
    kids = heading(t, x + 24, y + 20, title, sub)
    for i, (name, pct) in enumerate(items):
        py = y + 72 + i * 48
        kids += [T(t, x + 24, py, name, 12, 500), m.right(x + w - 24, py, f"{pct}%", size=12, weight=600),
                 m.rect(x + 24, py + 22, w - 48, 8, t.line, 4), m.rect(x + 24, py + 22, (w - 48) * pct / 100, 8, t.accent, 4)]
    return card(t, x, y, w, 72 + len(items) * 48 + 4, title, kids)


def feed(t, x, y, w, title, sub, events):
    kids = heading(t, x + 24, y + 20, title, sub)
    for i, (who, what, when) in enumerate(events):
        ey = y + 72 + i * 46
        kids += [m.dot(x + 24, ey + 4, 10, t.accent if i % 2 == 0 else t.accent2), T(t, x + 46, ey, who, 12, 600),
                 T(t, x + 46, ey + 18, what, 11, 400, t.muted), m.right(x + w - 24, ey, when, size=11, color=t.muted)]
    return card(t, x, y, w, 72 + len(events) * 46 + 8, title, kids)


def tasks(t, x, y, w, title, sub, items):
    kids = heading(t, x + 24, y + 20, title, sub)
    for i, (txt, done) in enumerate(items):
        ty = y + 70 + i * 36
        kids += [m.frame(x + 24, ty, 18, 18, fill=t.accent if done else None, stroke=None if done else t.line, radius=4, name="Checkbox"),
                 T(t, x + 54, ty + 1, txt, 13, 400, t.muted if done else t.ink)]
    return card(t, x, y, w, 70 + len(items) * 36 + 6, title, kids)


def calendar(t, x, y, w, title, sub, first_col, days, marked):
    kids = heading(t, x + 24, y + 20, title, sub)
    cell = (w - 48) / 7
    for i, d in enumerate("MTWTFSS"):
        kids.append(T(t, x + 24 + i * cell + cell / 2 - 4, y + 66, d, 10, 600, t.muted))
    for n in range(days):
        col, row = (n + first_col) % 7, (n + first_col) // 7
        cx, cy = x + 24 + col * cell, y + 90 + row * 34
        if n + 1 in marked:
            kids.append(m.dot(cx + cell / 2 - 14, cy - 3, 28, t.accent))
        kids.append(T(t, cx, cy + 3, str(n + 1), 12, 500, WHITE if n + 1 in marked else t.ink, align="CENTER", w=cell, h=16))
    rows = (days + first_col + 6) // 7
    return card(t, x, y, w, 90 + rows * 34 + 10, title, kids)


def text_panel(t, x, y, w, title, body, tag="INSIGHT"):
    per = max(20, int((w - 48) / 6.4))                      # characters that fit on a line of the panel
    lines = [body[i:i + per] for i in range(0, len(body), per)]
    return card(t, x, y, w, 108 + 16 * len(lines), title, [T(t, x + 24, y + 22, tag, 10, 600, t.accent, spacing=8), T(t, x + 24, y + 42, title, 16, 600),
                                                              T(t, x + 24, y + 74, body, 12, 400, t.muted, w=w - 48, h=16 * len(lines))])


def filter_bar(t, x, y, labels, h=34):
    kids, cx = [], x
    for lab in labels:
        w = int(m.est_width(lab, 12)) + 36
        kids.append(m.frame(cx, y, w, h, fill=t.card, stroke=t.line, radius=17, name="Filter", children=[T(t, cx + 16, y + 10, lab, 12, 500)]))
        cx += w + 10
    return m.frame(x, y, cx - x, h, name="Filters", children=kids)


def sidebar(t, x, y, w, h, brand, items, active, fill, fg, fg_dim, foot):
    kids = [T(t, x + 24, y + 28, brand, 18, 600, fg)]
    for i, it in enumerate(items):
        iy = y + 96 + i * 44
        if i == active:
            kids.append(m.rect(x + 12, iy - 8, w - 24, 36, t.accent, 8, 0.9))
        kids += [m.dot(x + 28, iy + 3, 10, fg if i == active else fg_dim), T(t, x + 52, iy, it, 13, 500 if i == active else 400, fg if i == active else fg_dim)]
    kids.append(T(t, x + 24, y + h - 48, foot, 11, 400, fg_dim))
    return m.frame(x, y, w, h, fill=fill, name="Sidebar", children=kids)


def top_bar(t, x, y, w, h, brand, tabs, active, right_text):
    kids = [T(t, x + 40, y + 20, brand, 18, 600, color=t.accent)]
    tx = x + 280
    for i, tab in enumerate(tabs):
        kids.append(T(t, tx, y + 24, tab, 13, 600 if i == active else 400, t.ink if i == active else t.muted))
        tx += int(m.est_width(tab, 13)) + 36
    kids += [m.right(x + w - 40, y + 24, right_text, size=12, color=t.muted)]
    return m.frame(x, y, w, h, fill=t.card, stroke=t.line, name="Top bar", children=kids)


def page_header(t, x, y, w, title, sub, button=None):
    kids = [T(t, x, y, title, 28, 600), T(t, x, y + 40, sub, 13, 400, t.muted)]
    if button:
        bw = int(m.est_width(button, 12)) + 40
        kids += [m.frame(x + w - bw, y + 4, bw, 36, fill=t.accent, radius=8, name="Button", children=[T(t, x + w - bw + 20, y + 14, button, 12, 600, WHITE)])]
    return kids


def root(name, w, h, bg, kids, base):
    return {"type": "FRAME", "id": m.nid(), "name": name, **m.geom(0, 0, w, h), "fills": m.paint(bg), "strokes": [], "opacity": 1,
            "visible": True, "clipsContent": True, "children": kids}


# ---------------------------------------------------------------------------------------------------------------- designs
def logistics():
    m._n[0] = 1000
    t = Theme((0.953, 0.961, 0.973), WHITE, (0.09, 0.11, 0.16), (0.42, 0.46, 0.53), (0.894, 0.91, 0.933), (0.18, 0.39, 0.93), (0.58, 0.69, 0.95), (0.08, 0.6, 0.42), (0.86, 0.24, 0.24))
    k = [sidebar(t, 0, 0, 232, 1180, "Northwind", ["Overview", "Shipments", "Carriers", "Warehouses", "Routes", "Reports"], 0, (0.07, 0.09, 0.14), WHITE, (0.62, 0.66, 0.74), "Control tower · v2")]
    k.append(m.frame(232, 0, 1208, 68, fill=WHITE, stroke=t.line, name="Header", children=[
        T(t, 264, 22, "Operations / Overview", 13, 500, t.muted), m.frame(900, 16, 320, 36, fill=t.bg, radius=8, name="Search", children=[T(t, 916, 26, "Search shipments, carriers, depots", 12, 400, t.muted)]),
        m.right(1408, 24, "Live · updated 2 min ago", size=12, color=t.good)]))
    k += page_header(t, 264, 100, 1144, "Network overview", "Invented figures for a fictional freight network", "Export CSV")
    for i, (lab, val, d, up) in enumerate([("On-time delivery", "94.2%", "↑ 1.4 pts vs last week", True), ("Active shipments", "1,284", "↑ 86 vs last week", True), ("Delayed", "37", "↑ 9 vs last week", False)]):
        k.append(kpi(t, 264 + i * 387, 176, 370, lab, val, d, up))
    k.append(bar_chart(t, 264, 312, 700, 330, "Shipments per weekday", "Last 7 days", ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], [182, 210, 196, 238, 264, 120, 74], hi=4))
    k.append(ranked(t, 988, 312, 420, "Top carriers", "By volume this month", [("Aster Freight", "412"), ("BlueLine", "366"), ("Corvid Logistics", "289"), ("Meridian Haul", "241"), ("Ostrava Cargo", "198"), ("Pelican Express", "154")]))
    tb, _ = table(t, 264, 666, 1144, "Recent shipments", "Latest 6 of 1,284", [("ID", 24, "L"), ("Origin", 160, "L"), ("Destination", 340, "L"), ("Carrier", 560, "L"), ("ETA", 780, "L"), ("Weight", 980, "R"), ("Status", 1120, "R")],
                  [("SH-90412", "Rotterdam", "Warsaw", "Aster Freight", "Oct 30", "4.2 t", "On time"), ("SH-90411", "Hamburg", "Prague", "BlueLine", "Oct 30", "2.8 t", "On time"),
                   ("SH-90410", "Antwerp", "Milan", "Corvid Logistics", "Nov 01", "6.1 t", "Delayed"), ("SH-90409", "Lyon", "Vienna", "Meridian Haul", "Oct 31", "3.3 t", "On time"),
                   ("SH-90408", "Gdansk", "Berlin", "Ostrava Cargo", "Oct 29", "1.9 t", "Delivered"), ("SH-90407", "Genoa", "Zurich", "Pelican Express", "Nov 02", "5.0 t", "Delayed")],
                  status_col=6, pager=("Showing 1-6 of 1,284", ["1", "2", "3", "…", "214"], 0))
    k.append(tb)
    return root("Logistics control tower", 1440, 1180, t.bg, k, 1000), "Logistics control tower"


def saas():
    m._n[0] = 2000
    t = Theme((0.976, 0.972, 0.988), WHITE, (0.13, 0.1, 0.22), (0.45, 0.42, 0.56), (0.9, 0.89, 0.94), (0.46, 0.27, 0.85), (0.74, 0.65, 0.95), (0.1, 0.62, 0.4), (0.85, 0.3, 0.3), "Poppins", 14)
    k = [top_bar(t, 0, 0, 1440, 64, "Lumen", ["Dashboard", "Funnels", "Cohorts", "Events", "Settings"], 0, "workspace: acme-demo")]
    k += page_header(t, 40, 96, 1360, "Product analytics", "Fictional app usage, last 28 days", "New report")
    k.append(filter_bar(t, 40, 160, ["Last 28 days", "All platforms", "All plans", "Compare: previous period"]))
    k.append(kpi_strip(t, 40, 214, 1360, [("Active users", "48,210", "↑ 6.8%", True), ("Sessions", "212,904", "↑ 3.2%", True), ("Avg. session", "7m 42s", "↓ 0.9%", False), ("Conversion", "3.9%", "↑ 0.4 pts", True)]))
    k.append(line_chart(t, 40, 344, 880, 340, "Daily active users", "Thousands, last 14 days", [f"{d}" for d in range(15, 29)], [31, 33, 32, 35, 38, 36, 30, 29, 34, 39, 41, 40, 43, 46]))
    k.append(donut(t, 944, 344, 456, 340, "Plan mix", "Share of active accounts", "9.4k", [("Free", "46%", t.accent2), ("Team", "31%", t.accent), ("Business", "17%", (0.26, 0.15, 0.55)), ("Enterprise", "6%", (0.12, 0.08, 0.28))]))
    k.append(feed(t, 40, 708, 640, "Recent events", "Latest activity in the workspace", [("Maya R.", "created a funnel “Signup → Activation”", "2m"), ("Daniel K.", "invited 4 teammates", "18m"), ("Priya S.", "exported cohort “Week-1 retained”", "1h"), ("Tom W.", "upgraded to Business", "3h"), ("Lena F.", "set an alert on conversion < 3%", "5h")]))
    k.append(text_panel(t, 704, 708, 696, "Activation is rising", "New users who finish setup in the first day convert 2.4x more often. Setup completion grew from 52% to 61% this period, driven by the shorter onboarding checklist."))
    k.append(progress_list(t, 704, 868, 696, "Onboarding steps", "Share of new users completing each", [("Create project", 92), ("Invite a teammate", 64), ("Connect data", 47)]))
    return root("SaaS product analytics", 1440, 1100, t.bg, k, 2000), "SaaS product analytics"


def learning():
    m._n[0] = 3000
    t = Theme((0.988, 0.976, 0.953), (1, 0.997, 0.99), (0.2, 0.14, 0.1), (0.52, 0.45, 0.4), (0.93, 0.89, 0.83), (0.9, 0.45, 0.2), (0.96, 0.72, 0.5), (0.26, 0.6, 0.4), (0.8, 0.3, 0.3), "Lora", 16)
    k = [sidebar(t, 0, 0, 200, 1040, "Bright", ["Home", "My courses", "Schedule", "Grades", "Library"], 0, (0.98, 0.94, 0.88), t.ink, t.muted, "Student · demo")]
    k += page_header(t, 232, 48, 1176, "Good morning, Alex", "Invented learning data for a fictional student")
    for i, (lab, val, d, up) in enumerate([("Study time", "12h 40m", "↑ 2h vs last week", True), ("Day streak", "9 days", "Longest: 21", True)]):
        k.append(kpi(t, 232 + i * 296, 136, 280, lab, val, d, up, h=108))
    k.append(bar_chart(t, 232 + 2 * 296 + 8, 136, 584, 250, "Hours studied", "This week", ["M", "T", "W", "T", "F", "S", "S"], [2.0, 3.5, 1.5, 2.8, 3.1, 0.6, 1.4], hi=1))
    k.append(progress_list(t, 232, 268, 576, "Course progress", "Across enrolled courses", [("Intro to Statistics", 78), ("World History II", 54), ("Creative Writing", 91), ("Spanish B1", 33)]))
    k.append(tasks(t, 832, 410, 576, "To do this week", "5 tasks, 2 done", [("Finish statistics problem set 4", True), ("Read chapter 9 of World History", False), ("Draft short story outline", True), ("Spanish vocabulary quiz", False), ("Book a tutor session", False)]))
    k.append(calendar(t, 232, 560, 576, "October 2026", "Deadlines marked", 3, 31, {5, 12, 19, 26, 29}))
    k.append(ranked(t, 832, 690, 576, "Grades so far", "Current course averages", [("Creative Writing", "A"), ("Intro to Statistics", "B+"), ("World History II", "B"), ("Spanish B1", "B-")]))
    return root("Student learning dashboard", 1440, 1040, t.bg, k, 3000), "Student learning dashboard"


def finance():
    m._n[0] = 4000
    t = Theme((0.949, 0.969, 0.965), WHITE, (0.06, 0.18, 0.17), (0.4, 0.5, 0.49), (0.86, 0.91, 0.9), (0.05, 0.5, 0.45), (0.55, 0.8, 0.76), (0.12, 0.6, 0.4), (0.85, 0.3, 0.3), "Inter", 10)
    k = [m.frame(0, 0, 1440, 72, fill=t.ink, name="Header", children=[T(t, 40, 22, "Tidewise", 20, 600, WHITE), T(t, 300, 26, "Accounts", 13, 600, WHITE), T(t, 392, 26, "Spending", 13, 400, (0.7, 0.8, 0.79)),
                                                                T(t, 480, 26, "Goals", 13, 400, (0.7, 0.8, 0.79)), m.right(1400, 26, "Jamie Park · demo data", size=12, color=(0.7, 0.8, 0.79))])]
    k += page_header(t, 40, 104, 1360, "Money overview", "Invented personal finance figures, October 2026")
    k.append(filter_bar(t, 40, 168, ["October 2026", "All accounts", "All categories"]))
    for i, (lab, val, d, up) in enumerate([("Total balance", "$24,860", "↑ $1,240 this month", True), ("Income", "$6,400", "On track", True), ("Spending", "$3,975", "↑ 8% vs September", False), ("Saved", "$2,425", "38% of income", True)]):
        k.append(kpi(t, 40 + i * 345, 222, 325, lab, val, d, up, dark=(i == 0)))
    k.append(line_chart(t, 40, 358, 840, 320, "Spending trend", "Dollars per week", ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8"], [820, 940, 760, 1020, 880, 990, 910, 1075]))
    k.append(donut(t, 904, 358, 496, 320, "By category", "Share of this month", "$3.9k", [("Housing", "41%", t.accent), ("Food", "22%", t.accent2), ("Transport", "14%", (0.12, 0.3, 0.3)), ("Fun", "23%", (0.8, 0.9, 0.88))]))
    tb, th = table(t, 40, 702, 840, "Transactions", "Latest activity", [("Date", 24, "L"), ("Merchant", 120, "L"), ("Category", 380, "L"), ("Amount", 700, "R"), ("State", 800, "R")],
                   [("Oct 28", "Greenleaf Market", "Food", "-$84.20", "Paid"), ("Oct 27", "City Transit", "Transport", "-$42.00", "Paid"), ("Oct 26", "Harbor Apartments", "Housing", "-$1,640.00", "Paid"),
                    ("Oct 25", "Cinema Nova", "Fun", "-$36.50", "Paid"), ("Oct 24", "Utility Co.", "Housing", "-$118.90", "Overdue"), ("Oct 23", "Corner Bakery", "Food", "-$12.40", "Paid")],
                   status_col=4, pager=("Showing 1-6 of 87", ["1", "2", "3", "…", "15"], 0))
    k.append(tb)
    k.append(m.frame(904, 702, 496, 230, fill=t.accent, radius=t.radius, name="Savings goal", children=[
        T(t, 936, 730, "SAVINGS GOAL", 10, 600, (0.8, 0.95, 0.92), spacing=8), T(t, 936, 758, "Emergency fund", 24, 600, WHITE), T(t, 936, 800, "$7,300 of $10,000", 13, 400, (0.85, 0.96, 0.94)),
        m.right(1368, 760, "73%", size=26, weight=600, color=WHITE), m.rect(936, 850, 432, 10, WHITE, 5, 0.3), m.rect(936, 850, 432 * 0.73, 10, WHITE, 5), T(t, 936, 880, "At this pace you reach it in 5 months.", 12, 400, (0.85, 0.96, 0.94))]))
    k.append(text_panel(t, 904, 956, 496, "Dining out is up", "You spent 22% more on food this month, mostly on weekday lunches. Cooking twice a week would save about $90.", "TIP"))
    return root("Personal finance dashboard", 1440, th + 702 + 40, t.bg, k, 4000), "Personal finance dashboard"


DESIGNS = [("logistics-control-tower", logistics), ("saas-product-analytics", saas), ("student-learning", learning), ("personal-finance", finance)]


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = ["# New designs for the review -> batch -> train loop", "",
             "Invented dashboards in the Figma plugin's JSON format. In the app: **Add design**, paste the file's content, use the name and node id below.",
             "Then classify each one, check its labels in **Review labels**, save them, and add the good ones on the **Batches** tab.", "",
             "| File | Name | Node id | Size | Nodes |", "|---|---|---|---|---|"]
    for slug, build in DESIGNS:
        tree, name = build()
        text = json.dumps(tree, indent=1, ensure_ascii=False)
        with open(os.path.join(OUT, slug + ".json"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        n = text.count('"type"')
        lines.append(f"| `{slug}.json` | {name} | `{tree['id']}` | {tree['width']} x {tree['height']} | {n} |")
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[6:]))


if __name__ == "__main__":
    main()
