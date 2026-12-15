"""Saved summary of the last generate run of each design: .cache/runs/{id}.json (git-ignored).

Written after every generate, successful or failed (single, Score all, bulk, zip), so a list can show the state
of every design without regenerating anything.  Holds counts and the tile rectangles only: no design content.
"""
import json
import os
import re
from datetime import datetime, timezone

import classify_cache

RUNS_DIR = os.path.join(os.path.dirname(classify_cache.CACHE_DIR), "runs")

KINDS = ("kpi", "bar", "line", "donut", "table", "text", "other")
KPI_LABELS = {"kpi_card", "kpi_strip"}
BAR_TYPES = {"bar2d", "msBar2d"}


def _path(design_id) -> str:
    return os.path.join(RUNS_DIR, re.sub(r"[^0-9A-Za-z_-]", "_", str(design_id)) + ".json")


def tile_kind(entry, widgets, labels) -> str:
    """One of KINDS for a tile: from its widget types; a text panel made from a KPI component is "kpi".

    entry: one `layout` entry; widgets: widgetId -> widget of the page; labels: source node id -> classifier label."""
    types = entry.get("widget_types") or []
    if "doughnut2d" in types:
        return "donut"
    if "line" in types:
        return "line"
    if BAR_TYPES & set(types):
        return "bar"
    if "table" in types:
        return "table"
    if "column2d" in types:
        w = widgets.get((entry.get("widget_ids") or [None])[0]) or {}
        if (w.get("chart") or {}).get("showValues") == "1":     # a column chart, not an annotation-only panel
            return "bar"
        return "kpi" if any(labels.get(n) in KPI_LABELS for n in entry.get("source_node_ids") or []) else "text"
    return "other"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def success(design_id, out, duration_ms) -> dict:
    """The summary of a generate that worked; `out` is generator.service.generate()'s result."""
    widgets = {w["widgetId"]: w for w in out["page"]["widgets"]}
    labels = {b["node_id"]: b.get("label") for b in out["source"]["boxes"]}
    counts = out["flags"]["counts"]
    tiles = [{"x": t["col"], "y": t["row"], "w": t["cols"], "h": t["rows"], "kind": tile_kind(t, widgets, labels)}
             for t in out["layout"]]
    kinds = {}                                      # items per flag kind, attention and info together (what the list needs to say more)
    for lvl in ("attention", "info"):
        for row in out["flags"][lvl]:
            kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    caveats = [{"template": c["template"], "label": c["label"], "count": c["count"]}
               for c in (out.get("caveats") or {}).get("unverified_templates", [])]
    return {"design_id": str(design_id), "ok": True, "error": None, "finished_at": _now(), "duration_ms": int(duration_ms),
            "tile_count": len(tiles), "attention": counts["attention_items"], "info": counts["info_items"],
            "unplaced": len(out["unplaced"]), "kinds": kinds, "caveats": caveats, "tiles": tiles}


def failure(design_id, error, duration_ms) -> dict:
    return {"design_id": str(design_id), "ok": False, "error": str(error), "finished_at": _now(),
            "duration_ms": int(duration_ms), "tile_count": None, "attention": None, "info": None, "unplaced": None,
            "kinds": {}, "caveats": [], "tiles": []}


def store(summary) -> None:
    """Write one summary.  Never raises: a cache that cannot be written must not fail a generate."""
    try:
        os.makedirs(RUNS_DIR, exist_ok=True)
        path = _path(summary["design_id"])
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(summary, f)
        os.replace(tmp, path)
    except OSError:
        pass


def load(design_id):
    """The saved summary of a design, or None (never generated, or the file is missing or unreadable)."""
    try:
        with open(_path(design_id), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("design_id") == str(design_id) else None


def remove(design_id) -> bool:
    """Delete the saved run summary of one design; -> True when a file was there."""
    try:
        os.remove(_path(design_id))
        return True
    except OSError:
        return False
