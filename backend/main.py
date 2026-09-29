import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from supabase import create_client, Client
from normalizer import normalize_figma_document
from normalizer import normalize_figma_document
from classifier import classify_components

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
def get_all_designs():

    try:

        response = (
            supabase
            .table("designs")
            .select("*")
            .order("created_at", desc=True)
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
# Classify design
# -------------------------

@app.post("/designs/{design_id}/classify")
def classify_design(design_id: str):
    try:
        jev_key = os.getenv("JEV_API_KEY")
        if not jev_key:
            raise HTTPException(status_code=500, detail="JEV_API_KEY is not set")
            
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

        raw_json = response.data[0]["design_json"]

        normalized = normalize_figma_document(raw_json)
        classified = classify_components(normalized)

        return {
            "success":           True,
            "design_id":         design_id,
            "classifications":   classified,
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

