import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from supabase import create_client, Client
from normalizer import normalize_figma_document
from classifier import classify_design as split_and_classify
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

@app.get("/health")
def health():
    return {"status": "ok", "message": "FastAPI is running"}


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
            .select("id,name,figma_node_id,created_at")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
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
        normalized_json = normalize_figma_document(raw_json)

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
    """normalize -> classify; returns classify_design()'s {"widgets", "parts", "skeleton"}."""
    if not os.getenv("JEV_API_KEY"):
        raise HTTPException(status_code=500, detail="JEV_API_KEY is not set")
    normalized = normalize_figma_document(raw_json, max_depth=8)
    return split_and_classify(normalized, raw_document=raw_json)


# -------------------------
# Classify design
# -------------------------

@app.post("/designs/{design_id}/classify")
def classify_design(design_id: str):
    try:
        raw_json = _fetch_design_row(design_id)["design_json"]
        result = _classify_raw(raw_json)

        return {
            "success":           True,
            "design_id":         design_id,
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

@app.post("/designs/{design_id}/generate")
def generate_design(design_id: str):
    """Returns {page, report, layout, source}: the page.json, the generator's review report, one
    layout entry per tile (flow-order cell position, widget type, title, source node ids, flag)
    and the classified boxes with the frame size."""
    try:
        row = _fetch_design_row(design_id)
        raw_json = row["design_json"]
        result = _classify_raw(raw_json)
        return generate_page(raw_json, result, design_id=design_id, name=row.get("name"))

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
