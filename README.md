# Figma Report Generator

A full-stack pipeline that extracts Figma design data, classifies dashboard components, and generates a structured dashboard configuration — all without requiring Figma's REST API or a paid integration.

---

## Project Overview

```
Figma Canvas
     │
     ▼
Figma Plugin  (code.ts + ui.html)
     │  extracts design tree → saves to Supabase
     ▼
Supabase  (Postgres — raw design_json stored)
     │
     ▼
FastAPI Backend  (Python)
     │
     ├── normalizer.py    → clean, flat node tree with bubbled-up texts
     └── classifier.py    → Jev classification using TypeSafe AI → KPI / CHART / TABLE / ...
```

---

## Repository Structure

```
figma/
├── backend/
│   ├── main.py               FastAPI app — all HTTP endpoints
│   ├── normalizer.py         Raw Figma JSON → normalized node tree
│   ├── classifier.py         Jev API integration → component classification
│   ├── static/
│   │   └── dashboard.html    Backend Manager UI (served at GET /)
│   └── .env                  SUPABASE_URL, SUPABASE_KEY, JEV_API_KEY
│
└── figma-plugin/
    └── figma report generator/
        ├── code.ts           Plugin sandbox logic (TypeScript)
        ├── code.js           Compiled bundle (esbuild output)
        ├── ui.html           Plugin panel UI
        ├── manifest.json     Figma plugin manifest
        ├── config.local.ts   Supabase credentials (gitignored)
        └── package.json      Build scripts + dependencies
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Design tool | Figma |
| Plugin language | TypeScript (compiled with esbuild) |
| Database | Supabase (PostgreSQL) |
| Backend | Python 3.9 · FastAPI · Uvicorn |
| Classification API | TypeSafe AI (Jev model) |
| Backend UI | Vanilla HTML/JS served at `GET /` |

---

## How It Works — Step by Step

### Step 1 — Extract (Figma Plugin)

The plugin runs inside Figma's sandbox (`code.ts`). When the user selects a frame and clicks **Extract Design**, it:

1. Walks the selected node tree recursively using `extractNode()`
2. Collects `id`, `name`, `type`, `x/y`, `width/height`, `fills`, `strokes`, `characters` (text), auto-layout fields, and typography for every node
3. Sends the JSON to the UI panel via `figma.ui.postMessage`

When the user clicks **Save to Database**, the plugin sends the JSON directly to Supabase's REST API from the UI iframe (the sandbox has unreliable `fetch` support — the iframe doesn't):

```
POST https://<project>.supabase.co/rest/v1/designs
{
  "name": "Body",
  "figma_node_id": "1:600",
  "design_json": { ...full node tree... }
}
```

**Key files:** `code.ts`, `ui.html`, `config.local.ts`, `manifest.json`

---

### Step 2 — Normalize (`normalizer.py`)

Raw Figma JSON has text scattered across leaf `TEXT` nodes deep in the tree. The normalizer walks the tree recursively and **bubbles all descendant text strings up** to each ancestor node's `texts` array (de-duplicated). This means every parent frame already has a flat list of all text visible inside it — the classifier can read it without recursing.

Also extracts: `position`, `size`, `layout` (auto-layout mode/padding/spacing), `style` (fills, strokes, opacity, corner radius).

```python
# Every parent gets a deduplicated list of all text in its subtree
normalized["texts"] = ["Total Orders", "75", "4% (30 days)"]
```

**Input:** raw `design_json` from Supabase  
**Output:** normalized node tree with `texts`, `position`, `size`, `layout`, `style`, `children`

---

### Step 3 — Classify (`classifier.py`)

Uses the **Jev model via TypeSafe AI** to semantically classify components.
The system maps normalizer metrics (like component shape count, dimensions, text content) directly to Jev's required parameters and sends requests asynchronously for fast classification.

Supports types: `kpi_card`, `kpi_strip`, `line_chart`, `bar_chart`, `table`, `ranked_list`, `sidebar_nav`, `other`.

**Top-down traversal.** Classification walks the tree from the root: each node is classified, then its children are looked at to decide whether to commit the node as one component or descend into it. Key rules:

- Primitive shapes (and empty / non-component nodes) never count as widgets on their own.
- A container is only split when it has at least two widget-like children (look-ahead).
- If Jev is unsure of the structure but gives `layout_container` a minimum hint, children are still inspected (e.g. page-sized frames with hidden names).
- Page chrome labelled by Jev with high confidence (e.g. `top_navbar`) is kept atomic; its children are not split out.
- `attach_layout` captures raw layout data per component by node id, for later reassembly.

Each component result includes:
```json
{
  "id": "1:480",
  "name": "KPI Card",
  "label": "kpi_card",
  "confidence": 0.99,
  "probabilities": {
    "kpi_card": 0.99,
    "other": 0.01
  },
  "needs_review": false
}
```

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Backend Manager UI |
| `GET` | `/health` | Health check |
| `GET` | `/designs` | List all saved designs |
| `POST` | `/designs` | Save a new design |
| `GET` | `/designs/{id}` | Get raw design JSON |
| `POST` | `/designs/{id}/normalize` | Normalize node tree |
| `POST` | `/designs/{id}/classify` | Classify components |

---

## Setup & Running

### 1. Backend

```bash
cd backend

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install fastapi uvicorn supabase python-dotenv typesafe-sdk

# Create .env
echo "SUPABASE_URL=https://your-project.supabase.co" >> .env
echo "SUPABASE_KEY=your-anon-key" >> .env
echo "JEV_API_KEY=your-jev-api-key" >> .env

# Run
uvicorn main:app --reload --port 8001
```

Open `http://127.0.0.1:8001` for the Backend Manager UI.  
Open `http://127.0.0.1:8001/docs` for Swagger.

---

### 2. Figma Plugin

```bash
cd "figma-plugin/figma report generator"
npm install

# Add your Supabase credentials
# Edit config.local.ts:
#   export const SUPABASE_URL = "https://your-project.supabase.co";
#   export const SUPABASE_KEY = "your-anon-key";

# Build
npm run build
```

**Load in Figma:**
1. Open Figma → Plugins → Development → Import plugin from manifest
2. Select `figma-plugin/figma report generator/manifest.json`
3. Run the plugin, select a frame, click **Extract Design** → **Save to Database**

---

### 3. Supabase Setup

Run this SQL in the Supabase SQL Editor:

```sql
CREATE TABLE IF NOT EXISTS designs (
  id             uuid DEFAULT gen_random_uuid() PRIMARY KEY,
  created_at     timestamptz DEFAULT now(),
  name           text,
  figma_node_id  text,
  design_json    jsonb
);

-- Allow anon reads and writes
CREATE POLICY "allow anon insert" ON public.designs FOR INSERT TO anon WITH CHECK (true);
CREATE POLICY "allow anon select" ON public.designs FOR SELECT TO anon USING (true);
```

---

## Generating a Vista `page.json` from sample designs

The generator (`backend/generator/`) turns classifier output plus the raw Figma tree into a validated
Vista `page.json`. The sample designs are not in the repo (they are company data):

1. Open the Backend Manager UI (`http://127.0.0.1:8001`), load a design with `GET /designs/{id}` and use
   **Download JSON**. Save the file into `backend/samples/` (the name `designs_{id}_<timestamp>.json` is
   what the script looks for).
2. From `backend/`, run:

```bash
python -m generator.run_samples            # every design found in backend/samples/
python -m generator.run_samples 36 44      # only these designs
```

The first run per design calls the classifier once (needs `JEV_API_KEY`) and saves the result to
`backend/samples/classify/`; later runs reuse it. Pages, overlays and per-design reports are written to
`backend/samples/out/`. All three folders are git-ignored.

The dashboard at `/` can also run the generator on saved designs: **Generate** (next to the Design ID
field and on each saved-design row) calls `POST /designs/{id}/generate` and shows the source boxes next to
the generated 12 x 12 tiles, with review flags and the page.json; **Generate all** loops over the saved
designs one at a time (each run calls the classifier) and fills a score table.

`python -m generator.sample_check` compares the generator with the company's sample page and needs the
`handoff/company/` folder; without it the three sample tests are skipped.

---

## Key Design Decisions

**Why delegate Supabase fetch to the UI iframe?**  
Figma's plugin sandbox has unreliable `fetch` support. The UI panel runs in a real browser iframe with full network access, so `code.ts` passes the URL + API key to `ui.html` which performs the actual HTTP request.

**Why does the normalizer de-duplicate bubbled texts?**  
Figma component instances share masters. Without deduplication, the same text string (e.g. `"Revenues"`) appears 2–3× at every ancestor, inflating text counts and causing the classifier to misfire on thresholds like `len(texts) <= 6`.
