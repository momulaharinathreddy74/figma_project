"""Deterministic sample values from the model's definitions (PROJECT.md section 22).  No model call, no randomness that
cannot be repeated: every number comes from a seed hashed from (design_id, metric_id, label, time bucket).

Values move gently from one time bucket to the next (a stable base per point plus a small seeded change per bucket), so a
dashboard that refreshes looks alive without jumping.  Consistency rules, applied per design:
  - widgets with the same metric_id share one set of values (the first chart / donut / table spec defines them);
  - a KPI with the metric_id of a chart or table equals the total of that chart (its first numeric column for a table);
  - donut segments add up to exactly 100.
Rows for metric_values: {design_id, metric_id, label, value}.  Labels: a category / time label / segment for charts,
"total" and "change_pct" for a KPI, "<row>|<column>" (row 1, 2, ...) for the numeric columns of a table.
"""
import datetime as dt
import hashlib
import math
import os
import time

from .schema import DonutSpec, KpiSpec, SeriesSpec, TableSpec

STEP_NOISE = 0.04            # share of the range a value moves at random per time bucket
DRIFT = 0.05                 # share of the range of the slow wave every value follows
TABLE_RANGES = {"number": (10, 1000), "percent": (0, 100), "currency": (100, 10000)}
TREND_SLOPE = {"up": 0.5, "down": -0.5, "flat": 0.0, "seasonal": 0.0}


def bucket_seconds():
    """Length of one time bucket: MAPPING_REFRESH_MINUTES when set (one bucket per scheduled refresh), else 60 s."""
    try:
        minutes = float(os.getenv("MAPPING_REFRESH_MINUTES") or 0)
    except ValueError:
        minutes = 0
    return max(1, int(minutes * 60)) if minutes > 0 else 60


def time_bucket(now=None):
    return int((time.time() if now is None else now) // bucket_seconds())


def _u(*parts):
    """A repeatable number in [0, 1) from the parts."""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def _round(v, lo, hi, unit=""):
    span = hi - lo
    if unit.strip() == "%" or span < 10:
        return round(v, 1) if span >= 1 else round(v, 3)
    return round(v) if span >= 100 else round(v, 1)


def _moving(seed, base_frac, lo, hi, bucket):
    """base_frac (0..1 inside the range) plus a slow wave and a small per-bucket step, clamped to the range."""
    wave = DRIFT * math.sin(bucket / 7.0 + 2 * math.pi * _u(*seed, "phase"))
    step = STEP_NOISE * (2 * _u(*seed, bucket) - 1)
    return lo + min(max(base_frac + wave + step, 0.0), 1.0) * (hi - lo)


# ---------------------------------------------------------------------------
# Time axis labels
# ---------------------------------------------------------------------------

def time_labels(granularity, count, bucket):
    """The last `count` periods up to the time of `bucket`, oldest first: "Nov 14", "14:00", "W46", "Nov", "Q4 2026", "2026"."""
    end = dt.datetime.fromtimestamp(bucket * bucket_seconds(), tz=dt.timezone.utc)
    out = []
    for back in range(count - 1, -1, -1):
        if granularity == "hour":
            out.append((end - dt.timedelta(hours=back)).strftime("%H:00"))
        elif granularity == "day":
            d = end - dt.timedelta(days=back)
            out.append(f"{d:%b} {d.day}")
        elif granularity == "week":
            out.append(f"W{(end - dt.timedelta(weeks=back)).isocalendar()[1]}")
        elif granularity == "month":
            m = end.year * 12 + end.month - 1 - back
            out.append(dt.date(m // 12, m % 12 + 1, 1).strftime("%b"))
        elif granularity == "quarter":
            q = end.year * 4 + (end.month - 1) // 3 - back
            out.append(f"Q{q % 4 + 1} {q // 4}")
        else:
            out.append(str(end.year - back))
    seen = {}                                   # keep labels unique (e.g. 13 months: "Nov" twice)
    for i, label in enumerate(out):
        if label in seen:
            out[i] = f"{label} {i + 1}"
        seen[label] = True
    return out


# ---------------------------------------------------------------------------
# One spec -> {label: value}
# ---------------------------------------------------------------------------

def series_labels(spec: SeriesSpec, bucket):
    return list(spec.categories) if spec.categories else time_labels(spec.time_axis.granularity, spec.time_axis.count, bucket)


def series_values(design_id, spec: SeriesSpec, bucket):
    labels = series_labels(spec, bucket)
    n = len(labels)
    out = {}
    for i, label in enumerate(labels):
        pos = i / max(n - 1, 1)
        if spec.trend == "seasonal":
            shape = 0.5 + 0.25 * math.sin(2 * math.pi * pos)
        else:
            shape = 0.5 + TREND_SLOPE[spec.trend] * (pos - 0.5)
        key = (design_id, spec.metric_id, label if spec.categories else i)   # time points keep their seed by position
        base = 0.65 * shape + 0.35 * _u(*key, "base") if spec.time_axis else 0.2 + 0.7 * _u(*key, "base")
        if spec.categories and spec.trend != "flat":
            base = 0.5 * base + 0.5 * shape
        out[label] = _round(_moving(key, base, spec.value_min, spec.value_max, bucket), spec.value_min, spec.value_max, spec.unit)
    return out


def donut_values(design_id, spec: DonutSpec, bucket):
    w = [0.4 + _u(design_id, spec.metric_id, s, "base") + 0.15 * (2 * _u(design_id, spec.metric_id, s, bucket) - 1)
         for s in spec.segments]
    total = sum(w)
    shares = [round(x / total * 100, 1) for x in w]
    big = shares.index(max(shares))
    shares[big] = round(shares[big] + 100 - sum(shares), 1)             # exactly 100 after rounding
    return dict(zip(spec.segments, shares))


def kpi_values(design_id, spec: KpiSpec, bucket, total=None):
    if total is None:
        key = (design_id, spec.metric_id, "total")
        total = _round(_moving(key, 0.25 + 0.5 * _u(*key, "base"), spec.value_min, spec.value_max, bucket),
                       spec.value_min, spec.value_max, spec.unit)
    lo, hi = spec.change_pct_range
    key = (design_id, spec.metric_id, "change_pct")
    change = lo + (hi - lo) * min(max(_u(*key, "base") + 0.1 * (2 * _u(*key, bucket) - 1), 0.0), 1.0)
    return {"total": total, "change_pct": round(change, 1)}


def table_values(design_id, spec: TableSpec, bucket):
    """Numeric cells only ("<row>|<column>"); text and date cells are made by table_cells at fill time."""
    out = {}
    for c in spec.columns:
        if c.type not in TABLE_RANGES:
            continue
        lo, hi = TABLE_RANGES[c.type]
        col_base = 0.3 + 0.5 * _u(design_id, spec.metric_id, c.name, "base")
        for r in range(1, spec.row_count + 1):
            key = (design_id, spec.metric_id, r, c.name)
            ranked = col_base * (1 - 0.6 * (r - 1) / max(spec.row_count, 1))    # first rows larger: tables are often ranked
            out[f"{r}|{c.name}"] = _round(_moving(key, ranked + 0.1 * _u(*key, "base"), lo, hi, bucket), lo, hi,
                                          "%" if c.type == "percent" else "")
    return out


# ---------------------------------------------------------------------------
# A whole design
# ---------------------------------------------------------------------------

def _total(spec, values):
    if isinstance(spec, SeriesSpec):
        return round(sum(values.values()), 2)
    if isinstance(spec, TableSpec):
        first = next((c.name for c in spec.columns if c.type in ("number", "currency")), None)
        return round(sum(v for k, v in values.items() if first and k.endswith("|" + first)), 2) if first else None
    return None


def generate_design(design_id, specs, bucket=None):
    """specs: the specs of one design (any order; one per mapped widget).  -> {metric_id: {label: value}}."""
    bucket = time_bucket() if bucket is None else bucket
    groups = {}
    for s in specs:
        groups.setdefault(s.metric_id, []).append(s)
    out = {}
    for metric_id, group in groups.items():
        primary = next((s for s in group if not isinstance(s, KpiSpec)), None)
        values = {}
        if isinstance(primary, SeriesSpec):
            values = series_values(design_id, primary, bucket)
        elif isinstance(primary, DonutSpec):
            values = donut_values(design_id, primary, bucket)
        elif isinstance(primary, TableSpec):
            values = table_values(design_id, primary, bucket)
        kpi = next((s for s in group if isinstance(s, KpiSpec)), None)
        if kpi is not None:
            values.update(kpi_values(design_id, kpi, bucket, total=_total(primary, values) if primary else None))
        out[metric_id] = values
    return out


def to_rows(design_id, metrics):
    return [{"design_id": str(design_id), "metric_id": m, "label": str(label), "value": float(v)}
            for m, vals in metrics.items() for label, v in vals.items()]


def insert_values(db, design_id, metrics):
    """One insert (one now() for the whole batch, so the batch is read back together).  -> the rows written."""
    rows = to_rows(design_id, metrics)
    if rows:
        db.table("metric_values").insert(rows).execute()
    return rows
