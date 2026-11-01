"""Fine reviewer labels -> the model's 4 classes (the mapping of clean_dataset.py)."""
from ml.taxonomy import LABELS

CHART_TYPES = {"bar_chart", "line_chart", "donut_chart", "pie_chart", "combo_chart", "chart"}
CLASSES = ("kpi_card", "chart", "table", "other")


def collapse(fine: str) -> str:
    """chart types -> chart; kpi_card, table, other stay; every other label (header, sidebar_nav, filter_bar,
    ranked_list, kpi_strip ...) -> other.  A label outside the taxonomy is an error, not a silent "other"."""
    if fine not in LABELS:
        raise ValueError("unknown label %r" % fine)
    if fine in CHART_TYPES:
        return "chart"
    return fine if fine in ("kpi_card", "table", "other") else "other"
