"""Regression check: regenerate every cached classification and compare with a saved baseline.

    python -m generator.compare            # print every difference (exit 1 if there are any)
    python -m generator.compare --accept   # rewrite the baseline from the current output

Reads the saved designs in backend/samples/ (designs_{id}_*.json, the GET /designs/{id} response) and
their cached classifier results in backend/samples/classify/.  It never calls Jev: a design without a
usable cached classification is skipped.  Per design the metrics are the tile count, the ordered list of
(cols, rows, widget type), the number of chart widgets per value source, each chart's paletteColors (or "none"), the number of backgroundPaths and the number of attention and
info items (the same flags the dashboard shows).
The baseline lives in backend/.cache/baseline.json (git-ignored).

Options: --samples DIR and --baseline FILE override the default locations.
"""
import argparse
import glob
import json
import os
import re
import sys

from .service import generate

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_SAMPLES = os.path.join(BACKEND, "samples")
DEFAULT_BASELINE = os.path.join(BACKEND, ".cache", "baseline.json")
VERSION = 1


def _design_files(samples):
    found = {}
    for p in sorted(glob.glob(os.path.join(samples, "designs_*_*.json"))):
        m = re.match(r"designs_(\d+)_", os.path.basename(p))
        if m:
            found[m.group(1)] = p                      # a later file for the same id wins
    return found


def collect_metrics(samples):
    """-> ({design id: metrics}, [skipped design ids]) for every saved design with a cached classification."""
    metrics, skipped = {}, []
    for did, path in sorted(_design_files(samples).items(), key=lambda kv: int(kv[0])):
        cls = os.path.join(samples, "classify", f"designs_{did}_classify.json")
        if not os.path.exists(cls):
            skipped.append(did)
            continue
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)["data"]["design_json"]
        with open(cls, encoding="utf-8") as f:
            c = json.load(f)
        if not c.get("classifications"):
            skipped.append(did)
            continue
        out = generate(raw, {"widgets": c["classifications"], "parts": c.get("parts", []), "skeleton": []},
                       design_id=did)
        counts = out["flags"]["counts"]
        tiles = [[t["cols"], t["rows"], "+".join(t["widget_types"])] for t in out["layout"]]
        widgets = {w["widgetId"]: w for w in out["page"]["widgets"]}
        palettes = [(widgets[i].get("chart") or {}).get("paletteColors") or "none"
                    for t in out["layout"] for i in t["widget_ids"] if i in out["report"]["value_sources"]]
        sources = {}
        for src in out["report"]["value_sources"].values():
            sources[src] = sources.get(src, 0) + 1
        metrics[did] = {"tile_count": len(tiles), "tiles": tiles, "value_sources": dict(sorted(sources.items())),
                        "palettes": palettes, "background_paths": len(out["page"]["backgroundPaths"]),
                        "attention_items": counts["attention_items"], "info_items": counts["info_items"]}
    return metrics, skipped


def diff_metrics(base, cur):
    """Human-readable differences between two {design id: metrics} dicts (empty list = identical)."""
    lines = []
    for did in sorted(set(base) | set(cur), key=int):
        if did not in cur:
            lines.append(f"design {did}: in the baseline but not regenerated now")
            continue
        if did not in base:
            lines.append(f"design {did}: new (not in the baseline)")
            continue
        b, c = base[did], cur[did]
        if b["tile_count"] != c["tile_count"]:
            lines.append(f"design {did}: tile count {b['tile_count']} -> {c['tile_count']}")
        for i in range(max(len(b["tiles"]), len(c["tiles"]))):
            old = b["tiles"][i] if i < len(b["tiles"]) else None
            new = c["tiles"][i] if i < len(c["tiles"]) else None
            if old != new:
                fmt = lambda t: "-" if t is None else f"{t[0]}x{t[1]} {t[2]}"      # noqa: E731
                lines.append(f"design {did}: tile {i}: {fmt(old)} -> {fmt(new)}")
        old_p, new_p = b.get("palettes", []), c["palettes"]
        for i in range(max(len(old_p), len(new_p))):
            o = old_p[i] if i < len(old_p) else "-"
            n = new_p[i] if i < len(new_p) else "-"
            if o != n:
                lines.append(f"design {did}: chart {i} palette {o} -> {n}")
        if "background_paths" in b and b["background_paths"] != c["background_paths"]:      # a baseline from before this metric has none
            lines.append(f"design {did}: background paths {b['background_paths']} -> {c['background_paths']}")
        if b.get("value_sources", {}) != c["value_sources"]:
            lines.append(f"design {did}: value sources {b.get('value_sources', {})} -> {c['value_sources']}")
        for key in ("attention_items", "info_items"):
            if b[key] != c[key]:
                lines.append(f"design {did}: {key.replace('_', ' ')} {b[key]} -> {c[key]}")
    return lines


def load_baseline(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data["designs"]


def save_baseline(path, metrics):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "designs": metrics}, f, indent=1)


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(prog="python -m generator.compare", description=__doc__.split("\n")[0])
    ap.add_argument("--accept", action="store_true", help="rewrite the baseline from the current output")
    ap.add_argument("--samples", default=DEFAULT_SAMPLES)
    ap.add_argument("--baseline", default=DEFAULT_BASELINE)
    args = ap.parse_args(argv)

    metrics, skipped = collect_metrics(args.samples)
    if skipped:
        out(f"skipped (no usable cached classification): {', '.join(skipped)}")
    if args.accept:
        save_baseline(args.baseline, metrics)
        out(f"baseline written: {len(metrics)} designs -> {args.baseline}")
        return 0
    if not os.path.exists(args.baseline):
        out(f"no baseline at {args.baseline}; run with --accept to create it")
        return 2
    lines = diff_metrics(load_baseline(args.baseline), metrics)
    for line in lines:
        out(line)
    out(f"{len(metrics)} designs compared, {len(lines)} difference(s)")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
