"""Read the mapping and the latest generated values back from Supabase (PROJECT.md section 22)."""

MAX_ROWS = 2000


def latest_values(db, metric_id, design_id=None):
    """-> {label: value} of the newest batch (the rows sharing the newest ts), in the order they were written."""
    q = db.table("metric_values").select("id,label,value,ts").eq("metric_id", metric_id)
    if design_id is not None:
        q = q.eq("design_id", str(design_id))
    rows = q.order("ts", desc=True).limit(MAX_ROWS).execute().data or []
    if not rows:
        return {}
    newest = rows[0]["ts"]
    batch = sorted((r for r in rows if r["ts"] == newest), key=lambda r: r["id"])
    return {r["label"]: r["value"] for r in batch}


def mapping_rows(db, design_id):
    return db.table("widget_metric_map").select("*").eq("design_id", str(design_id)).execute().data or []


def load_mapped(db, design_id):
    """-> {widget_id: {"definition", "metric_id", "values"}} for every mapped widget of the design (values {} when none)."""
    cache, out = {}, {}
    for r in mapping_rows(db, design_id):
        mid = r["metric_id"]
        if mid not in cache:
            cache[mid] = latest_values(db, mid, design_id)
        out[r["widget_id"]] = {"definition": r["definition"], "metric_id": mid, "values": cache[mid]}
    return out


# Every column the code reads or writes, per table (setup_supabase.sql, "Mapping and sample data").
REQUIRED_COLUMNS = {
    "widget_metric_map": ["id", "design_id", "widget_id", "tile_id", "metric_id", "label", "widget_type", "definition",
                          "confidence", "reviewed", "created_at"],
    "metric_values": ["id", "design_id", "metric_id", "label", "value", "ts"],
    "mapping_runs": ["design_id", "understood_at", "generated_at", "applied_at", "steps", "bucket", "updated_at"],
}


def missing_schema(db):
    """-> {table: [missing columns]} (a missing table lists all its columns); {} when everything is there.  Each probe is a
    one-row select, so nothing is written; the probes run in parallel so the answer comes back in about one round trip."""
    from concurrent.futures import ThreadPoolExecutor

    def ok(table, cols):
        try:
            db.table(table).select(",".join(cols)).limit(1).execute()
            return True
        except Exception:
            return False

    probes = [(t, [c]) for t, cols in REQUIRED_COLUMNS.items() for c in cols]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda p: ok(*p), probes))
    out = {}
    for (table, [col]), good in zip(probes, results):
        if not good:
            out.setdefault(table, []).append(col)
    return out


def schema_text(missing):
    """{"widget_metric_map": ["label", "widget_type"]} -> "widget_metric_map.label, widget_type"."""
    return "; ".join(f"{t}.{', '.join(cols)}" for t, cols in missing.items())
