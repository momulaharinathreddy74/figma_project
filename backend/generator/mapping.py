"""Classifier label -> Vista widget family.

A "family" is the template widgets.py will use; `vista_type` is the FusionCharts-style
`type` written to page.json.  Rules are per label only (no per-design logic).

Families (see handoff/docs/TARGET_FORMAT.md):
  annotation  column2d with every chart element off; content drawn as annotation text/shapes
  bar         column2d / bar2d chart
  line        line chart
  donut       doughnut2d + legend annotations
  table       table widget
  comment     comment widget (insights / free text lists)
  image       static image placeholder (safe default for things with no data widget)
"""

LABEL_TO_FAMILY = {
    # text-like panels drawn with annotations
    "kpi_card":        ("annotation", "column2d"),
    "kpi_strip":       ("annotation", "column2d"),
    "header":          ("annotation", "column2d"),
    "sidebar_nav":     ("annotation", "column2d"),
    "promo_card":      ("annotation", "column2d"),
    "profile_card":    ("annotation", "column2d"),
    "quick_actions":   ("annotation", "column2d"),
    "progress_widget": ("annotation", "column2d"),
    # data charts
    "bar_chart":       ("bar", "bar2d"),
    "ranked_list":     ("bar", "bar2d"),
    "line_chart":      ("line", "line"),
    "donut_chart":     ("donut", "doughnut2d"),
    # tables / text lists
    "table":           ("table", "table"),
    # the company sample renders its comment boxes as annotation text (column2d), which is
    # the only text-carrying template we have evidence for; the `comment` widget has no
    # body-text field in the guide or sample.
    "activity_feed":   ("annotation", "column2d"),
    "task_list":       ("annotation", "column2d"),
    # no Vista data widget: keep the space, show a static image
    "calendar":        ("image", "image"),
    "map":             ("image", "image"),
    "other":           ("image", "image"),
}

DEFAULT = ("image", "image")


def map_label(label):
    """Return {family, vista_type, mapped}; unknown/None labels get the safe default."""
    hit = LABEL_TO_FAMILY.get(label)
    family, vista_type = hit or DEFAULT
    return {"family": family, "vista_type": vista_type, "mapped": hit is not None}


def map_components(components: list):
    """Attach family/vista_type to each component dict; return (components, unmapped_labels)."""
    unmapped = set()
    out = []
    for c in components:
        m = map_label(c.get("label"))
        if not m["mapped"]:
            unmapped.add(c.get("label"))
        out.append({**c, "family": m["family"], "vista_type": m["vista_type"]})
    return out, sorted(unmapped, key=str)
