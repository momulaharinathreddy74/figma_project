import os
import threading
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from supabase import create_client, Client
from normalizer import normalize_figma_document
import regroup
import classify_cache
from generator.package import (build_zip, plan_entries, plan_problems, relative_target, summary_row,
                               validate_shared, validate_target)
from classifier import CLASSIFIER_VERSION, classify_design as split_and_classify
from generator.service import generate as generate_page

load_dotenv()


# -------------------------
# Supabase configuration
# -------------------------

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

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


# -------------------------
# Static files
# -------------------------

app.mount(
    "/static",
    StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")),
    name="static",
)


# The built front end (frontend/, `npm run build`) is served at /app when frontend/dist exists.
# The old dashboard stays at GET / (below) until it is removed.
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "dist")


def mount_frontend(application, directory: str = FRONTEND_DIST) -> bool:
    """Serve the built front end at /app; returns False (and mounts nothing) when the folder is missing."""
    if not os.path.isdir(directory):
        return False
    application.mount("/app", StaticFiles(directory=directory, html=True), name="app")
    return True


mount_frontend(app)


# -------------------------
# Dashboard UI  (GET /)
# -------------------------

@app.get("/", response_class=HTMLResponse)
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
            supabase.table("designs").select("id").range(0, 0).execute()
            outcome["ok"] = True
        except Exception:
            outcome["ok"] = False

    t = threading.Thread(target=probe, daemon=True)
    t.start()
    t.join(SUPABASE_CHECK_SECONDS)
    return outcome.get("ok", False)


@app.get("/health")
def health(deep: bool = False):
    """Plain: the app answers {status, message}.  ?deep=true answers {status, supabase, jev_key, classifier_version}:
    whether Supabase answers a one-row read ("ok" / "error"; status follows it), whether JEV_API_KEY is set (true /
    false, never the key) and CLASSIFIER_VERSION.  The classifier is not called.  Always HTTP 200 while the app runs."""
    if not deep:
        return {"status": "ok", "message": "FastAPI is running"}
    reachable = _supabase_reachable()
    return {"status": "ok" if reachable else "error", "supabase": "ok" if reachable else "error",
            "jev_key": bool(os.getenv("JEV_API_KEY")), "classifier_version": CLASSIFIER_VERSION}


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
            .table("designs")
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
# Get saved design
# -------------------------

@app.get("/designs/{design_id}")
def get_design(design_id: str):

    try:

        response = (
            supabase
            .table("designs")
            .select("*")
            .eq("id", design_id)
            .execute()
        )

        if not response.data:
            raise HTTPException(
                status_code=404,
                detail="Design not found"
            )

        return {
            "success": True,
            "data": response.data[0]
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
            .table("designs")
            .select("id,name,figma_node_id,created_at", count="exact")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )

        return {
            "success": True,
            "data": response.data,
            "total": response.count          # every saved design, not just this page
        }

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

@app.post("/designs/{design_id}/normalize")
def normalize_design(design_id: str):

    try:

        # Get design from Supabase
        response = (
            supabase
            .table("designs")
            .select("*")
            .eq("id", design_id)
            .execute()
        )

        if not response.data:

            raise HTTPException(
                status_code=404,
                detail="Design not found"
            )

        design = response.data[0]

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
        .table("designs")
        .select("*")
        .eq("id", design_id)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=404, detail="Design not found")
    return response.data[0]


def _classify_raw(raw_json: dict) -> dict:
    """normalize -> classify (calls Jev); returns classify_design()'s {"widgets", "parts", "skeleton"}."""
    if not os.getenv("JEV_API_KEY"):
        raise HTTPException(status_code=500, detail="JEV_API_KEY is not set")
    normalized = normalize_figma_document(raw_json, max_depth=8)
    return split_and_classify(normalized, raw_document=raw_json)


def _classify_cached(design_id: str, raw_json: dict, reclassify: bool = False):
    """Use a stored classifier result when its design id, design-JSON hash and CLASSIFIER_VERSION
    match; otherwise call Jev.  Returns (result, status, token): status is "cached", "fresh" or
    "fresh (cache outdated)"; token is what _remember() needs to store a fresh result (None if cached)."""
    # the flat-frame regroup (regroup.py) changes the tree Jev sees; its marker is part of the cache key
    # only when it fires, so cached results of every other design stay valid
    prepared, info = regroup.prepare(raw_json)
    raw_hash = classify_cache.design_hash(raw_json) + regroup.cache_suffix(info)
    status = "fresh"
    if not reclassify:
        result, found = classify_cache.load(design_id, raw_hash, CLASSIFIER_VERSION)
        if result is not None:
            return result, "cached", None
        if found == "outdated":
            status = "fresh (cache outdated)"
    return _classify_raw(prepared), status, (design_id, raw_hash)


def _remember(token, result: dict) -> None:
    """Store a fresh classifier result.  Called only for results that are worth keeping."""
    if token is not None:
        classify_cache.store(token[0], token[1], CLASSIFIER_VERSION, result)


# -------------------------
# Classify design
# -------------------------

@app.post("/designs/{design_id}/classify")
def classify_design(design_id: str, reclassify: bool = False):
    try:
        raw_json = _fetch_design_row(design_id)["design_json"]
        result, status, token = _classify_cached(design_id, raw_json, reclassify)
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

def _generate_one(design_id, row, reclassify=False, include_chrome=False, slide_id=None, title=None):
    """classify (cached when valid) -> generate for one saved design row; 422 when there is nothing to
    generate (such results are not cached).  Returns generate()'s result plus "classifier"."""
    raw_json = row["design_json"]
    result, status, token = _classify_cached(design_id, raw_json, reclassify)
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
                    topic: Optional[str] = None, slide_name: Optional[str] = None):
    """Returns {page, report, layout, source, flags, unplaced, classifier}: the page.json, the
    generator's review report, one layout entry per tile (flow-order cell position, widget type, title,
    source node ids, flag), the classified boxes with the frame size, the flags split into "attention"
    and "info", the parts that were not placed, and where the classifier result came from ("cached",
    "fresh" or "fresh (cache outdated)").  ?reclassify=true forces a fresh classifier call.  ?slide_id= (exactly 5 characters), ?title=, and ?subject_area=&topic=&slide_name= (all three,
    lowercase / kebab-case; the response then names the target path) package the page for the Vista static API.
    ?include_chrome=true keeps the sidebar (page chrome)
    in the tiles; by default components labelled sidebar_nav are left out and the grid reflows.
    422 when there is nothing to generate; such results are not cached."""
    try:
        problems = validate_target(slide_id, subject_area, topic, slide_name)
        if problems:
            raise HTTPException(status_code=422, detail="; ".join(problems))
        out = _generate_one(design_id, _fetch_design_row(design_id), reclassify, include_chrome, slide_id, title)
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
