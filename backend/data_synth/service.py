"""Mapping operations shared by the routes in main.py and the scheduler (PROJECT.md section 22).  Every function takes the
Supabase client, so tests pass an in-memory one."""
import datetime as dt

from pydantic import TypeAdapter

from . import generate as gen
from .infer import load_cached_any, mapping_for
from .schema import Spec
from .store import latest_values, load_mapped, mapping_rows

SPEC = TypeAdapter(Spec)
LOW_CONFIDENCE = 0.6
NOTICE = "All values are generated sample data, not real data."


def _specs(rows):
    return [SPEC.validate_python(r["definition"]) for r in rows]


# ---------------------------------------------------------------------------
# Time step: a refresh always appends a NEW step
# ---------------------------------------------------------------------------

def _parse_ts(ts):
    return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def last_refreshed(db, design_id):
    rows = (db.table("metric_values").select("ts").eq("design_id", str(design_id))
            .order("ts", desc=True).limit(1).execute().data or [])
    return rows[0]["ts"] if rows else None


def next_bucket(db, design_id, now=None):
    """The current time bucket, or one past the last bucket values were made for, whichever is later: every Generate data
    or Refresh is a new time step, even several within one bucket.  The last bucket is stored in mapping_runs (the time of
    the last write is the fallback: a bucket can run ahead of the clock, so the write time alone is not enough)."""
    current = gen.time_bucket(now)
    rows = db.table("mapping_runs").select("bucket").eq("design_id", str(design_id)).limit(1).execute().data or []
    last_bucket = rows[0].get("bucket") if rows else None
    if last_bucket is None:
        last = last_refreshed(db, design_id)
        if last is None:
            return current
        last_bucket = int(_parse_ts(last).timestamp() // gen.bucket_seconds())
    return max(current, int(last_bucket) + 1)


# ---------------------------------------------------------------------------
# Step status (mapping_runs): when Understand, Generate data and Map to design last ran
# ---------------------------------------------------------------------------

DEFAULT_STEPS = 12
STATUS_KEYS = ("understood_at", "generated_at", "applied_at", "steps")


class NotUnderstood(LookupError):
    """Generate data before Understand: there are no definitions."""


class NoValues(LookupError):
    """Map to design before Generate data: there are no values."""


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def get_status(db, design_id):
    """-> {understood_at, generated_at, applied_at, steps}; all None for a design that never ran a step."""
    rows = db.table("mapping_runs").select("*").eq("design_id", str(design_id)).limit(1).execute().data or []
    row = rows[0] if rows else {}
    return {k: row.get(k) for k in STATUS_KEYS}


def mark(db, design_id, **fields):
    """Record that steps ran (only the given fields change)."""
    db.table("mapping_runs").upsert({"design_id": str(design_id), **fields, "updated_at": _now()},
                                    on_conflict="design_id").execute()


def _took(t0):
    return round((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() * 1000)


# ---------------------------------------------------------------------------
# Step 1: Understand (the model describes one metric per widget; no numbers)
# ---------------------------------------------------------------------------

def save_mapping(db, design_id, context, mapping):
    """Write one widget_metric_map row per mapped widget.  Rows a person reviewed are kept as they are; rows of widgets the
    model no longer maps are removed (unless reviewed).  -> (saved rows, kept reviewed widget ids)."""
    design_id = str(design_id)
    by_id = {w["widget_id"]: w for w in context["widgets"] if w.get("widget_id")}
    existing = {r["widget_id"]: r for r in mapping_rows(db, design_id)}
    reviewed = {wid for wid, r in existing.items() if r.get("reviewed")}
    rows = []
    for m in mapping.widgets:
        if m.widget_id in reviewed:
            continue
        w = by_id[m.widget_id]
        rows.append({"design_id": design_id, "widget_id": m.widget_id, "tile_id": w.get("tile_id"),
                     "metric_id": m.spec.metric_id, "label": w.get("label"), "widget_type": w.get("widget_type"),
                     "definition": m.spec.model_dump(mode="json"), "confidence": m.spec.confidence, "reviewed": False})
    if rows:
        db.table("widget_metric_map").upsert(rows, on_conflict="design_id,widget_id").execute()
    mapped_now = {m.widget_id for m in mapping.widgets}
    for wid, r in existing.items():
        if wid not in mapped_now and not r.get("reviewed"):
            db.table("widget_metric_map").delete().eq("design_id", design_id).eq("widget_id", wid).execute()
    return rows, sorted(reviewed & set(by_id))


def understand(db, design_id, context, key, refresh_cache=False, client=None):
    """context -> the model (cached per design hash + classifier version unless refresh_cache) -> widget_metric_map.
    No values are written.  -> {domain, model: "fresh"|"cached", cached, mapped, saved, kept_reviewed, took_ms}"""
    t0 = dt.datetime.now(dt.timezone.utc)
    mapping, model = mapping_for(design_id, context, key, refresh=refresh_cache, client=client)
    saved, kept = save_mapping(db, design_id, context, mapping)
    mark(db, design_id, understood_at=_now())
    return {"domain": mapping.domain, "model": model, "cached": model == "cached", "mapped": len(mapping.widgets),
            "saved": len(saved), "kept_reviewed": kept, "took_ms": _took(t0)}


def correct(db, design_id, widget, definition, now=None):
    """A person's definition for one widget: validated, saved as reviewed, that metric generated again.  Both the
    definitions and the values changed, so Understand and Generate data count as just run and Map to design is outdated.
    widget: the context entry ({widget_id, tile_id, label, widget_type}).  Raises pydantic ValidationError."""
    spec = SPEC.validate_python(definition)
    row = {"design_id": str(design_id), "widget_id": widget["widget_id"], "tile_id": widget.get("tile_id"),
           "metric_id": spec.metric_id, "label": widget.get("label"), "widget_type": widget.get("widget_type"),
           "definition": spec.model_dump(mode="json"), "confidence": spec.confidence, "reviewed": True}
    db.table("widget_metric_map").upsert(row, on_conflict="design_id,widget_id").execute()
    written = refresh(db, design_id, now, metric_ids={spec.metric_id}, mark_generated=False)
    stamp = _now()
    status = get_status(db, design_id)
    fields = {"understood_at": stamp}
    if status["generated_at"]:                      # values existed: they are current again for this metric
        fields["generated_at"] = stamp
    mark(db, design_id, **fields)
    return row, written


# ---------------------------------------------------------------------------
# Step 2: Generate data (Python only) and Refresh (the next time step)
# ---------------------------------------------------------------------------

def with_steps(specs, steps):
    """Time-axis series get `steps` points; category charts, donuts, tables and KPIs are unchanged."""
    out = []
    for s in specs:
        if getattr(s, "time_axis", None) is not None and steps:
            s = s.model_copy(update={"time_axis": s.time_axis.model_copy(update={"count": int(steps)})})
        out.append(s)
    return out


def refresh(db, design_id, now=None, metric_ids=None, steps=None, mark_generated=True):
    """Append the next time step of values for every mapped metric of the design (or only `metric_ids`, with the specs
    that share them so the consistency rules hold).  steps: points per time series (default: the design's last setting,
    else 12).  -> rows written."""
    rows = mapping_rows(db, design_id)
    if not rows:
        return []
    steps = steps or get_status(db, design_id)["steps"] or DEFAULT_STEPS
    specs = with_steps(_specs(rows), steps)
    bucket = next_bucket(db, design_id, now)
    metrics = gen.generate_design(str(design_id), specs, bucket=bucket)
    if metric_ids is not None:
        metrics = {m: v for m, v in metrics.items() if m in metric_ids}
    written = gen.insert_values(db, design_id, metrics)
    if written:
        mark(db, design_id, bucket=bucket, **({"generated_at": _now(), "steps": int(steps)} if mark_generated else {}))
    return written


def generate_values(db, design_id, steps=DEFAULT_STEPS, now=None):
    """Step 2: values for every stored definition.  Raises NotUnderstood when Understand never ran.
    -> {metrics, rows_written, steps, took_ms}"""
    t0 = dt.datetime.now(dt.timezone.utc)
    if not mapping_rows(db, design_id):
        raise NotUnderstood("Run Understand first: this design has no metric definitions yet.")
    written = refresh(db, design_id, now, steps=steps)
    return {"metrics": len({r["metric_id"] for r in written}), "rows_written": len(written), "steps": int(steps),
            "took_ms": _took(t0)}


# ---------------------------------------------------------------------------
# Step 3: Map to design (the page is built in main.py with the stored classification)
# ---------------------------------------------------------------------------

def values_for_page(db, design_id):
    """-> {widget_id: {definition, metric_id, values}} for generator.service.generate(synthetic=...).
    Raises NotUnderstood / NoValues when an earlier step is missing."""
    if not mapping_rows(db, design_id):
        raise NotUnderstood("Run Understand first: this design has no metric definitions yet.")
    if last_refreshed(db, design_id) is None:
        raise NoValues("Generate data first: this design has no values yet.")
    return load_mapped(db, design_id)


def preview(values, n=4):
    """{"North": 92, "South": 88, ...} -> "North 92, South 88, … (+2)"."""
    items = list(values.items())
    text = ", ".join(f"{k.replace('|', ' · ')} {v:g}" for k, v in items[:n])
    return text + (f", … (+{len(items) - n})" if len(items) > n else "")


def bindings(mapped, generated):
    """[{widget_id, tile_id, metric_id, values_preview}] for the widgets the page was filled with."""
    tile_of = {wid: t.get("tile_id") for t in (generated.get("layout") or []) for wid in t.get("widget_ids") or []}
    filled = set(((generated.get("report") or {}).get("sample_data") or {}).get("widget_ids") or [])
    return [{"widget_id": wid, "tile_id": tile_of.get(wid), "metric_id": m["metric_id"],
             "values_preview": preview(_own_values(m["definition"], m["values"]))}
            for wid, m in mapped.items() if wid in filled]


def mark_applied(db, design_id):
    mark(db, design_id, applied_at=_now())


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

KPI_LABELS = ("total", "change_pct")


def _own_values(definition, values):
    """The values a widget shows: total and change for a KPI; the points (not the KPI's total) for anything else."""
    if (definition or {}).get("kind") == "kpi":
        return {k: values[k] for k in KPI_LABELS if k in values}
    return {k: v for k, v in values.items() if k not in KPI_LABELS}


def design_view(db, design_id, name, context=None, generated=None):
    """GET /designs/{id}/mapping: the domain, and every mapped widget with its definition and latest values.
    context / generated (when the design is classified) add the tile title and the widgets that are not mapped."""
    mapped = load_mapped(db, design_id)
    rows = {r["widget_id"]: r for r in mapping_rows(db, design_id)}
    titles = {}
    for t in ((generated or {}).get("layout") or []):
        for wid in t.get("widget_ids") or []:
            titles[wid] = t.get("title") or " + ".join(t.get("widget_types") or [])
    widgets = []
    for wid, r in rows.items():
        values = _own_values(r["definition"], mapped.get(wid, {}).get("values") or {})
        widgets.append({"widget_id": wid, "tile_id": r.get("tile_id"), "tile_title": titles.get(wid),
                        "label": r.get("label"), "widget_type": r.get("widget_type"), "metric_id": r["metric_id"],
                        "definition": r["definition"], "confidence": r.get("confidence"), "reviewed": bool(r.get("reviewed")),
                        "low_confidence": (r.get("confidence") or 0) < LOW_CONFIDENCE and not r.get("reviewed"),
                        "values": [{"label": k, "value": v} for k, v in values.items()]})
    unmapped = [{"widget_id": w["widget_id"], "tile_id": w.get("tile_id"), "tile_title": titles.get(w["widget_id"]),
                 "label": w.get("label"), "widget_type": w.get("widget_type"), "texts": w.get("texts", [])[:6]}
                for w in (context or {}).get("widgets", []) if w.get("widget_id") and w["widget_id"] not in rows]
    order = {wid: i for i, wid in enumerate(w["widget_id"] for w in (context or {}).get("widgets", []) if w.get("widget_id"))}
    widgets.sort(key=lambda w: order.get(w["widget_id"], len(order)))
    cached = load_cached_any(design_id)
    return {"design_id": str(design_id), "design_name": name, "domain": cached.domain if cached else None,
            "notice": NOTICE, "last_refreshed": last_refreshed(db, design_id) if rows else None,
            "status": get_status(db, design_id), "widgets": widgets, "unmapped": unmapped}


def list_view(db, designs):
    """GET /mapping: designs [{id, name, classified?}] -> one status row each."""
    rows = db.table("widget_metric_map").select("design_id,confidence,reviewed").execute().data or []
    by = {}
    for r in rows:
        by.setdefault(str(r["design_id"]), []).append(r)
    out = []
    for d in designs:
        did = str(d["id"])
        rs = by.get(did, [])
        reviewed = sum(1 for r in rs if r.get("reviewed"))
        low = sum(1 for r in rs if (r.get("confidence") or 0) < LOW_CONFIDENCE and not r.get("reviewed"))
        cached = load_cached_any(did) if rs else None
        out.append({"design_id": did, "name": d.get("name"), "classified": d.get("classified"),
                    "status": "not_mapped" if not rs else ("reviewed" if reviewed == len(rs) else "mapped"),
                    "mapped": len(rs), "reviewed": reviewed, "low_confidence": low,
                    "domain": cached.domain if cached else None,
                    "last_refreshed": last_refreshed(db, did) if rs else None})
    return out


def latest(db, metric_id, design_id=None):
    return latest_values(db, metric_id, design_id)


def mapped_designs(db):
    rows = db.table("widget_metric_map").select("design_id").execute().data or []
    return sorted({str(r["design_id"]) for r in rows})
