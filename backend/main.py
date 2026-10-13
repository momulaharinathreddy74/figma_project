import json
import os
import threading
import time
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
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
                               validate_shared, validate_target)
from classifier import CLASSIFIER_VERSION, definitions_hash, classify_design as split_and_classify
from generator.service import generate as generate_page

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
    try:
        same = (supabase.table(SUPABASE_TABLE).select("*").eq("figma_node_id", record["figma_node_id"]).execute().data or [])
        for row in same:
            if row.get("file_name") == record["file_name"] and _canon(row.get("raw_json")) == _canon(record["raw_json"]):
                return {"success": True, "status": "unchanged", "source": got["source"],
                        "data": [{k: row.get(k) for k in _ROW_META}]}
        saved = supabase.table(SUPABASE_TABLE).insert(record).execute().data or []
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
# Generate Vista page.json (normalize -> classify -> generator)
# -------------------------

def _generate_one(design_id, row, reclassify=False, include_chrome=False, slide_id=None, title=None, backend=None):
    """classify (cached when valid) -> generate for one saved design row; 422 when there is nothing to
    generate (such results are not cached).  Returns generate()'s result plus "classifier".  Whatever the outcome,
    a summary of the run is saved (run_summary), so the design list can show where each design stands."""
    started = time.perf_counter()
    try:
        out = _generate_one_run(design_id, row, reclassify, include_chrome, slide_id, title, backend)
    except Exception as e:
        run_summary.store(run_summary.failure(design_id, getattr(e, "detail", e), (time.perf_counter() - started) * 1000))
        raise
    run_summary.store(run_summary.success(design_id, out, (time.perf_counter() - started) * 1000))
    return out


def _generate_one_run(design_id, row, reclassify, include_chrome, slide_id, title, backend=None):
    raw_json = row["design_json"]
    result, status, token = _classify_cached(design_id, raw_json, reclassify, backend)
    if not result["widgets"]:
        raise HTTPException(status_code=422, detail=(
            "The classifier returned no components for this design (a flat or ungrouped frame?), "
            "so there is nothing to generate. Not cached."))
    out = generate_page(raw_json, result, design_id=design_id, name=row.get("name"),
                        include_chrome=include_chrome, slide_id=slide_id, title=title)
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
                    topic: Optional[str] = None, slide_name: Optional[str] = None, classifier: Optional[str] = None):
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
    422 when there is nothing to generate; such results are not cached."""
    try:
        problems = validate_target(slide_id, subject_area, topic, slide_name)
        if problems:
            raise HTTPException(status_code=422, detail="; ".join(problems))
        out = _generate_one(design_id, _fetch_design_row(design_id), reclassify, include_chrome, slide_id, title,
                            classifier)
        if subject_area and topic and slide_name:       # where `python -m generator.package` would write it
            out["target_path"] = relative_target(subject_area, topic, slide_name)
        return out

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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
