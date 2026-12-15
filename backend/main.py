import json
import os
import threading
import time
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from supabase import create_client, Client
import figma_rest
from normalizer import normalize_figma_document
import regroup
import classify_cache
import run_summary
from generator.package import (build_zip, plan_entries, plan_problems, relative_target, summary_row,
                               validate_shared, validate_target, default_target, write_page, DEFAULT_OUT)
from classifier import CLASSIFIER_VERSION, definitions_hash, classify_design as split_and_classify
from generator.service import generate as generate_page
from data_synth.store import load_mapped
from data_synth import scheduler as mapping_scheduler, service as mapping
from data_synth.context import build_context
from data_synth.infer import InferenceError, MissingKey, cache_key as mapping_cache_key

load_dotenv()


# -------------------------
# Supabase configuration
# -------------------------

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
SUPABASE_TABLE = os.getenv("SUPABASE_TABLE") or "designs_new"     # the table the designs live in

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("Supabase credentials are missing")


supabase: Client = create_client(
    SUPABASE_URL,
    SUPABASE_KEY
)


# -------------------------
# FastAPI
# -------------------------

app = FastAPI()


# -------------------------
# Request structure
# -------------------------

class DesignData(BaseModel):
    name: str
    figma_node_id: str
    design_json: dict


def _with_state(row: dict) -> dict:
    """A design row plus where it stands: `last_run` (the saved summary of its last generate, or null) and
    `classified` (a classifier result stored for the current CLASSIFIER_VERSION).  Reads two small files; nothing is
    classified or generated."""
    return {**row, "last_run": run_summary.load(row["id"]),
            "classified": classify_cache.has_current(row["id"], CLASSIFIER_VERSION, definitions_hash())}


# -------------------------
# Static files
# -------------------------

app.mount(
    "/static",
    StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")),
    name="static",
)


# The built front end (frontend/, `npm run build`): the landing site at / and the Vista UI at /app are one single-page
# app, so every path that is not an API route or a real file in frontend/dist answers index.html (mount_frontend, called
# at the very end of this module so it never shadows a route).
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "dist")


class ApiPrefixMiddleware:
    """Every route also answers under /api (/api/designs is /designs), the one prefix the front end calls.  The bare
    paths stay for the old dashboard page and the tests.  A request that came in through /api is flagged so that an
    unknown /api path is a 404 and never the single-page app's index.html."""

    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            path = scope["path"]
            if path == "/api" or path.startswith("/api/"):
                scope = dict(scope, path=path[4:] or "/", raw_path=(scope.get("raw_path") or b"")[4:] or b"/", api_prefix=True)
        await self.application(scope, receive, send)


app.add_middleware(ApiPrefixMiddleware)


def mount_frontend(application, directory: str = FRONTEND_DIST) -> bool:
    """Serve the built front end: /assets from dist/assets, and a catch-all that returns the real file under dist/ if
    there is one (favicon, robots.txt) and index.html otherwise, for the router in the browser to handle.  Returns
    False (and adds nothing) when the folder is missing."""
    if not os.path.isdir(directory):
        return False
    root = os.path.realpath(directory)
    index = os.path.join(root, "index.html")
    if os.path.isdir(os.path.join(root, "assets")):
        application.mount("/assets", StaticFiles(directory=os.path.join(root, "assets")), name="assets")

    def spa(request: Request, full_path: str = ""):
        if request.scope.get("api_prefix") or full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = os.path.realpath(os.path.join(root, full_path))
        if full_path and candidate.startswith(root + os.sep) and os.path.isfile(candidate):
            return FileResponse(candidate)
        if os.path.splitext(full_path)[1]:                      # a missing file (.js, .png ...), not a page
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(index, media_type="text/html")

    application.add_api_route("/{full_path:path}", spa, methods=["GET", "HEAD"], include_in_schema=False)
    return True


# -------------------------
# Old dashboard UI  (GET /legacy; the app's own screens replaced it)
# -------------------------

@app.get("/legacy", response_class=HTMLResponse, include_in_schema=False)
def home():
    html_path = os.path.join(os.path.dirname(__file__), "static", "dashboard.html")
    return FileResponse(html_path, media_type="text/html")


# -------------------------
# Health check
# -------------------------

SUPABASE_CHECK_SECONDS = 3          # the deep health check stops waiting for Supabase after this long


def _supabase_reachable() -> bool:
    """A one-row read of the designs table, given up after SUPABASE_CHECK_SECONDS.  Runs in a daemon thread so a hung
    request cannot hold up the response (or the shutdown); the reason for a failure is never reported."""
    outcome = {}

    def probe():
        try:
            supabase.table(SUPABASE_TABLE).select("id").range(0, 0).execute()
            outcome["ok"] = True
        except Exception:
            outcome["ok"] = False

    t = threading.Thread(target=probe, daemon=True)
    t.start()
    t.join(SUPABASE_CHECK_SECONDS)
    return outcome.get("ok", False)


@app.on_event("startup")
def _migrate_classify_cache():
    """Stamp cache entries written before the definitions were hashed (no Jev calls)."""
    classify_cache.migrate(definitions_hash())


@app.get("/health")
def health(deep: bool = False):
    """Plain: the app answers {status, message}.  ?deep=true answers {status, supabase, jev_key, classifier_version}:
    whether Supabase answers a one-row read ("ok" / "error"; status follows it), whether JEV_API_KEY is set (true /
    false, never the key) and CLASSIFIER_VERSION.  The classifier is not called.  Always HTTP 200 while the app runs."""
    if not deep:
        return {"status": "ok", "message": "FastAPI is running"}
    reachable = _supabase_reachable()
    try:
        from ml import pipeline
        ml_model = pipeline.model_info()          # None until `python -m ml.train` has run
    except Exception:                             # scikit-learn missing or an unreadable model file
        ml_model = None
    return {"status": "ok" if reachable else "error", "supabase": "ok" if reachable else "error",
            "jev_key": bool(os.getenv("JEV_API_KEY")), "classifier_version": CLASSIFIER_VERSION,
            "classifier_backend": CLASSIFIER_BACKEND, "ml_model": ml_model}


# -------------------------
# Save design
# -------------------------

@app.post("/designs")
def save_design(data: DesignData):

    try:

        record = {
            "name": data.name,
            "figma_node_id": data.figma_node_id,
            "design_json": data.design_json
        }

        response = (
            supabase
            .table(SUPABASE_TABLE)
            .insert(record)
            .execute()
        )

        return {
            "success": True,
            "data": response.data
        }

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )
# -------------------------
# Import from the Figma REST API (the same JSON the plugin saves, see figma_rest.py)
# -------------------------

class FigmaUrlBody(BaseModel):
    url: str
    node_id: Optional[str] = None       # the frame to import, when the URL names none (from POST /figma/frames)
    name: Optional[str] = None          # saved name; default: the frame's name


def _figma_token() -> str:
    token = figma_rest.token_from_env()
    if not token:
        raise HTTPException(status_code=503, detail="FIGMA_TOKEN is not set. Create a personal access token in Figma "
                            "(Settings > Security > Personal access tokens, scope File content: read) and put it in .env.")
    return token


def _canon(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


_ROW_META = ("id", "name", "figma_node_id", "file_name", "page_name", "created_at")


def _insert_design(record: dict, file_key: Optional[str]) -> list:
    """Insert a design row, with the optional `file_key` (the Figma file the frame came from, used later to read its text
    through the REST API).  If the table has no file_key column yet (backend/add_file_key.sql not run) the row is saved
    without it."""
    if file_key:
        try:
            return supabase.table(SUPABASE_TABLE).insert({**record, "file_key": file_key}).execute().data or []
        except Exception as e:
            if "file_key" not in str(e):
                raise
    return supabase.table(SUPABASE_TABLE).insert(record).execute().data or []


def _remember_file_key(row_id, file_key: str) -> None:
    """Fill file_key on a row that was saved before the column existed.  Best effort: a missing column is ignored."""
    try:
        supabase.table(SUPABASE_TABLE).update({"file_key": file_key}).eq("id", row_id).execute()
    except Exception:
        pass


@app.get("/figma/status")
def figma_status():
    """Whether FIGMA_TOKEN is set (true / false, never the token): the URL import needs it."""
    return {"token_set": bool(figma_rest.token_from_env())}


@app.post("/figma/frames")
def figma_frames(body: FigmaUrlBody):
    """The frames of the file a Figma URL points at (every page's top-level frames), to pick the one to import."""
    try:
        key, node = figma_rest.parse_figma_url(body.url)           # a bad link is reported before a missing token
    except figma_rest.FigmaError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    token = _figma_token()
    try:
        pages = figma_rest.fetch_pages(key, token)
    except figma_rest.FigmaError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    return {"success": True, "file_key": key, "file_name": pages["file_name"], "node_id": node,
            "frames": figma_rest.list_frames(pages["pages"])}


@app.post("/figma/import")
def figma_import(body: FigmaUrlBody):
    """Fetch the frame a Figma URL names (?node-id=...) through the REST API, convert it to the plugin's JSON and save it
    as a design, with the same columns the plugin fills (name, figma_node_id, file_name, page_name, extracted_at,
    raw_json).  If the same frame of the same file is already saved with identical JSON no row is added
    ("status": "unchanged"), so a repeated import does not cost a second Jev run.  Needs FIGMA_TOKEN."""
    try:
        figma_rest.parse_figma_url(body.url)                       # a bad link is reported before a missing token
    except figma_rest.FigmaError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    token = _figma_token()
    try:
        got = figma_rest.import_from_url(body.url, token, body.node_id, body.name)
    except figma_rest.FigmaError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    record = got["record"]
    file_key = (got["source"] or {}).get("file_key")
    try:
        same = (supabase.table(SUPABASE_TABLE).select("*").eq("figma_node_id", record["figma_node_id"]).execute().data or [])
        for row in same:
            if row.get("file_name") == record["file_name"] and _canon(row.get("raw_json")) == _canon(record["raw_json"]):
                if file_key and not row.get("file_key"):
                    _remember_file_key(row.get("id"), file_key)
                return {"success": True, "status": "unchanged", "source": got["source"],
                        "data": [{k: row.get(k) for k in _ROW_META}]}
        saved = _insert_design(record, file_key)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"success": True, "status": "created", "source": got["source"],
            "data": [{k: row.get(k) for k in _ROW_META} for row in saved]}


# -------------------------
# Get saved design
# -------------------------

@app.get("/designs/{design_id}")
def get_design(design_id: str):

    try:

        response = (
            supabase
            .table(SUPABASE_TABLE)
            .select("*")
            .eq("id", design_id)
            .execute()
        )

        if not response.data:
            raise HTTPException(
                status_code=404,
                detail="Design not found"
            )

        row = response.data[0]
        if not row.get("design_json") and row.get("raw_json"):
            row["design_json"] = row["raw_json"]       # the plugin's rows keep the tree in raw_json; the API answers design_json either way
        return {
            "success": True,
            "data": _with_state(row)
        }

    except HTTPException:
        raise

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )
# -------------------------
# Get all saved designs
# -------------------------

@app.get("/designs")
def get_all_designs(limit: int = 100, offset: int = 0):
    # List view: metadata only. The full design_json is large (Figma trees),
    # fetch it per design via GET /designs/{id}.
    limit = max(1, min(limit, 500))
    offset = max(0, offset)

    try:

        response = (
            supabase
            .table(SUPABASE_TABLE)
            .select("id,name,figma_node_id,created_at", count="exact")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )

        return {
            "success": True,
            "data": [_with_state(r) for r in response.data],
            "total": response.count          # every saved design, not just this page
        }

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

# -------------------------
# Delete a saved design
# -------------------------

@app.delete("/designs/{design_id}")
def delete_design(design_id: str):
    """Delete a design row and what this backend keeps for it alone: the classifier cache, the last-run summary and
    its pending review-queue items.  Training data (labelled rows, batches, reviewed queue items) is left as it is,
    so a deleted design does not change what the model was or will be trained on.  404 when there is no such row."""
    try:
        found = supabase.table(SUPABASE_TABLE).select("id").eq("id", design_id).execute().data
        if not found:
            raise HTTPException(status_code=404, detail="Design not found")
        deleted = supabase.table(SUPABASE_TABLE).delete().eq("id", design_id).execute().data
        if not deleted:
            # PostgREST answers 200 with no rows when Row Level Security has no DELETE policy for this key, so the
            # row is still there.  Say so instead of reporting a delete that did not happen.
            raise HTTPException(status_code=403, detail=(
                f"Supabase did not delete the design: the {SUPABASE_TABLE} table has no DELETE policy for this key. "
                "Run backend/allow_delete.sql in the Supabase SQL editor, then try again."))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    try:
        from feedback import queue as fb_queue
        queued = fb_queue.drop_design(design_id)
    except Exception:                             # the ML extras are optional; the row is gone either way
        queued = 0
    return {"success": True, "id": design_id,
            "removed": {"classify_cache": classify_cache.remove(design_id), "last_run": run_summary.remove(design_id),
                        "queue_items": queued}}


def _with_design_json(row: dict) -> dict:
    """Saved rows keep the Figma tree in `design_json` (this backend's POST /designs, the old plugin) or in
    `raw_json` (the plugin's newer schema: {document, styles, components, schemaVersion, ...}).  Make the row
    answer to `design_json` either way; 422 when it has neither."""
    if not row.get("design_json"):
        if not row.get("raw_json"):
            raise HTTPException(status_code=422, detail="This design row has neither design_json nor raw_json.")
        row["design_json"] = row["raw_json"]
    return row


@app.post("/designs/{design_id}/normalize")
def normalize_design(design_id: str):

    try:

        # Get design from Supabase
        response = (
            supabase
            .table(SUPABASE_TABLE)
            .select("*")
            .eq("id", design_id)
            .execute()
        )

        if not response.data:

            raise HTTPException(
                status_code=404,
                detail="Design not found"
            )

        design = _with_design_json(response.data[0])

        # Get raw Figma JSON
        raw_json = design["design_json"]

        # normalize_figma_document runs prune_internal_metadata + the
        # _assert_no_internal_keys guard — never call normalize_node directly.
        normalized_json = normalize_figma_document(regroup.prepare(raw_json)[0])

        return {
            "success": True,
            "design_id": design_id,
            "normalized_design": normalized_json
        }

    except HTTPException:
        raise

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )
# -------------------------
# Shared pipeline helpers (classify + generate use the same path)
# -------------------------

def _fetch_design_row(design_id: str) -> dict:
    """The saved design row (with design_json); 404 when the id is unknown."""
    response = (
        supabase
        .table(SUPABASE_TABLE)
        .select("*")
        .eq("id", design_id)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=404, detail="Design not found")
    return _with_design_json(response.data[0])


# Where components and their labels come from.
#   "jev"     Jev finds the components (normalizer + top-down split) and labels them: the path before a model exists.
#   "jev_ml"  Jev finds the components, the trained model labels them (ml/pipeline.relabel_jev_result): after training.
#   "auto"    "jev_ml" when a trained model exists, else "jev" (the default).
#   "ml"      the rule-based extractor (ml/extractor.py) finds the components and the trained model labels them.
#   "labels"  the same extractor, with the stored labels of ml/data/labels/<design_id>.csv as the labeller.
# CLASSIFIER_BACKEND sets the default; ?classifier= overrides it.
CLASSIFIER_BACKENDS = ("auto", "jev", "jev_ml", "ml", "labels")
CLASSIFIER_BACKEND = os.getenv("CLASSIFIER_BACKEND", "auto")


def _has_model() -> bool:
    try:
        from ml import pipeline
        return pipeline.model_info() is not None
    except Exception:                             # scikit-learn missing or an unreadable model file
        return False


def _backend(name: Optional[str]) -> str:
    name = name or CLASSIFIER_BACKEND
    if name not in CLASSIFIER_BACKENDS:
        raise HTTPException(status_code=422, detail=f"classifier must be one of {', '.join(CLASSIFIER_BACKENDS)}")
    if name == "auto":
        return "jev_ml" if _has_model() else "jev"
    return name


def _ml_errors(fn):
    """Run an ML-backed step; a model from another extractor version is a 409, no model yet a 503."""
    from ml import pipeline          # imported late: scikit-learn is only needed for the ML backends
    try:
        return fn(pipeline)
    except pipeline.ExtractorMismatch as e:
        raise HTTPException(status_code=409, detail=str(e))
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="No trained model yet: run `python -m ml.train` in backend/ "
                                                    f"(expected {pipeline.MODEL_PATH}).")


def _classify_extracted(backend: str, design_id: str, raw_json: dict) -> dict:
    """Extractor + (trained model | stored labels) -> classify_design()'s {"widgets", "parts", "skeleton"}.
    Deterministic and fast, so nothing is cached: a retrain or a new label file takes effect on the next call."""
    if backend == "ml":
        return _ml_errors(lambda p: p.classify_design_ml(raw_json, design_id=design_id))
    return _ml_errors(lambda p: p.classify_design_from_labels(raw_json, design_id))


def _classify_raw(raw_json: dict) -> dict:
    """normalize -> classify (calls Jev); returns classify_design()'s {"widgets", "parts", "skeleton"}."""
    if not os.getenv("JEV_API_KEY"):
        raise HTTPException(status_code=500, detail="JEV_API_KEY is not set")
    normalized = normalize_figma_document(raw_json, max_depth=8)
    return split_and_classify(normalized, raw_document=raw_json)


def _classify_cached(design_id: str, raw_json: dict, reclassify: bool = False, backend: Optional[str] = None):
    """Use a stored classifier result when its design id, design-JSON hash and CLASSIFIER_VERSION
    match; otherwise call Jev.  Returns (result, status, token): status is "cached", "fresh" or
    "fresh (cache outdated)"; token is what _remember() needs to store a fresh result (None if cached).
    The "ml" and "labels" backends skip the cache and answer with that backend's name as the status.
    "jev_ml" caches only Jev's part (which nodes are components, stored here at once) and labels them with the
    model on every call, so a retrain takes effect without calling Jev again; its status is "<Jev status> + ml"."""
    backend = _backend(backend)
    if backend == "jev_ml":
        jev_result, status, token = _jev_cached(design_id, raw_json, reclassify)
        if jev_result["widgets"]:                  # an empty classification is never cached
            _remember(token, jev_result)
        result = _ml_errors(lambda p: p.relabel_jev_result(raw_json, jev_result, design_id=design_id))
        return result, status + " + ml", None
    if backend != "jev":
        return _classify_extracted(backend, design_id, raw_json), backend, None
    return _jev_cached(design_id, raw_json, reclassify)


def _jev_cached(design_id: str, raw_json: dict, reclassify: bool = False):
    """The Jev result (components and Jev's labels): cached when valid, else a fresh Jev call."""
    # the flat-frame regroup (regroup.py) changes the tree Jev sees; its marker is part of the cache key
    # only when it fires, so cached results of every other design stay valid
    prepared, info = regroup.prepare(raw_json)
    raw_hash = classify_cache.design_hash(raw_json) + regroup.cache_suffix(info)
    status = "fresh"
    if not reclassify:
        result, found = classify_cache.load(design_id, raw_hash, CLASSIFIER_VERSION, definitions_hash())
        if result is not None:
            return result, "cached", None
        if found == "outdated":
            status = "fresh (cache outdated)"
    return _classify_raw(prepared), status, (design_id, raw_hash)


def _remember(token, result: dict) -> None:
    """Store a fresh classifier result.  Called only for results that are worth keeping."""
    if token is not None:
        classify_cache.store(token[0], token[1], CLASSIFIER_VERSION, result, definitions_hash())


# -------------------------
# Extract components (rule-based extractor, no classifier involved)
# -------------------------

class ExtractBody(BaseModel):
    design_json: dict
    name: Optional[str] = None


def _extract_response(raw_json: dict, design_id: str, name: Optional[str], features: bool) -> dict:
    """What the rule-based extractor (ml/extractor.py) finds in a design: one row per important component,
    in tree order (a parent precedes its children).  No labels: those come from the classifier backend."""
    from ml.extractor import EXTRACTOR_VERSION, FEATURE_COLS, extract_candidates, page_box
    rows = extract_candidates(raw_json, design_id, name or "")
    keep = ("idx", "node_id", "parent_node_id", "depth", "name", "figma_type", "x", "y", "w", "h", "text_sample")
    summary = ("n_text", "n_children", "n_cand_children", "n_rect", "n_ellipse", "n_vec_big", "n_vbars", "n_hbars",
               "n_progress_pairs", "repeat_max", "n_numeric", "has_fill")
    out = []
    for r in rows:
        item = {k: r[k] for k in keep}
        item["features"] = {k: r[k] for k in (FEATURE_COLS if features else summary)}
        out.append(item)
    x, y, w, h = page_box(raw_json)
    return {"success": True, "design_id": design_id, "extractor_version": EXTRACTOR_VERSION, "page": {"x": x, "y": y, "w": w, "h": h},
            "count": len(out), "components": out}


@app.post("/extract")
def extract_from_json(body: ExtractBody, features: bool = False):
    """Run the extractor on a design JSON you paste in (the raw Figma tree, as saved in `design_json`); needs no
    Supabase row.  ?features=true returns all ~120 features per component instead of a short summary."""
    try:
        return _extract_response(body.design_json, "adhoc", body.name, features)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/designs/{design_id}/extract")
def extract_design(design_id: str, features: bool = False):
    """Run the extractor on a saved design.  ?features=true returns all ~120 features per component."""
    try:
        row = _fetch_design_row(design_id)
        return _extract_response(row["design_json"], design_id, row.get("name"), features)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -------------------------
# Classify design
# -------------------------

@app.post("/designs/{design_id}/classify")
def classify_design(design_id: str, reclassify: bool = False, classifier: Optional[str] = None):
    try:
        raw_json = _fetch_design_row(design_id)["design_json"]
        result, status, token = _classify_cached(design_id, raw_json, reclassify, classifier)
        if result["widgets"]:                  # an empty classification is never cached
            _remember(token, result)

        return {
            "success":           True,
            "design_id":         design_id,
            "classifier":        status,
            "classifications":   result["widgets"],
            "parts":             result["parts"],
            "skeleton":          result["skeleton"],
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -------------------------
# One component: facts from the extracted JSON, optionally explained by Claude (component_info.py)
# -------------------------

def _stored_classification(design_id: str, raw_json: dict, backend: Optional[str] = None) -> Optional[dict]:
    """The classification the app already holds for this design.  Reads the cache only: hovering over a component never
    calls Jev.  None when nothing is stored (the design was never classified)."""
    backend = _backend(backend)
    if backend in ("jev", "jev_ml"):
        prepared, info = regroup.prepare(raw_json)
        raw_hash = classify_cache.design_hash(raw_json) + regroup.cache_suffix(info)
        result, _found = classify_cache.load(design_id, raw_hash, CLASSIFIER_VERSION, definitions_hash())
        if result is None:
            return None
        if backend == "jev_ml":
            try:
                result = _ml_errors(lambda p: p.relabel_jev_result(raw_json, result, design_id=design_id))
            except HTTPException:
                pass                                     # no usable model: Jev's own labels are what is stored
        return result
    return _classify_extracted(backend, design_id, raw_json)


def _component_entry(result: Optional[dict], node_id: str) -> Optional[dict]:
    """The classifier's entry for a node (a widget or a part), with the skeleton's role and notes merged in."""
    if not result:
        return None
    entry = next((e for key in ("widgets", "parts") for e in result.get(key, []) if e.get("id") == node_id), None)
    skeleton = next((e for e in result.get("skeleton", []) if e.get("id") == node_id), None)
    if entry is None and skeleton is None:
        return None
    return {**(skeleton or {}), **(entry or {})}


@app.get("/designs/{design_id}/components/{node_id}")
def get_component_info(design_id: str, node_id: str, ai: bool = False):
    """Facts about one component, read from the saved design JSON and the stored classification.  With ?ai=true the
    answer also carries a plain-language explanation written by Claude; `ai` then says how that went (the facts are
    returned either way)."""
    import component_info
    raw_json = _fetch_design_row(design_id)["design_json"]
    try:
        facts = component_info.component_facts(raw_json, node_id, _component_entry(_stored_classification(design_id, raw_json), node_id))
    except KeyError:
        raise HTTPException(status_code=404, detail="Component not found in this design")
    status = {"status": "off"}
    if ai:
        try:
            status = {"status": "ok", "text": component_info.explain(facts)}
        except component_info.AIUnavailable as e:
            status = {"status": "unavailable", "message": str(e)}
        except component_info.AIError as e:
            status = {"status": "error", "message": str(e)}
    return {"design_id": design_id, **facts, "ai": status}


# -------------------------
# Catalog export: what each component of a design contains, tied to the generated page (catalog_export.py)
# -------------------------

@app.get("/designs/{design_id}/catalog")
def get_design_catalog(design_id: str, classifier: Optional[str] = None):
    """Every classified widget of a design (page chrome included) with ALL the visible text of its subtree, unchanged, and the
    tile_id / widget_id of the page the generator builds from it.  Reads the saved design and the STORED classification only:
    it never calls Jev or Figma, and a design that was never classified answers 422.  Every number in it is a design
    placeholder (is_sample = the string contains a digit).  See PROJECT.md, "Catalog export"."""
    import catalog_export
    try:
        row = _fetch_design_row(design_id)
        raw_json = row["design_json"]
        backend = _backend(classifier)
        result = _stored_classification(design_id, raw_json, backend)
        if result is None or not result.get("widgets"):
            raise HTTPException(status_code=422, detail="This design has not been classified yet: classify it first "
                                "(the catalog never calls the classifier).")
        try:                                  # in memory only: the generator's own ids; no file, no run summary
            generated = generate_page(raw_json, result, design_id=design_id, name=row.get("name"))
        except Exception:
            generated = None
        return catalog_export.build_catalog(design_id, row.get("name"), raw_json, result, generated, backend, CLASSIFIER_VERSION)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -------------------------
# Corrected labels and retraining (ml/labels.py, ml/retrain.py)
# -------------------------

class LabelItem(BaseModel):
    node_id: str
    label: Optional[str] = ""
    structure: Optional[str] = ""


class LabelsBody(BaseModel):
    labels: list[LabelItem]
    confirm_rest: bool = True        # the reviewer looked at the whole design: its other rows count as reviewed too


@app.get("/designs/{design_id}/labels")
def get_design_labels(design_id: str):
    """The labels stored for this design (reviewed ones are marked), plus the taxonomy the UI offers."""
    from ml import labels as ml_labels
    from ml.taxonomy import LABELS, STRUCTURES
    _fetch_design_row(design_id)
    return {"design_id": design_id, "labels": ml_labels.load_labels(design_id),
            "taxonomy": {"labels": list(LABELS), "structures": list(STRUCTURES)}}


@app.put("/designs/{design_id}/labels")
def put_design_labels(design_id: str, body: LabelsBody):
    """Store a person's corrections.  The components are Jev's (cached when valid), so the node ids are the ones
    /classify returns.  Saved rows are marked reviewed; enough reviewed designs make a retrain due."""
    from ml import labels as ml_labels
    from ml import retrain as ml_retrain
    row = _fetch_design_row(design_id)
    raw_json = row["design_json"]
    jev_result, _status, token = _jev_cached(design_id, raw_json)
    if jev_result["widgets"]:
        _remember(token, jev_result)
    try:
        saved = ml_labels.save_reviewed_labels(design_id, raw_json, jev_result, [i.model_dump() for i in body.labels],
                                               str(row.get("name") or ""), body.confirm_rest)
    except ml_labels.LabelError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {**saved, "retrain": ml_retrain.status(),
            "review": _after_labels_saved(design_id, row, raw_json, jev_result, [i.model_dump() for i in body.labels])}


def _after_labels_saved(design_id, row, raw_json, jev_result, items) -> dict:
    """The saved labels are the reviewer's decisions; if that was the last flagged component, the design is stored as training
    rows and joins the open batch.  Never fails the save: a problem is reported in the answer."""
    from ml import review as ml_review
    try:
        try:
            displayed = _stored_classification(design_id, raw_json) or jev_result
        except HTTPException:                           # no usable model for the displayed backend: Jev's own answer is shown
            displayed = jev_result
        ml_review.record_from_labels(design_id, displayed, jev_result, items)
        outcome = ml_review.complete_design(design_id, str(row.get("name") or ""), raw_json, displayed, jev_result)
        st = ml_review.review_state(design_id, displayed, jev_result)
        return {"progress": st["progress"], "complete": st["complete"], "stale": st["stale"], "outcome": outcome}
    except Exception as e:
        return {"error": str(e)}


# -------------------------
# Review from the generated page, and the training rows it produces (ml/review.py, ml/batch_data.py)
# -------------------------

def _review_inputs(design_id: str, classifier: Optional[str] = None):
    """(row, raw design, Jev's stored result, the displayed classification).  Reads the cache only: it never calls Jev."""
    row = _fetch_design_row(design_id)
    raw_json = row["design_json"]
    jev = _stored_classification(design_id, raw_json, "jev")
    if jev is None or not jev.get("widgets"):
        raise HTTPException(status_code=422, detail="This design has not been classified yet: classify it first.")
    try:
        displayed = _stored_classification(design_id, raw_json, classifier) or jev
    except HTTPException:
        displayed = jev
    return row, raw_json, jev, displayed


@app.get("/designs/{design_id}/review")
def get_design_review(design_id: str, classifier: Optional[str] = None):
    """The components of this design the classifier is unsure about (needs_review), each with what the pipeline and Jev answered and
    the reviewer's decision if there is one; the progress; labels that no longer match the components (stale); and the batch the
    design's training rows are in."""
    from ml import review as ml_review
    _row, _raw, jev, displayed = _review_inputs(design_id, classifier)
    return ml_review.review_state(design_id, displayed, jev)


class ReviewCompleteBody(BaseModel):
    readd: bool = True            # a design a person removed from a batch may be put back


@app.post("/designs/{design_id}/review/complete")
def complete_design_review(design_id: str, body: ReviewCompleteBody = ReviewCompleteBody(), classifier: Optional[str] = None):
    """Store the design as training rows and put it in the open batch, when every flagged component is decided (also for a design
    with none to review).  409 with the reason when it cannot be."""
    from ml import review as ml_review
    row, raw, jev, displayed = _review_inputs(design_id, classifier)
    out = ml_review.complete_design(design_id, str(row.get("name") or ""), raw, displayed, jev, readd=body.readd)
    if out["status"] == "skipped":
        raise HTTPException(status_code=409, detail=out["reason"])
    return out


def _training_source(source: str):
    """("base" | "batch", batch dict or None) for a path like /training-data/base/... or /training-data/3/..."""
    from ml import batches as ml_batches
    if source == "base":
        return "base", None
    if not source.isdigit():
        raise HTTPException(status_code=404, detail="source must be 'base' or a batch number")
    b = next((x for x in ml_batches.summary()["batches"] if x["id"] == int(source)), None)
    if b is None:
        raise HTTPException(status_code=404, detail="no batch %s" % source)
    return "batch", b


def _rows_payload(kind: str, batch: Optional[dict], rows: list, **filters) -> dict:
    from ml import batch_data
    try:
        page = batch_data.page_of(rows, **filters)
    except batch_data.BatchDataError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if kind == "base":
        editable, reason = False, "The base dataset is read-only: it is never changed. Corrections go into a batch."
    elif batch["status"] == "trained":
        editable, reason = False, "Batch %d was already trained on, so its rows are read-only." % batch["id"]
    else:
        editable, reason = True, ""
    return {**page, "source": kind, "batch_id": batch["id"] if batch else None, "status": batch["status"] if batch else None,
            "editable": editable, "reason": reason, "n_rows_file": len(rows)}


@app.get("/training-data/{source}/rows")
def get_training_rows(source: str, columns: str = "key", page: int = 1, page_size: int = 50, q: str = "", column: str = "",
                      value: str = "", changed_only: bool = False, design_id: str = ""):
    """A page of a training CSV: a batch's reviewed rows ('3') or the base dataset ('base', read-only).  Key columns by default,
    columns=all for all 143.  `changed` = the label differs from Jev's, compared after collapsing Jev's label to 4 classes."""
    from ml import batch_data
    kind, batch = _training_source(source)
    try:
        rows = batch_data.read_rows(batch_data.base_path() if kind == "base" else batch_data.batch_path(batch["id"]))
    except batch_data.BatchDataError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return _rows_payload(kind, batch, rows, columns=columns, page=page, page_size=page_size, q=q, column=column, value=value,
                         changed_only=changed_only, design_id=design_id)


@app.get("/training-data/{source}/download")
def download_training_csv(source: str):
    """The file as stored."""
    from ml import batch_data
    kind, batch = _training_source(source)
    path = batch_data.base_path() if kind == "base" else batch_data.batch_path(batch["id"])
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="this batch has no rows yet")
    return FileResponse(path, media_type="text/csv", filename=os.path.basename(path))


class RowLabelBody(BaseModel):
    design_id: str
    node_id: str
    label: str


@app.put("/training-data/{source}/rows/label")
def put_training_row_label(source: str, body: RowLabelBody):
    """Change the label of one row of a batch file: one of chart, kpi_card, table, other. 409 once the batch was trained, 403 for the
    base dataset, 404 for an unknown row. label_jev is not touched; the change is appended to the batch's edit log."""
    from ml import batch_data
    kind, batch = _training_source(source)
    if kind == "base":
        raise HTTPException(status_code=403, detail="The base dataset is read-only.")
    try:
        return batch_data.edit_label(batch["id"], batch["status"] == "trained", body.design_id, body.node_id, body.label)
    except batch_data.Locked as e:
        raise HTTPException(status_code=409, detail=str(e))
    except batch_data.UnknownRow as e:
        raise HTTPException(status_code=404, detail=str(e))
    except batch_data.BatchDataError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/designs/{design_id}/training-rows")
def get_design_training_rows(design_id: str, columns: str = "key", page: int = 1, page_size: int = 50, q: str = "", column: str = "",
                             value: str = "", changed_only: bool = False):
    """This design's rows from the batch file it is in (the same payload as /training-data/<batch>/rows)."""
    from ml import batch_data, batches as ml_batches
    have = ml_batches.batch_of(design_id)
    if have is None or have.get("format") != "clean":
        raise HTTPException(status_code=404, detail="this design has no training rows yet: finish its review")
    batch = next(x for x in ml_batches.summary()["batches"] if x["id"] == have["id"])
    return _rows_payload("batch", batch, batch_data.read_rows(batch_data.batch_path(batch["id"])), columns=columns, page=page,
                         page_size=page_size, q=q, column=column, value=value, changed_only=changed_only, design_id=design_id)


_retrain_lock = threading.Lock()
_retrain_job: dict = {"running": False, "result": None}


class RetrainBody(BaseModel):
    force: bool = False
    min_new: int = 5
    tolerance: float = 0.02


@app.get("/ml/retrain")
def retrain_status():
    from ml import retrain as ml_retrain
    return {**ml_retrain.status(), "running": _retrain_job["running"], "last_result": _retrain_job["result"]}


@app.post("/ml/retrain", status_code=202)
def start_retrain(body: RetrainBody = RetrainBody()):
    """Retrain in the background (it cross-validates 400-tree forests, so it takes a while).  The new model replaces
    the live one only if it passes the gate; poll GET /ml/retrain for the outcome."""
    from ml import retrain as ml_retrain
    with _retrain_lock:
        if _retrain_job["running"]:
            raise HTTPException(status_code=409, detail="a retrain is already running")
        _retrain_job.update(running=True, result=None)

    def work():
        try:
            _retrain_job["result"] = ml_retrain.retrain(body.min_new, body.tolerance, body.force)
        except Exception as e:
            _retrain_job["result"] = {"status": "error", "message": str(e)}
        finally:
            _retrain_job["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return {"started": True}


# -------------------------
# Batches: review -> add/remove -> auto-close at N designs -> train with replay (ml/batches.py)
# -------------------------

class BatchDesignBody(BaseModel):
    design_id: str


class BatchRemoveBody(BaseModel):
    reason: str = ""


class BatchRowsBody(BaseModel):
    node_ids: list[str] = []       # the complete list of rows left out of training; [] restores them all


class BatchTrainBody(BaseModel):
    tolerance: float = 0.02
    force: bool = False            # train a batch that is still open
    allow_ungated: bool = False    # a batch of the review flow needs a live model to gate on; train without one anyway


def _batch_call(fn, *args):
    from ml import batches as ml_batches
    try:
        return fn(*args)
    except ml_batches.BatchError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.get("/batches")
def get_batches():
    from ml import batch_data, batches as ml_batches
    out = ml_batches.summary()
    for b in out["batches"]:                                    # rows in the batch's own file (review-flow batches)
        b["n_rows"] = batch_data.count_rows(b["id"]) if b.get("format") == "clean" else None
    return {**out, "running": _retrain_job["running"], "last_result": _retrain_job["result"]}


@app.post("/batches/designs")
def add_batch_design(body: BatchDesignBody):
    """Add a reviewed design to the open batch; the batch closes by itself at batch_size designs."""
    from ml import batches as ml_batches
    return _batch_call(ml_batches.add_design, body.design_id)


@app.delete("/batches/designs/{design_id}")
def remove_batch_design(design_id: str, body: BatchRemoveBody = BatchRemoveBody()):
    """Take a design out of its batch for good: it is never trained on."""
    from ml import batches as ml_batches
    return _batch_call(ml_batches.remove_design, design_id, body.reason)


@app.put("/batches/designs/{design_id}/dropped-rows")
def put_batch_dropped_rows(design_id: str, body: BatchRowsBody):
    """Leave single component rows of an included design out of training."""
    from ml import batches as ml_batches
    return _batch_call(ml_batches.set_dropped_rows, design_id, body.node_ids)


@app.get("/batches/{batch_id}/plan")
def get_batch_plan(batch_id: int):
    """The designs a training run of this batch would use (its own, the replay sample, the hold-out)."""
    from ml import batches as ml_batches
    return _batch_call(ml_batches.plan, batch_id)


@app.post("/batches/{batch_id}/train", status_code=202)
def train_batch(batch_id: int, body: BatchTrainBody = BatchTrainBody()):
    """Train a closed batch with replay in the background; the model goes live only if it passes the cross-validation
    gate and the hold-out gate.  Poll GET /batches for the outcome."""
    from ml import batches as ml_batches
    _batch_call(ml_batches.plan, batch_id)          # a 409 for an unknown batch before anything starts
    batch = next(b for b in ml_batches.summary()["batches"] if b["id"] == batch_id)
    if batch["status"] == "trained" or (batch["status"] == "open" and not body.force) or not batch["included"]:
        raise HTTPException(status_code=409, detail="batch %d is %s with %d design(s): nothing to train" % (
            batch_id, batch["status"], batch["n_included"]))
    with _retrain_lock:
        if _retrain_job["running"]:
            raise HTTPException(status_code=409, detail="a retrain is already running")
        _retrain_job.update(running=True, result=None)

    def work():
        try:
            _retrain_job["result"] = ml_batches.train_batch(batch_id, body.tolerance, force=body.force, allow_ungated=body.allow_ungated)
        except Exception as e:
            _retrain_job["result"] = {"status": "error", "message": str(e)}
        finally:
            _retrain_job["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return {"started": True}


# -------------------------
# Human-in-the-loop feedback: review queue -> human labels -> automatic gated retrain (feedback/)
# -------------------------

class QueueLabelBody(BaseModel):
    item_id: str
    label: str                       # a fine label (line_chart, kpi_card, header ...); collapsed to the 4 classes
    reviewer: str


class FeedbackRetrainBody(BaseModel):
    force: bool = False


@app.post("/designs/{design_id}/review-queue")
def queue_design_for_review(design_id: str):
    """Run the extractor on the whole design and the model on its components; queue the ones the model is unsure
    about plus a random share of the others."""
    from feedback import queue as fb_queue
    row = _fetch_design_row(design_id)
    model = _ml_errors(lambda p: p.get_model())
    if not model.get("structure_model"):
        raise HTTPException(status_code=503, detail="The live model has no structure model: train one first.")
    added = _ml_errors(lambda p: fb_queue.build_for_design(row["design_json"], design_id, str(row.get("name") or ""), model))
    return {"design_id": design_id, "added": added, "pending": len(fb_queue.list_items("pending", design_id))}


@app.get("/review-queue")
def get_review_queue(design_id: Optional[str] = None, status: Optional[str] = "pending"):
    from feedback import queue as fb_queue
    return {"items": fb_queue.list_items(status or None, design_id), "counts": fb_queue.counts()}


@app.post("/review-queue/label")
def label_queue_item(body: QueueLabelBody):
    """Store a reviewer's decision: the design is loaded, the extractor run on all of it, and the component's row
    (with the collapsed label) appended to the human-label log.  Retrains in the background when enough are in."""
    from feedback import queue as fb_queue, rows as fb_rows, store as fb_store, trainer as fb_trainer
    if not body.reviewer.strip():
        raise HTTPException(status_code=422, detail="reviewer is required")
    item = fb_queue.get(body.item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="no such queue item")
    if item["status"] != "pending":
        raise HTTPException(status_code=409, detail="this item was already reviewed")
    raw = _fetch_design_row(item["design_id"])["design_json"]
    try:
        built = fb_rows.build_rows(raw, item, body.label, body.reviewer.strip(), time.strftime("%Y-%m-%d %H:%M:%S"))
    except fb_rows.RowError as e:
        raise HTTPException(status_code=422, detail=str(e))
    fb_store.append_rows(built)
    fb_queue.mark_done(item["id"], body.reviewer.strip(), body.label)
    st = fb_trainer.status()
    started = st["due"] and fb_trainer.start_background()
    return {"item_id": item["id"], "label": built[0]["label"], "rows_added": len(built), "retrain_started": bool(started),
            "feedback": fb_trainer.status()}


@app.get("/feedback/status")
def feedback_status():
    from feedback import queue as fb_queue, trainer as fb_trainer
    from ml.taxonomy import LABELS
    return {**fb_trainer.status(), "queue": fb_queue.counts(), "labels": list(LABELS)}


@app.post("/feedback/retrain", status_code=202)
def feedback_retrain(body: FeedbackRetrainBody = FeedbackRetrainBody()):
    from feedback import trainer as fb_trainer
    if not fb_trainer.start_background(force=body.force):
        raise HTTPException(status_code=409, detail="a retrain is already running")
    return {"started": True}


# -------------------------
# Generate Vista page.json (normalize -> classify -> generator)
# -------------------------

def _generate_one(design_id, row, reclassify=False, include_chrome=False, slide_id=None, title=None, backend=None,
                  data=None):
    """classify (cached when valid) -> generate for one saved design row; 422 when there is nothing to
    generate (such results are not cached).  Returns generate()'s result plus "classifier".  Whatever the outcome,
    a summary of the run is saved (run_summary), so the design list can show where each design stands."""
    started = time.perf_counter()
    try:
        out = _generate_one_run(design_id, row, reclassify, include_chrome, slide_id, title, backend, data)
    except Exception as e:
        run_summary.store(run_summary.failure(design_id, getattr(e, "detail", e), (time.perf_counter() - started) * 1000))
        raise
    run_summary.store(run_summary.success(design_id, out, (time.perf_counter() - started) * 1000))
    return out


def _generate_one_run(design_id, row, reclassify, include_chrome, slide_id, title, backend=None, data=None):
    raw_json = row["design_json"]
    result, status, token = _classify_cached(design_id, raw_json, reclassify, backend)
    if not result["widgets"]:
        raise HTTPException(status_code=422, detail=(
            "The classifier returned no components for this design (a flat or ungrouped frame?), "
            "so there is nothing to generate. Not cached."))
    synthetic = load_mapped(supabase, design_id) if data == "synthetic" else None
    out = generate_page(raw_json, result, design_id=design_id, name=row.get("name"),
                        include_chrome=include_chrome, slide_id=slide_id, title=title, synthetic=synthetic)
    if not out["page"]["widgets"]:
        raise HTTPException(status_code=422, detail=(
            f"The generator produced 0 widgets from {len(result['widgets'])} classified component(s) "
            "(all were skipped as empty or could not be placed). Not cached."))
    _remember(token, result)
    out["classifier"] = status
    return out


@app.post("/designs/{design_id}/generate")
def generate_design(design_id: str, reclassify: bool = False, include_chrome: bool = False,
                    slide_id: Optional[str] = None, title: Optional[str] = None, subject_area: Optional[str] = None,
                    topic: Optional[str] = None, slide_name: Optional[str] = None, classifier: Optional[str] = None,
                    data: Optional[str] = None):
    """Returns {page, report, layout, source, flags, unplaced, classifier}: the page.json, the
    generator's review report, one layout entry per tile (flow-order cell position, widget type, title,
    source node ids, flag), the classified boxes with the frame size, the flags split into "attention"
    and "info", the parts that were not placed, and where the classifier result came from ("cached",
    "fresh" or "fresh (cache outdated)", with " + ml" when the model labelled Jev's components; "ml" / "labels" for
    those backends).  ?classifier=auto|jev|jev_ml|ml|labels picks where the components and labels come from
    (default CLASSIFIER_BACKEND, "auto": Jev's components with the trained model's labels once a model exists,
    Jev's labels before).  ?reclassify=true forces a fresh classifier call.  ?slide_id= (exactly 5 characters), ?title=, and ?subject_area=&topic=&slide_name= (all three,
    lowercase / kebab-case; the response then names the target path) package the page for the Vista static API.
    ?include_chrome=true keeps the page chrome (sidebar, filter bars, search, pagination)
    in the tiles; by default components labelled sidebar_nav, filter_bar, search_bar or pagination (page chrome) are left out and the grid reflows.
    ?data=synthetic fills every widget that has a widget_metric_map row with its metric's latest metric_values
    (POST /designs/{id}/synthesize first); those widgets get value_sources "synthetic".
    422 when there is nothing to generate; such results are not cached."""
    try:
        problems = validate_target(slide_id, subject_area, topic, slide_name)
        if data not in (None, "", "synthetic"):
            problems.append("data must be 'synthetic' or left out")
        if problems:
            raise HTTPException(status_code=422, detail="; ".join(problems))
        out = _generate_one(design_id, _fetch_design_row(design_id), reclassify, include_chrome, slide_id, title,
                            classifier, data or None)
        if subject_area and topic and slide_name:       # where `python -m generator.package` would write it
            out["target_path"] = relative_target(subject_area, topic, slide_name)
        return out

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -------------------------
# Mapping and sample data (data_synth/, PROJECT.md section 22)
# -------------------------

def _mapping_inputs(design_id: str, classifier: Optional[str] = None):
    """(row, stored classification, generated page in memory) for Mapping, exactly as the catalog reads them: the STORED
    classification only (never Jev), 404 for an unknown design, 422 when it was never classified.  Nothing is written."""
    row = _fetch_design_row(design_id)
    raw_json = row["design_json"]
    result = _stored_classification(design_id, raw_json, _backend(classifier))
    if result is None or not result.get("widgets"):
        raise HTTPException(status_code=422, detail="This design has not been classified yet: classify it first "
                            "(Mapping never calls the classifier).")
    generated = generate_page(raw_json, result, design_id=design_id, name=row.get("name"))
    return row, result, generated


def _mapping_context(design_id: str):
    """(row, context, generated) for a classified design; 404 / 422 as _mapping_inputs."""
    row, result, generated = _mapping_inputs(design_id)
    return row, build_context(design_id, row.get("name"), row["design_json"], result, generated), generated


def _mapping_db_errors(e: Exception):
    """Supabase errors as readable HTTP errors.  Row-level security without policies (42501) and missing tables or columns
    (42P01 / 42703 / PGRST204 / PGRST205) mean the "Mapping and sample data" SQL has not been run in THIS project: the 503
    names the exact missing columns and the project id (the first part of SUPABASE_URL)."""
    info = e.args[0] if e.args and isinstance(e.args[0], dict) else {}
    code = getattr(e, "code", None) or info.get("code")
    msg = getattr(e, "message", None) or info.get("message") or str(e)
    if code not in ("42501", "42P01", "42703", "PGRST204", "PGRST205"):
        return HTTPException(status_code=500, detail=str(e))
    from data_synth.store import missing_schema, schema_text
    import urllib.parse
    project = (urllib.parse.urlparse(SUPABASE_URL or "").hostname or "").split(".")[0] or "of SUPABASE_URL"
    try:
        missing = missing_schema(supabase)
    except Exception:
        missing = {}
    what = f"Missing columns: {schema_text(missing)}." if missing else f"Supabase refused the request ({msg})."
    return HTTPException(status_code=503, detail=f"Supabase is not set up for Mapping. {what} Run the \"Mapping and sample "
                         f"data\" section of backend/setup_supabase.sql (safe to re-run) in the SQL editor of Supabase "
                         f"project {project}.")


@app.get("/mapping")
def list_mapping():
    """Every saved design with its mapping status: not_mapped / mapped / reviewed (every row reviewed), how many widgets are
    mapped, reviewed and low-confidence (< 0.6, not reviewed), the page domain and when values were last written."""
    try:
        designs = (supabase.table(SUPABASE_TABLE).select("id,name,figma_node_id,created_at")
                   .order("created_at", desc=True).range(0, 499).execute().data or [])
        designs = [_with_state(d) for d in designs]
        return {"designs": mapping.list_view(supabase, designs), "notice": mapping.NOTICE}
    except HTTPException:
        raise
    except Exception as e:
        raise _mapping_db_errors(e)


def _mapping_call(fn):
    """Run one Mapping step with the errors the routes share: 503 no API key, 502 invalid model answer, 409 a step run out
    of order, 503 Supabase not set up (with the missing columns), 500 anything else."""
    try:
        return fn()
    except HTTPException:
        raise
    except MissingKey as e:
        raise HTTPException(status_code=503, detail=str(e))
    except InferenceError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except (mapping.NotUnderstood, mapping.NoValues) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise _mapping_db_errors(e)


def _understand(design_id, refresh):
    row, context, generated = _mapping_context(design_id)
    key = mapping_cache_key(classify_cache.design_hash(row["design_json"]), CLASSIFIER_VERSION)
    run = mapping.understand(supabase, design_id, context, key, refresh_cache=refresh)
    return row, context, generated, run


def _apply(design_id):
    """The page built with the stored classification (never Jev) and the latest values; no run summary is written, so
    the Designs list is unchanged.  -> generate's response plus `mapping` and `status`."""
    row, result, _ = _mapping_inputs(design_id)                    # 404 unknown design, 422 not classified
    mapped = mapping.values_for_page(supabase, design_id)          # 409 before Understand / Generate data
    out = generate_page(row["design_json"], result, design_id=design_id, name=row.get("name"), synthetic=mapped)
    mapping.mark_applied(supabase, design_id)
    return {**out, "classifier": "stored", "mapping": mapping.bindings(mapped, out),
            "status": mapping.get_status(supabase, design_id)}


@app.post("/designs/{design_id}/mapping/understand")
def mapping_understand(design_id: str, refresh: bool = False):
    """Step 1 · Understand: ONE model call with every widget of the classified design (type, visible texts, position, page
    title); the metric definitions it returns are stored in widget_metric_map (rows a person reviewed are kept).  No values
    are generated.  Cached per design hash and classifier version; ?refresh=true asks again.  -> {domain, widgets, model,
    cached, took_ms, ...}.  404 unknown design, 422 not classified, 503 no OPENAI_API_KEY (or GROQ_API_KEY)."""
    def run():
        row, context, generated, info = _understand(design_id, refresh)
        view = mapping.design_view(supabase, design_id, row.get("name"), context, generated)
        return {**info, "widgets": view["widgets"], "unmapped": view["unmapped"], "status": view["status"]}
    return _mapping_call(run)


@app.post("/designs/{design_id}/mapping/generate")
def mapping_generate(design_id: str, steps: int = Query(12, ge=2, le=60)):
    """Step 2 · Generate data: the deterministic Python generator writes values for every stored definition (no model
    call).  ?steps= sets the points of each time series (default 12; category charts, donuts and tables keep their size).
    -> {metrics, rows_written, steps, took_ms, status}.  404 unknown design, 409 "Run Understand first"."""
    def run():
        _fetch_design_row(design_id)
        out = mapping.generate_values(supabase, design_id, steps=steps)
        return {**out, "status": mapping.get_status(supabase, design_id)}
    return _mapping_call(run)


@app.post("/designs/{design_id}/mapping/apply")
def mapping_apply(design_id: str):
    """Step 3 · Map to design: each mapped widget gets its metric's latest values and the page is built with
    data=synthetic.  -> the same shape as POST /designs/{id}/generate plus `mapping` [{widget_id, tile_id, metric_id,
    values_preview}] and `status`.  404 unknown design, 422 not classified, 409 "Run Understand first" / "Generate data
    first"."""
    return _mapping_call(lambda: _apply(design_id))


@app.post("/designs/{design_id}/mapping")
def map_design(design_id: str, refresh: bool = False, steps: int = Query(12, ge=2, le=60)):
    """All three steps in a row (kept for earlier callers): Understand (?refresh=true asks the model again), Generate data
    (?steps=), Map to design.  -> the same as GET /designs/{id}/mapping plus `run` (the Understand summary with the number
    of values written)."""
    def run():
        row, context, generated, info = _understand(design_id, refresh)
        gen_out = mapping.generate_values(supabase, design_id, steps=steps)
        _apply(design_id)
        view = mapping.design_view(supabase, design_id, row.get("name"), context, generated)
        return {**view, "run": {**info, "values": gen_out["rows_written"]}}
    return _mapping_call(run)


@app.get("/designs/{design_id}/mapping")
def get_design_mapping(design_id: str):
    """The page domain and every mapped widget: tile title, label, Vista widget type, metric id, definition, confidence,
    reviewed, low_confidence and the latest values; `unmapped` lists the widgets without a metric.  404 unknown design.
    A design that is not classified still answers (without tile titles and unmapped widgets)."""
    try:
        try:
            row, context, generated = _mapping_context(design_id)
        except HTTPException as e:
            if e.status_code != 422:
                raise
            row, context, generated = _fetch_design_row(design_id), None, None
        return mapping.design_view(supabase, design_id, row.get("name"), context, generated)
    except HTTPException:
        raise
    except Exception as e:
        raise _mapping_db_errors(e)


class MappingEdit(BaseModel):
    definition: dict


@app.put("/designs/{design_id}/mapping/{widget_id}")
def correct_mapping(design_id: str, widget_id: str, body: MappingEdit):
    """Correct one widget's metric definition (validated like the model's answer: 422 with the reasons).  The row is
    marked reviewed, so a later POST /mapping keeps it, and that metric's values are generated again.  404 unknown design
    or a widget id that is not on the page."""
    from pydantic import ValidationError
    try:
        row, context, generated = _mapping_context(design_id)
        widget = next((w for w in context["widgets"] if w.get("widget_id") == widget_id), None)
        if widget is None:
            raise HTTPException(status_code=404, detail="This widget is not on the design's page.")
        try:
            saved, written = mapping.correct(supabase, design_id, widget, body.definition)
        except ValidationError as e:
            raise HTTPException(status_code=422, detail=e.errors(include_url=False, include_context=False))
        return {"saved": saved, "values": len(written)}
    except HTTPException:
        raise
    except Exception as e:
        raise _mapping_db_errors(e)


@app.post("/designs/{design_id}/mapping/refresh")
def refresh_mapping(design_id: str):
    """Append the next time step of values for every mapped metric of the design (what the scheduler does), with the time
    steps of the last Generate data.  404 unknown design, 409 "Run Understand first"."""
    def run():
        _fetch_design_row(design_id)
        written = mapping.refresh(supabase, design_id)
        if not written:
            raise mapping.NotUnderstood("Run Understand first: this design has no metric definitions yet.")
        return {"design_id": design_id, "values": len(written), "last_refreshed": mapping.last_refreshed(supabase, design_id),
                "status": mapping.get_status(supabase, design_id)}
    return _mapping_call(run)


@app.get("/data/{metric_id}")
def get_metric_data(metric_id: str, design_id: Optional[str] = None):
    """The latest generated values of one metric ({label, value}), for a future Vista API data source; ?design_id= narrows it
    to one design.  404 when there are none.  Every value is generated sample data."""
    try:
        values = mapping.latest(supabase, metric_id, design_id)
    except Exception as e:
        raise _mapping_db_errors(e)
    if not values:
        raise HTTPException(status_code=404, detail=f"No values for metric {metric_id!r}.")
    return {"metric_id": metric_id, "design_id": design_id, "notice": mapping.NOTICE,
            "values": [{"label": k, "value": v} for k, v in values.items()]}


@app.on_event("startup")
def _start_mapping_refresh():
    """Only when MAPPING_REFRESH_MINUTES is set: refresh every mapped design on that interval (data_synth/scheduler.py)."""
    mapping_scheduler.start(lambda: supabase)


@app.on_event("shutdown")
def _stop_mapping_refresh():
    mapping_scheduler.stop()


# -------------------------
# Several designs: targets and one zip (company layout + summary.json)
# -------------------------

class PackageEntry(BaseModel):
    design_id: str
    name: Optional[str] = None
    slide_id: Optional[str] = None
    subject_area: Optional[str] = None
    topic: Optional[str] = None
    slide_name: Optional[str] = None
    error: Optional[str] = None             # zip only: the design failed to generate; it is listed in summary.json only


class SharedPath(BaseModel):
    subject_area: Optional[str] = None      # used by every entry that has no subject area / topic of its own
    topic: Optional[str] = None


class PackageRequest(BaseModel):
    entries: list[PackageEntry]
    shared: SharedPath = SharedPath()
    include_chrome: bool = False


@app.post("/package/plan")
def package_plan(req: PackageRequest):
    """Where each design of the batch would go, in order: an entry's own values win, then `shared` (subject area and
    topic), then the defaults (slide id from the design id, made unique; subject area, topic and slide name from the
    design name, kebab-cased).  Each entry carries its path, `errors` (invalid values) and `duplicates` (same path or
    slide id as another design); `shared_errors` are the problems of the shared values.  Touches neither the database
    nor the classifier."""
    shared = req.shared.model_dump()
    return {"entries": plan_entries([e.model_dump() for e in req.entries], shared), "shared_errors": validate_shared(shared)}


@app.post("/package/zip")
def package_zip(req: PackageRequest):
    """One zip with src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json per design and a
    summary.json next to src/ (design id, title, path, widget count, attention and info items, error; one row per
    entry).  Pages are regenerated from the cached classifier result with the entries' values, so the zip matches
    what is sent.  An entry with `error` is only listed in the summary; a design that cannot be loaded or generated
    here is listed with its error and left out.  422 (nothing built) when no entry can be packaged or when two
    designs share a path or slide id or a value (the shared ones included) is invalid.  `shared` fills in the subject
    area and topic of entries that have none."""
    entries = [e.model_dump() for e in req.entries]
    todo = [e for e in entries if not e["error"]]
    if not todo:
        raise HTTPException(status_code=422, detail="No successfully generated designs to package.")
    rows, errors = {}, {}
    for e in todo:
        try:
            rows[e["design_id"]] = _fetch_design_row(e["design_id"])
        except HTTPException as ex:
            errors[e["design_id"]] = ex.detail
    shared = req.shared.model_dump()
    planned = plan_entries([{**e, "name": rows[e["design_id"]].get("name")} for e in todo if e["design_id"] in rows], shared)
    problems = plan_problems(planned, shared)
    if problems:
        raise HTTPException(status_code=422, detail="; ".join(problems))
    pages, summary = [], []
    for e in entries:
        if e["error"] or e["design_id"] in errors:
            summary.append(summary_row(e["design_id"], error=e["error"] or errors[e["design_id"]]))
    for p in planned:
        try:
            out = _generate_one(p["design_id"], rows[p["design_id"]], False, req.include_chrome, p["slide_id"], None)
        except Exception as ex:                          # HTTPException (422) or a bug: record it, carry on
            summary.append(summary_row(p["design_id"], error=str(getattr(ex, "detail", ex))))
            continue
        pages.append((p["path"], out["page"]))
        summary.append(summary_row(p["design_id"], out, p["path"]))
    if not pages:
        raise HTTPException(status_code=422, detail="No design could be generated: " + "; ".join(
            f"{r['design_id'][:8]}: {r['error']}" for r in summary))
    order = {e["design_id"]: i for i, e in enumerate(entries)}
    summary.sort(key=lambda r: order[r["design_id"]])
    return Response(content=build_zip(pages, summary), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="vista-pages.zip"'})


mount_frontend(app)
