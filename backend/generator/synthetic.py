"""Fill widgets with generated sample values (?data=synthetic; PROJECT.md section 22).

apply_synthetic(page, report, mapped) rewrites, in place, only the widgets that have a mapping:
  mapped = {widget_id: {"definition": {...data_synth.schema spec...}, "values": {label: value}}}
  - series (bar / line) and donut widgets: dataRequest.staticData[0].data = the metric's labels and values, in order
  - KPI widgets: staticData = [{"label": "total", ...}]; the headline number in the annotations is rewritten in its own
    style ("$128.4k" -> "$131.9k") and a change line ("+6.2% vs last month") gets the generated change
  - tables: rows rebuilt from the definition (text and date cells made here, numbers from the values)
Each filled widget gets value_sources[widget_id] = "synthetic", and report["sample_data"] carries NOTICE.
Without a mapping (the default) nothing here runs, so the page is exactly what it was.
"""
import datetime as dt
import re

from .chart_values import parse_number

SOURCE = "synthetic"
NOTICE = "All values are generated sample data, not real data."
_FMT = re.compile(r"^([^\d\-−]*?)(-?[\d.,]+)\s*([kKmMbB]?)(%?)(.*)$", re.S)
_MULT = {"": 1.0, "k": 1e3, "m": 1e6, "b": 1e9}
_CHANGE = re.compile(r"^\s*([+\-−▲▼↑↓]\s?)(\d[\d.,]*)\s*(%|pts?\b)", re.I)       # a sign or arrow is required


def format_like(original, value):
    """value written the way original is: '$128.4k' -> '$131.9k', '9,820' -> '9,311', '41%' -> '43%', '$13.07' -> '$12.50'."""
    m = _FMT.match(str(original).strip())
    if not m:
        return format_plain(value)
    pre, num, mult, pct, post = m.groups()
    decimals = len(num.split(".")[1]) if "." in num else 0
    scaled = value / _MULT[mult.lower()]
    body = f"{scaled:,.{decimals}f}" if "," in num or abs(scaled) >= 10000 else f"{scaled:.{decimals}f}"
    return f"{pre}{body}{mult}{pct}{post}"


def format_plain(v, unit=""):
    unit = (unit or "").strip()
    body = f"{v:,.0f}" if abs(v) >= 100 else f"{v:g}"
    if unit in ("$", "€", "£"):
        return unit + body
    if unit == "%":
        return body + "%"
    return f"{body} {unit}" if unit and len(unit) <= 3 else body


def change_like(original, pct):
    """'+6.2% vs last month' with pct -1.4 -> '-1.4% vs last month'; '▲ 1.9 pts …' keeps its arrows the right way round."""
    m = _CHANGE.match(original)
    if not m:
        return None
    sign = m.group(1).strip()
    if sign in ("▲", "▼"):
        new_sign = ("▲" if pct >= 0 else "▼") + (" " if m.group(1).endswith(" ") else "")
    elif sign in ("↑", "↓"):
        new_sign = "↑" if pct >= 0 else "↓"
    else:
        new_sign = "+" if pct >= 0 else "-"
    decimals = len(m.group(2).split(".")[1]) if "." in m.group(2) else 1
    return original[:m.start(1)] + new_sign + f"{abs(pct):.{decimals}f}" + original[m.end(2):]


def _static(widget):
    sd = (widget.get("dataRequest") or {}).get("staticData") or []
    return sd[0] if sd else None


def _items(widget):
    return [it for g in (widget.get("annotations") or {}).get("groups", []) for it in g.get("items", []) if it.get("text")]


def _fill_kpi(widget, values):
    total = values.get("total")
    if total is None:
        return False
    nums = [it for it in _items(widget) if parse_number(it["text"]) is not None]
    head = max(nums, key=lambda it: float(it.get("fontSize") or 0)) if nums else None
    if head is not None:
        head["text"] = format_like(head["text"], total)
    change = values.get("change_pct")
    if change is not None:
        for it in _items(widget):
            if it is head:
                continue
            new = change_like(it["text"], change)
            if new is not None:
                it["text"] = new
                break
    _static(widget)["data"] = [{"label": "total", "value": total}]
    return True


def _cell(col, row, values, today):
    if col["type"] == "text":
        return f"{col['name']} {row}"
    if col["type"] == "date":
        return (today - dt.timedelta(days=row - 1)).isoformat()
    v = values.get(f"{row}|{col['name']}")
    if v is None:
        return ""
    if col["type"] == "percent":
        return f"{v:g}%"
    return format_plain(v, col.get("unit") or ("$" if col["type"] == "currency" else ""))


def _fill_table(widget, spec, values):
    table = widget.get("table")
    cols = spec.get("columns") or []
    if table is None or not cols:
        return False
    headers = table.get("columns") or []
    if len(headers) != len(cols):                   # the design's own headers when they line up, else the definition's
        table["columns"] = [c["name"] for c in cols]
    today = dt.date.today()
    table["rows"] = [[_cell(c, r, values, today) for c in cols] for r in range(1, int(spec.get("row_count") or 0) + 1)]
    _static(widget)["data"] = [{"label": k, "value": v} for k, v in values.items()]
    return True


def _ordered(spec, values):
    order = spec.get("categories") or spec.get("segments") or [k for k in values if k not in ("total", "change_pct")]
    return [{"label": k, "value": values[k]} for k in order if k in values]


def apply_synthetic(page, report, mapped):
    """-> the widget ids that were filled."""
    done = []
    for w in page.get("widgets", []):
        m = mapped.get(w.get("widgetId"))
        if not m or not m.get("values") or _static(w) is None:
            continue
        spec, values = m["definition"], m["values"]
        kind = spec.get("kind")
        if kind == "kpi":
            ok = _fill_kpi(w, values)
        elif kind in ("series", "donut"):
            data = _ordered(spec, values)
            ok = bool(data)
            if ok:
                _static(w)["data"] = data
        elif kind == "table":
            ok = _fill_table(w, spec, values)
        else:
            ok = False
        if ok:
            report.setdefault("value_sources", {})[w["widgetId"]] = SOURCE
            done.append(w["widgetId"])
    if done:
        report["sample_data"] = {"notice": NOTICE, "widget_ids": done}
    return done
