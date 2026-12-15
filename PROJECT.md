# figma2code — Project Documentation

One document for the whole repository. It was written by reading the code in this checkout (not from memory of the older docs), and
points to the source file for each claim. Where something could not be determined from the code it says **TODO: confirm**.
Last reviewed 2026-11-13 (security notes in section 16 and new gaps in section 17).

- Older, narrower docs still in the repo: `README.md`, `ARCHITECTURE.md`, `PROJECT_OVERVIEW.md`, `CHAT_SUMMARY.md`,
  `backend/AI_EXPLANATIONS.md`, `backend/SUPABASE_SETUP.md`, `backend/README_HTTPS.md`, `backend/feedback/README.md`,
  `backend/figma_rest/README.md`, `new_designs/README.md`.
- Slides about this project: `presentation_full.md` (31 slides, Marp) and `presentation/` (the 14-slide and 31-slide `.pptx` decks, the technical overview deck, and the scripts that build them).

---

## Contents

1. [What it is](#1-what-it-is)
2. [Quick start](#2-quick-start)
3. [Repository layout](#3-repository-layout)
4. [Architecture and data flow](#4-architecture-and-data-flow)
5. [Tech stack](#5-tech-stack)
6. [Configuration](#6-configuration)
7. [Data and files on disk](#7-data-and-files-on-disk)
8. [Pipeline stages](#8-pipeline-stages)
9. [Output: `page.json` and the generate response](#9-output-pagejson-and-the-generate-response)
10. [API reference](#10-api-reference)
11. [Front end](#11-front-end)
12. [Figma plugin](#12-figma-plugin)
13. [Improving the model: review, batches, training CSVs](#13-improving-the-model-review-batches-training-csvs)
14. [Command-line tools](#14-command-line-tools)
15. [Testing](#15-testing)
16. [Deployment and security](#16-deployment-and-security)
17. [Known limits and gaps](#17-known-limits-and-gaps)
18. [Troubleshooting](#18-troubleshooting)
19. [Glossary](#19-glossary)
20. [Open questions (TODO: confirm)](#20-open-questions-todo-confirm)
21. [Catalog export](#21-catalog-export-get-designsidcatalog)
22. [Mapping and sample data](#22-mapping-and-sample-data)

---

## 1. What it is

**figma2code** turns a Figma dashboard design into a **Vista `page.json`**: a **12 × 12 grid of tiles**, each tile holding a widget
(`column2d`, `bar2d`, `msBar2d`, `line`, `doughnut2d`, `table`, `image`). Next to the page it produces a **review report** that says
what a person must check (low-confidence labels, low text contrast, unplaced parts, where chart values came from, templates that
Vista has not been shown to render).

```
Figma frame ─▶ Supabase (designs) ─▶ normalize ─▶ classify ─▶ generate ─▶ page.json + review report
 (plugin or                           (bucketed      (Jev finds       (grid, widgets,
  Figma link)                          signals)       components;      validation)
                                                      model labels)
```

**Who it is for:** designers and Vista page builders who would otherwise rebuild each dashboard page by hand (TODO: confirm exact team).

**Scope and status:** proof of concept for local use. The output follows the company Vista guide and one sample page, but **no Vista
runtime was available to render it**. The backend has no login and the Supabase policies are open (see [section 16](#16-deployment-and-security)).

---

## 2. Quick start

### 2.1 Backend

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate         # the Dockerfile uses Python 3.11
pip install -r requirements.txt                              # includes typesafe-sdk, scikit-learn, pandas, groq, anthropic
pip install pytest httpx                                     # only for the tests
# create backend/.env  (see section 6)
uvicorn main:app --reload                                    # http://127.0.0.1:8000  (Swagger at /docs)
```

- The app **refuses to start** without `SUPABASE_URL` and `SUPABASE_KEY` (`main.py` raises `RuntimeError("Supabase credentials are missing")`).
- `backend/run_https.sh` starts the same app with a self-signed certificate on `https://localhost:8000` (see `backend/README_HTTPS.md`).
- A one-time SQL script for the table is `backend/setup_supabase.sql` (step-by-step in `backend/SUPABASE_SETUP.md`).

### 2.2 Front end

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173/ (landing) and /app (Vista UI); /api is forwarded to the backend
npm run build          # type-check, then build to frontend/dist (landing + app); FastAPI serves it
npm run build:landing  # landing site only → frontend/dist-landing (the only part meant for a public static host)
npm test               # Vitest unit tests (pure logic, no browser)
```

The Vite dev server forwards `/api` to **`http://127.0.0.1:8001`** by default (`frontend/vite.config.ts`); start the backend on that port
(`uvicorn main:app --port 8001`) or set `BACKEND_URL=http://127.0.0.1:8000 npm run dev`.

### 2.3 Figma plugin

```bash
cd "figma-plugin/figma report generator"
npm install
cp config.local.example.ts config.local.ts     # fill in Supabase URL + publishable key
npm run build
```

In Figma: Plugins → Development → Import plugin from manifest → `manifest.json`. Select a frame, **Extract Design**, then **Save to Database**.
The Supabase host must also be in the plugin's `manifest.json` network allow-list.

### 2.4 Docker (local use only)

```bash
docker build -t vista-poc .
docker run --rm -p 8000:8000 --env-file backend/.env vista-poc
```

Multi-stage image: Node 22 builds the front end, Python 3.11 serves it with the API. No secret is baked in. Mount a volume at
`/srv/backend/.cache` to keep the classifier cache and run summaries.

---

## 3. Repository layout

```
figma2code-new/
├── README.md, ARCHITECTURE.md, PROJECT_OVERVIEW.md, CHAT_SUMMARY.md, PROJECT.md   documentation
├── presentation_full.md, presentation/                                           slides (+ builder scripts and .pptx files)
├── Dockerfile, .dockerignore, .gitignore
├── supabase/schema.sql                      older table definition (creates `designs`; see section 7)
├── new_designs/                             4 invented sample dashboards (plugin-format JSON) + README
│
├── backend/                                 FastAPI app and everything behind it
│   ├── main.py                              all HTTP routes, backend selection, caching, orchestration
│   ├── normalizer.py                        raw Figma JSON → bucketed tree, Jev state
│   ├── regroup.py                           flat-frame regroup (runs before classify and generate)
│   ├── classifier.py                        Jev integration + top-down split into components
│   ├── classify_cache.py                    on-disk cache of classifier results
│   ├── layout_capture.py                    raw layout lookup shared by Jev and ML paths
│   ├── run_summary.py                       saved summary of the last generate run per design
│   ├── component_info.py                    hover popover: facts from the JSON + optional AI explanation (Groq / Anthropic)
│   ├── catalog_export.py                    catalog of every component's text + tile/widget ids (section 21)
│   ├── generator/                           components → page.json
│   │   ├── build_page.py  grid.py  widgets.py  chart_values.py  chart_geometry.py  background.py
│   │   ├── mapping.py  validate_page.py  oversized.py  service.py  package.py
│   │   └── compare.py  run_samples.py  sample_check.py          offline regression / reports
│   ├── figma_rest/                          import from a Figma link (REST API) into the plugin's JSON
│   │   └── url.py client.py convert.py importer.py compare.py cli.py errors.py  (+ tests/)
│   ├── ml/                                  rule-based extractor, model, datasets, retraining
│   │   ├── extractor.py  taxonomy.py  dataset.py  train.py  predict.py  pipeline.py  walk.py
│   │   ├── labels.py  retrain.py  batches.py                    label review, gated retrain, batch training (clean 4-class path)
│   │   ├── review.py  batch_data.py                             tile review, completion, batch CSV files (section 13)
│   │   ├── lint_extract.py  recall_check.py  overlay.py
│   │   └── data/  (dataset.csv, dataset_clean_v3.csv, labels/, candidates/, jev/, truth/, batches.json, batch_files/)
│   ├── feedback/                            review queue → human labels → gated retrain (see its README)
│   ├── fixtures/                            small synthetic designs used by the tests
│   ├── static/dashboard.html                old "Backend Manager" UI, served at /legacy
│   ├── component_clf.joblib                 tracked trained model (see section 8.4 for the path question)
│   ├── make_demo_design.py  make_new_designs.py  setup_supabase.sql  run_https.sh
│   └── test_*.py                            pytest suites
│
├── frontend/                                React + TypeScript + Vite
│   ├── src/  App.tsx  api.ts  types.ts  ops.ts  review.ts  format.ts  batches.ts  labelReview.ts  tileReview.ts  trainingRows.ts ...
│   ├── src/components/  Workspace, SourcePanel, GeneratedPanel, TileReview, ReviewReport, LabelReview, ReviewQueue,
│   │                    BatchesScreen, CsvGrid, TrainingRowsDrawer, DesignTrainingRows, ComponentPopover,
│   │                    DesignsScreen, AddDesignScreen, ScoreScreen, StatusScreen ...
│   ├── src/hooks/  src/figma/  src/landing/  src/lib/
│   └── scripts/static-routes.mjs            per-route index.html for the landing site
│
└── figma-plugin/figma report generator/     code.ts, ui.html, manifest.json, config.local.example.ts
```

---

## 4. Architecture and data flow

```mermaid
flowchart LR
  subgraph Figma
    P[Plugin<br/>code.ts + ui.html]
    R[REST API<br/>api.figma.com]
  end
  P -->|direct insert, publishable key| DB[(Supabase<br/>designs_new)]
  R -->|FIGMA_TOKEN| FR
  subgraph API[FastAPI - backend/main.py]
    FR[figma_rest/<br/>to plugin JSON]
    N[normalizer.py + regroup.py]
    C[classifier.py - Jev]
    M[ml/ - extractor + RandomForest]
    G[generator/ - grid, widgets, validate]
    X[component_info.py - hover AI]
    F[feedback/ + ml/batches.py]
  end
  FR --> DB
  DB --> N --> C --> G
  C -.relabel.-> M --> G
  G --> OUT[page.json + review report]
  OUT --> UI[React app /app<br/>legacy dashboard /legacy]
```

One `uvicorn` process serves the JSON API (also under the `/api` prefix, via `ApiPrefixMiddleware`), the built React app, Swagger at
`/docs`, and the old dashboard at `/legacy`.

### 4.1 What each stage hands to the next

| Stage | Function | Output |
|---|---|---|
| Ingest | plugin `extractNode` / `figma_rest.import_from_url` | row `{name, figma_node_id, file_name, page_name, extracted_at, raw_json}` |
| Normalize | `normalizer.normalize_figma_document` | tree with buckets, shape counts, `content_preview` |
| Jev state | `normalizer.node_to_jev_state` | flat dict of signal keys (no name, no children) |
| Classify | `classifier.classify_design` | `{widgets, parts, skeleton}` |
| Relabel (optional) | `ml.pipeline.relabel_jev_result` | same shape, labels from the model |
| Generate | `generator.service.generate` | `{page, report, layout, source, flags, unplaced, caveats}` |

### 4.2 Orchestration

There is no orchestrator class. `POST /designs/{id}/generate` in `main.py` runs: `validate_target` → `_fetch_design_row` (Supabase) →
`_classify_cached` (cache → Jev → optional model) → `generate_page` → `run_summary.store`. See [8.5](#85-orchestration-caching-errors).

---

## 5. Tech stack

| Layer | Technology (version installed in this environment) |
|---|---|
| Backend | Python 3.11 (`Dockerfile`), FastAPI 0.128.8, Uvicorn 0.39.0, pydantic 2.13.4 |
| Storage | Supabase (`supabase` 2.31.0); default table `designs_new` |
| Classifier | TypeSafe AI SDK `typesafe-sdk` (model `jev-latest`); `ARCHITECTURE.md` notes 0.7.2 |
| ML | scikit-learn 1.6.1, pandas 2.3.3, numpy 2.0.2, joblib 1.5.3, Pillow |
| Hover explanation | `groq` (preferred) or `anthropic` |
| Plugin | TypeScript, esbuild |
| Front end | React ^19.3.0, Vite ^8.3.3, TypeScript ~5.9, Tailwind ^4.3.3, react-router ^7.18.4, Vitest ^5.0.3, shadcn-style `ui/` components |
| Container | Docker multi-stage: `node:22-alpine` → `python:3.11-slim` |

`backend/requirements.txt` is **unpinned** (TODO: confirm production pins).

---

## 6. Configuration

All server settings are read from `backend/.env` (git-ignored).

| Variable | Needed | Meaning |
|---|---|---|
| `SUPABASE_URL`, `SUPABASE_KEY` | **required** | project URL and key; the app exits without them |
| `SUPABASE_TABLE` | optional | table holding designs; default `designs_new` |
| `JEV_API_KEY` | for Jev paths | used by `jev`, `jev_ml`, `auto`; HTTP 500 if missing and no cached result |
| `FIGMA_TOKEN` | for link import | personal access token, scope "File content: read" (`FIGMA_ACCESS_TOKEN` also accepted) |
| `CLASSIFIER_BACKEND` | optional | `auto` (default) \| `jev` \| `jev_ml` \| `ml` \| `labels` |
| `GROQ_API_KEY`, `GROQ_MODEL` | optional | hover AI; code default model `openai/gpt-oss-120b` (`AI_EXPLANATIONS.md` says `llama-3.3-70b-versatile`: TODO: confirm) |
| `ANTHROPIC_API_KEY`, `COMPONENT_AI_MODEL` | optional | fallback AI provider; default model `claude-opus-5-5` |
| `OPENAI_API_KEY`, `DATA_AI_MODEL` | for Mapping | step 1 of Mapping ([22](#22-mapping-and-sample-data)); default model `gpt-4o-mini`. Without `OPENAI_API_KEY` Mapping uses `GROQ_API_KEY` / `GROQ_MODEL` (Groq's OpenAI-compatible API); with neither, Understand answers 503 |
| `MAPPING_REFRESH_MINUTES` | optional | Mapping: when set (e.g. `5`), a background job appends the next time step of values for every mapped design on that interval; unset = off. Also the length of one time bucket (default 60 s) |
| `FEEDBACK_RETRAIN_AFTER` (25), `FEEDBACK_SAMPLE_FRAC` (0.15), `FEEDBACK_LABEL_MIN` / `FEEDBACK_STRUCT_MIN` (0.60), `FEEDBACK_TOLERANCE` (0.0), `FEEDBACK_SEED` (0) | optional | review-and-retrain loop (`backend/feedback/config.py`) |

Front end: `BACKEND_URL` (dev proxy target, default `http://127.0.0.1:8001`).
Plugin: `config.local.ts` holds the Supabase URL and publishable key.

The classifier backends are explained in [8.3.4](#834-backends).

---

## 7. Data and files on disk

### 7.1 Supabase table

The backend reads and writes the table named by `SUPABASE_TABLE` (default **`designs_new`**).

| Column | Meaning |
|---|---|
| `id` | design id (uuid or number depending on the table; the front end treats it as an opaque string) |
| `name`, `figma_node_id` | frame name and Figma node id |
| `file_name`, `page_name`, `extracted_at` | origin (plugin and link import fill these) |
| `raw_json` | the Figma node tree (plugin and link import write this) |
| `design_json` | same tree for rows pasted through `POST /designs`; `main._with_design_json` accepts either column |
| `created_at` | timestamp |

`backend/setup_supabase.sql` creates `designs_new` with **both** `design_json` and `raw_json`. `supabase/schema.sql` and the SQL in `README.md`
still create a table called `designs` with only `design_json`: use `designs_new` + `setup_supabase.sql` (TODO: confirm the live table).

Mapping ([22](#22-mapping-and-sample-data)) adds three tables, created by the "Mapping and sample data" section of `backend/setup_supabase.sql`:
`widget_metric_map` (one metric definition per widget), `metric_values` (the generated values) and `mapping_runs` (when each step last ran).

### 7.2 Local state (git-ignored unless noted)

| Path | Holds |
|---|---|
| `backend/.cache/classify/<id>.json` | cached classifier result per design (key: design id + design hash + `CLASSIFIER_VERSION` + definitions hash) |
| `backend/.cache/runs/<id>.json` | summary of the last generate run per design (counts and tile rectangles only) |
| `backend/.cache/mapping/<id>.json` | Mapping step 1: the model's answer per design (key: design hash + `CLASSIFIER_VERSION`); `?refresh=true` replaces it |
| `backend/.cache/baseline.json` | baseline for `python -m generator.compare` |
| `backend/ml/models/component_clf.joblib` | live model path used by the code (**not present in this checkout**) |
| `backend/component_clf.joblib` | tracked model file: version "1", extractor version "6", 72 designs, 1,224 rows, trained 2026-10-11 |
| `backend/ml/data/dataset.csv`, `dataset_clean_v3.csv` | training data (1,254 rows; the clean one has 4-class labels, `group`, `family`) |
| `backend/ml/data/{candidates,jev,labels,overlays,truth}/` | per-design extraction, Jev answers, hand/Jev labels, screenshots, truth boxes (templates) |
| `backend/ml/data/batches.json` | state of batch training (`ml/batches.py`): the old-design pool, the fixed hold-out, trained and removed designs, and every batch (`format: "clean"` for review-flow batches). Not git-ignored |
| `backend/ml/data/batch_files/` | `batch_<id>.csv` (the reviewed rows of a batch, 143 columns), `batch_<id>.edits.jsonl` (label edits made in the grid), `decisions.jsonl` (every label decision, append-only). Written by the app; **not git-ignored**: decide whether to commit them |
| `backend/ml/data/feedback/` | review queue, human-label log, retrain log (`feedback/`) |
| `backend/samples/` | company designs for offline runs (not committed) |

---

## 8. Pipeline stages

### 8.1 Ingestion

Three ways in; all end as a row in the designs table with the Figma node tree in `raw_json` (or `design_json`).

**Figma plugin** (`figma-plugin/figma report generator/`)
- `code.ts: extractNode(node, depth)` walks the selected frame recursively, **`MAX_DEPTH = 50`**, collecting id, name, type, position/size, fills,
  strokes, characters, auto-layout and typography.
- `ui.html` POSTs `{name, figma_node_id, file_name, page_name, extracted_at, raw_json}` to Supabase's REST endpoint **directly from the plugin UI
  iframe** with the publishable key from `config.local.ts` (the plugin sandbox has unreliable `fetch`). The backend is not involved.

**Figma link** (`backend/figma_rest/`, route `POST /figma/import`)
- `url.py: parse_figma_url` → file key + node id; `client.py: fetch_node`, `fetch_pages` call `api.figma.com` with `FIGMA_TOKEN` (never returned or logged).
- `convert.py: to_plugin_json` rewrites a REST node into **exactly the plugin's JSON**; `importer.py: build_record` builds the same row.
- A file link without `?node-id=` lists the file's frames (`POST /figma/frames`); a link to a page is refused (422). Errors are `FigmaError(message, status)`.
- Importing the same frame with identical JSON adds no row (`"status": "unchanged"`), so no second Jev run is paid.
- `python -m figma_rest compare "<link>"` diffs a REST import against a plugin-saved copy of the same frame.

**Paste JSON / samples**
- `POST /designs` with `{name, figma_node_id, design_json}`; the React "Add design" tab validates in the browser first.
- Samples: `backend/fixtures/*.json`, `new_designs/*.json` (invented dashboards from `backend/make_new_designs.py`).

### 8.2 Normalization

`normalizer.normalize_figma_document(raw, max_depth)` (the classifier path passes `max_depth=8`; default 4):

1. Resolve the root (`document` wrapper or bare node) → `normalize_node` → `prune_internal_metadata` → assert no `_internal_*` key → `check_output_size`.
2. **Bucket** numbers instead of exposing pixels: `aspect_ratio`, `size_magnitude`, `font_tier`, `text_density`, `shape_density`, `roundedness`, `rect_arrangement`.
3. Count shapes per type (line / rect / ellipse / large vs small vector); `content_preview` = texts of the whole subtree (cap 14), de-duplicated.
4. Leaf collapse for tiny subtrees, background-rectangle detection, repeated-row detection.

`is_candidate` drops `size_magnitude == "small"` (≤ 64 px) and `TEXT` nodes. `node_to_jev_state` copies only the signal keys Jev needs (no name, no
children) and adds a `candidate_children` digest (first 6) when a node has ≥ 2 candidate children and ≥ 2 are medium/large/hero.
`OUTPUT_SIZE_WARN_BYTES = 32,768` warns but never raises.

**Example** (`backend/fixtures/design_demo.json`, node `1:14`): raw node 2,270 bytes → Jev state 511 bytes.

```json
{"id":"1:14","figma_type":"FRAME","region":"top","size_magnitude":"large","aspect_ratio":"wide",
 "has_visual_surface":true,"roundedness":"rounded",
 "content_preview":["Net sales","$128.4k","+6.2% vs last month"],
 "metrics":{"text_density":"low","shape_density":"none","font_tier":"heading"}}
```

**Flat frames** (`regroup.py: prepare`, run before classify *and* generate): if the first multi-child node has ≥ 8 children and ≥ 30 % bare leaves, each
large filled rectangle plus the siblings inside its box is wrapped in a synthetic FRAME (`id = regroup:<rect id>`). Gate values are **uncalibrated**
(`GATE_MIN_CHILDREN = 8`, `GATE_MIN_LEAF_SHARE = 0.30`, `CARD_MIN_SIDE = 64`, `MEMBER_INSIDE = 0.80`). The marker `flat-regroup-1` joins the cache key only
when the step fires. Missing raw design or box → size-dependent rules switch off.

### 8.3 Classification

#### 8.3.1 Jev (TypeSafe AI)

- Code: `classifier.py`; `MODEL = "jev-latest"`; call `client.system_one(state=component, questions=questions, model=MODEL)` through `typesafe_sdk` with `JEV_API_KEY`.
  What the acronym **JEV** stands for is not stated in the code or docs (**TODO: confirm**).
- For each candidate node it answers two questions defined by `CRITERIA` / `STRUCTURE_CRITERIA` (sent as `Choice(instructions, criteria)`):
  1. **component_type** — 22 labels: `kpi_card`, `kpi_strip`, `line_chart`, `bar_chart`, `table`, `ranked_list`, `sidebar_nav`, `donut_chart`, `header`,
     `progress_widget`, `activity_feed`, `task_list`, `calendar`, `map`, `profile_card`, `quick_actions`, `promo_card`, `filter_bar`, `search_bar`,
     `pagination`, `badge`, `other`.
  2. **structure** — `single_widget`, `layout_container`, `widget_part`.
- Result per node: label, confidence, probabilities, structure, structure confidence, `needs_review = confidence < 0.7`. The layer **name is not sent**
  (`SEND_NAMES = False`).
- Calls run in parallel (`ThreadPoolExecutor`, `MAX_WORKERS = 4`); `_worker` retries once (2 attempts), then returns an error result
  (`label: None`, `needs_review: true`, `error`). `definitions_hash()` hashes the label/structure definitions into the cache key.

#### 8.3.2 Top-down walk (`classify_design`)

| Jev says | Walk does |
|---|---|
| `single_widget` | emit as a widget, stop |
| `widget_part` | record as a part of its parent |
| `layout_container` | **look ahead** at children; commit as container if ≥ `MIN_WIDGET_CHILDREN` (2) are widget-like, else emit the node as one widget |

Guard rails (constants at the top of `classifier.py`; the `STACK_*` numbers and regroup gate are uncalibrated):
- `MAX_DESCENT = 6`; at the cap the node is emitted and flagged.
- **Page chrome stays whole** when Jev labels it `header`/`sidebar_nav`/`filter_bar`/`search_bar`/`pagination` with confidence ≥ 0.5 (`ATOMIC_*`).
- **Page-sized nodes** (≥ 50 % of the page and ≥ 2 large children) are always looked into (`PAGE_SIZED_SHARE`); a page-sized wrapper with exactly one container child
  and fragment siblings is committed (newest rule, uncommitted in this checkout).
- **Stacked strips** labelled `table` (≥ 3 touching, equal-width strips) stay one table (`STACK_*`).
- Primitive shapes and empty nodes never count as widgets.
- `CLASSIFIER_VERSION = "4"` (bump when the splitter, normalizer or Jev prompt changes).

Cache: `classify_cache.py` stores one JSON per design; an entry is used only if design id, design hash (+ regroup marker), `CLASSIFIER_VERSION` and the
definitions hash match. `?reclassify=true` forces a fresh call.

#### 8.3.3 ML model (rule-based extractor + random forest)

- **Extractor** (`ml/extractor.py`, `EXTRACTOR_VERSION = "6"`): rules pick candidate components (FRAME/GROUP/COMPONENT/INSTANCE/SECTION; long side > 64 px,
  short side ≥ 24; depth ≤ 6; ≤ 400 candidates; lists/tables of similar rows collapse into one component) and measure **123 numeric features** each: geometry
  relative to the page, fills/strokes, text statistics, shape counts, bars, repeated rows, and `name_*` layer-name hints. Features depend on page context,
  so rows must always be built by running the extractor on the **full design**.
- **Model** (`ml/train.py`): two `RandomForestClassifier`s (`n_estimators=400`, `class_weight="balanced_subsample"`, `random_state=0`):
  label model (`chart`, `kpi_card`, `other`, `table`) and structure model (`layout_container`, `single_widget`, `widget_part`).
  Stored with `joblib` as `{version, extractor_version, features, label_model, structure_model, n_rows, n_designs, trained_at, exclude_names}`.
- **Training data:** `ml/data/dataset.csv` (Jev's unchecked labels) → cleaned 4-class `dataset_clean_v3.csv` (1,254 rows, 72 designs). The cleaning script
  is **not in the repository** (TODO: confirm). Labels are cleaned Jev guesses, not hand-measured truth.
- **Training:** `python -m ml.train` — cross-validation with **GroupKFold by design**, then a final fit; refuses a dataset with mixed `extractor_version`.
- **Serving:** `ml/pipeline.py: get_model` reloads when the file's mtime changes; `predict_rows` raises `ExtractorMismatch` (HTTP 409) on a version mismatch;
  confidence < 0.7 → `needs_review`.
- **Labels and taxonomy:** `ml/taxonomy.py` has 27 labels (the 22 Jev labels plus `chart`, `pie_chart`, `combo_chart`, `text_block`, `image`).

#### 8.3.4 Backends

Chosen by `CLASSIFIER_BACKEND` or `?classifier=` per request; every backend returns the same `{widgets, parts, skeleton}`.

| Backend | Components from | Labels from |
|---|---|---|
| `auto` (default) | Jev | trained model if a model file exists, else Jev |
| `jev` | Jev | Jev |
| `jev_ml` | Jev | trained model |
| `ml` | rule-based extractor | trained model |
| `labels` | rule-based extractor | stored label CSV `ml/data/labels/<design_id>.csv` |

**Combining Jev and the model** (`relabel_jev_result`, `merge_label`): Jev decides *which nodes are components*; the model decides *what each is*. Jev's
answer is kept as `jev_label` / `jev_confidence`. With the 4-class model: model `chart` → Jev's chart type if it named one, else `chart`; model `other` → keep
Jev's finer label (`header`, `sidebar_nav`, `filter_bar`…) unless Jev said `kpi_card` / `table` / chart. A component with nothing visible keeps Jev's label and is
flagged; a container whose widget children are all rejected collapses back into one widget. Each widget records `label_source` (`ml` or `jev`). In `jev_ml`
mode only Jev's part is cached, so a retrain needs no new Jev call. No model for `jev_ml`/`ml` → HTTP 503; model from another extractor version → 409.

### 8.4 Generation (`backend/generator/`)

`generator.service.generate` → `build_page.build_page_traced`:

1. **Components** from the result; **page chrome** (`sidebar_nav`, `filter_bar`, `search_bar`, `pagination`) is left out unless `include_chrome`; parts inside the
   frame become components; nested components are absorbed into their parent; loose text and parts are attached by containment, then recorded parent, then nearest.
2. **Mapping** (`mapping.py`): label → widget family.
3. **Grid** (`grid.py`): recursive whitespace XY-cut (bands first, then columns); each region's 12 columns/rows are split by pixel size with largest-remainder
   rounding; tiles are emitted in flow order (Vista tiles have no x/y). `validate_page.flow_positions` replays them first-fit to confirm.
4. **Widgets** (`widgets.py`): text panels, charts, tables, label + bar pairs, image placeholders. A chart template consumes only what it can chart; every other
   text line is kept as an annotation, so nothing is dropped silently.
5. **Chart values** (`chart_values.py`): read only where the design contains them (`value_sources`: `text`, `axis_ticks`, `relative`, `placeholder`, `none`).
   **Chart geometry** (`chart_geometry.py`): bars vs a line is checked against the label. A chart label with confidence < 0.5 does not build a chart unless the
   shapes show bars or a wide vector.
6. **Backgrounds** (`background.py`): `backgroundPaths` rectangles per card and chip; text-contrast check (WCAG ratio < 1.5 likely invisible, 1.5–3 low).
7. **Metadata, validation, report:** page title (large loose text at the top, else the design name unless generic, else first header text); `validate_page.py` checks the
   Vista guide rules; `widgetGroups` get `shared-chart-limits` when ≥ 2 `msBar2d` exist.

| Label(s) | Family → Vista type |
|---|---|
| `kpi_card`, `kpi_strip`, `header`, `sidebar_nav`, `promo_card`, `profile_card`, `quick_actions`, `progress_widget`, `filter_bar`, `search_bar`, `pagination`, `badge`, `activity_feed`, `task_list`, `text_block` | annotation → `column2d` (all chart elements off, content as annotation text) |
| `bar_chart`, `ranked_list` | bar → `bar2d` |
| `line_chart` | line → `line` |
| `donut_chart`, `pie_chart` | donut → `doughnut2d` (no pie template yet) |
| `table` | table → `table` |
| `chart` (unknown type), `calendar`, `map`, `image`, `other`, unmapped | image → `image` placeholder |

`combo_chart` (msCombi2d) has no template and is reported as unmapped. The guide's `comment` widget exists but is not generated.

### 8.5 Orchestration, caching, errors

| Concern | Behaviour (code) |
|---|---|
| Entry point | `uvicorn main:app`; `POST /designs/{id}/generate` |
| Cache | classifier result per design (8.3.2); `_remember` stores only non-empty results |
| No components | HTTP **422**, not cached |
| 0 widgets generated | HTTP **422**, not cached |
| Bad target path / slide id | HTTP 422 (`validate_target`) |
| No model / wrong extractor version | **503** / **409** (`_ml_errors`) |
| Missing `JEV_API_KEY` | HTTP 500 (`_classify_raw`) |
| Jev failure | one retry per node, then a flagged error result |
| Other exceptions | HTTP 500 with the message |
| Run history | `run_summary.store` after every generate (success or failure) |
| Logging | **none**: no use of Python `logging` in the project code (TODO: add) |
| Retries | only inside the Jev worker; none for Supabase or the Figma REST API |
| Health | `GET /health` (plain) and `?deep=true` (Supabase reachable, key set, classifier version/backend, model info) |

Several designs at once: the front end loops one by one (`hooks/useBulk.ts`); `POST /package/plan` resolves targets and finds duplicates;
`POST /package/zip` builds one zip (company layout + `summary.json`).

### 8.6 Packaging for the Vista static API

`generator/package.py` writes `src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json`:
- `slide_id` exactly 5 letters/digits (becomes `contentId` and `slideId`); default `G` + last 4 letters/digits of the design id, made unique across a zip.
- `slide_name` kebab-case; `subject_area` and `topic` lowercase (letters, digits, `-`, `_`); the three path parts must be given together.
- Defaults: design's own value, else the shared value, else the design name, kebab-cased.
- Zip entries are refused (422) while two designs share a path or slide id, or a shared field is invalid.

```bash
cd backend
python -m generator.package 36 --slide-id EC001 --subject-area sales --topic ecommerce --slide-name revenue-summary
```

---

## 9. Output: `page.json` and the generate response

### 9.1 `page.json`

| Field | Type | Meaning |
|---|---|---|
| `contentId`, `slideId` | string (5) | slide id |
| `pageId` | uuid | generated per page |
| `title`, `description` | string | page title (loose top text, design name, or `?title=`) |
| `widgets[]` | object | `widgetId`, `type`, `chart{}`, `annotations{groups[]}` **or** `table{title, columns, rows}`, `dataRequest{moduleCode:"CMP", type:"static", staticData[{id, label, data[{label, value}]}]}` |
| `tiles[]` | object | `tileId`, `cols`, `rows`, `widgetIds[]` — no x/y; flow order on the 12 × 12 grid |
| `footnotes[]`, `widgetGroups[]` | array | e.g. `shared-chart-limits` |
| `backgroundPaths[]` | object | `type` (`rectangle`, `rectangle-leaf`), `color`, `borderColor`, `borderRadius`, `colOffset`, `colSpan`, `rowOffset`, `rowSpan` |

Validation (`validate_page.py`): uuid v4 ids, positive integer `cols`/`rows`, every tile fits the 12 × 12 grid. The rules come from the company guide
(`handoff/docs/TARGET_FORMAT.md` per `mapping.py`; that folder is not in the repo — TODO: confirm).

Trimmed real output (generated offline from `backend/fixtures/design_demo.json`, an invented café dashboard):

```json
{
  "contentId": "GDEMO", "slideId": "GDEMO", "title": "Sales overview",
  "tiles": [
    {"tileId": "ddcc…", "cols": 12, "rows": 1, "widgetIds": ["c2f1…"]},
    {"tileId": "bbe0…", "cols": 3,  "rows": 2, "widgetIds": ["2b89…"]}
  ],
  "widgets": [{
    "widgetId": "c2f1…", "type": "column2d",
    "chart": {"showLabels": "0", "showValues": "0", "theme": "fusion,cigna-light"},
    "annotations": {"groups": [{"id": "header-1-section", "items": [
      {"type": "text", "text": "Sample Roastery", "x": "$chartLeftMargin+40", "fontSize": "20", "font": "Lora", "color": "#3A2A22"}]}]},
    "dataRequest": {"moduleCode": "CMP", "type": "static",
      "staticData": [{"label": "gdemo-widget-1-collection-1", "data": [{"label": "header", "value": 1}]}]}
  }],
  "backgroundPaths": [{"type": "rectangle", "color": "#FFFFFF", "colOffset": 0, "colSpan": 12, "rowOffset": 0, "rowSpan": 1}]
}
```

### 9.2 `POST /designs/{id}/generate` response

`{page, report, layout, source, flags, unplaced, caveats, classifier, target_path?}`

- `report`: `validation_errors`, `needs_review` + `review_reasons`, `unverified_templates`, `low_contrast_text`, `parts_not_placed`, `value_sources`, `regroup`, page title source, …
- `layout`: one entry per tile (`tile_id`, `col`, `row`, `cols`, `rows`, `widget_types`, `title`, `source_node_ids`, `flagged`, …); the React app draws this — it never places tiles itself.
- `source`: the page frame size and the classified boxes; `flags`: **attention** vs **info** (`service.reason_kind`); `unplaced`; `caveats` (unverified templates).
- `classifier`: where the classification came from (`cached`, `fresh`, `fresh (cache outdated)`, with ` + ml`; or `ml` / `labels`).

---

## 10. API reference

Routes are served at `/…` and also under `/api/…`. Interactive docs: `/docs`.

| Method + path | Purpose |
|---|---|
| `GET /health[?deep=true]` | liveness; deep check of Supabase, key, classifier version/backend, model |
| `GET /designs`, `GET /designs/{id}` | list (with `total`, `limit`, `offset`) and fetch saved designs |
| `POST /designs` | save a pasted design (`name`, `figma_node_id`, `design_json`) |
| `GET /figma/status`, `POST /figma/frames`, `POST /figma/import` | Figma link import |
| `POST /designs/{id}/normalize` | normalized tree |
| `POST /extract`, `POST /designs/{id}/extract` | rule-based extractor output (`?features=true` for all features) |
| `POST /designs/{id}/classify` | classification (`?reclassify=true`, `?classifier=`) |
| `GET /designs/{id}/components/{node_id}` | hover facts for one component (`?ai=true` adds an AI explanation) |
| `POST /designs/{id}/generate` | page.json + report (`reclassify`, `include_chrome`, `slide_id`, `title`, `subject_area`, `topic`, `slide_name`, `classifier`) |
| `GET /designs/{id}/catalog` | catalog export: every classified widget with all its visible text and the generator's `tile_id` / `widget_id` (`classifier`); never calls Jev or Figma; every number is a design placeholder; section 21 |
| `POST /package/plan`, `POST /package/zip` | targets/duplicates for several designs; zip with `summary.json` |
| `GET/PUT /designs/{id}/labels` | stored labels of a design; save corrections (marked reviewed). The save is also the reviewer's decision: the answer has a `review` block, and when the last flagged component is decided the design is stored as training rows and joins the open batch |
| `GET /ml/retrain`, `POST /ml/retrain` | status; background retrain gated on cross-validated macro-F1 |
| `GET /batches`, `DELETE /batches/designs/{id}`, `PUT /batches/designs/{id}/dropped-rows`, `GET /batches/{id}/plan`, `POST /batches/{id}/train` | batch-wise retraining (`ml/batches.py`). `GET` adds `n_rows` (rows in the batch file) to each review-flow batch. Train is always a button press: `{tolerance, force, allow_ungated}`; 202, poll `GET /batches`. A design joins a batch through its review, not through this API |
| `POST /batches/designs` | legacy: adds a design with saved labels to a *legacy* batch (no training-row file, 27-class training). It answers 409 while the open batch is a review-flow batch. The app no longer calls it |
| `GET /designs/{id}/review[?classifier=]` | the components to decide (`needs_review` widgets) with what the pipeline and Jev answered, the reviewer's decision, progress, stale labels, and the batch holding the design's rows; 422 if never classified (reads the cache only, never calls Jev) |
| `POST /designs/{id}/review/complete` | store the design as training rows and put it in the open batch (also puts a removed design back, or stores a design with nothing to review); 409 with the reason if it cannot |
| `GET /training-data/{base\|batch id}/rows` | a page of a training CSV: `columns=key\|all`, `page`, `page_size` (max 200), `q`, `column`+`value`, `changed_only`, `design_id`; each row has `changed`; the answer says whether the rows are `editable` and why not |
| `GET /training-data/{base\|batch id}/download` | the CSV as stored |
| `PUT /training-data/{batch id}/rows/label` | change one row's `label` (`chart`, `kpi_card`, `table`, `other`; `{design_id, node_id, label}`); 404 unknown row, 409 trained batch, 422 other labels, 403 for `base` |
| `GET /designs/{id}/training-rows` | the same page, only this design's rows from its batch file; 404 until it is in a batch |
| `POST /designs/{id}/review-queue`, `GET /review-queue`, `POST /review-queue/label` | components the model is unsure about, and a reviewer's label (`feedback/`) |
| `GET /feedback/status`, `POST /feedback/retrain` | state of the human-label loop; force a gated retrain |
| `GET /mapping`, `GET /designs/{id}/mapping` | Mapping: every design's status; one design's domain, widgets with definitions, confidence, reviewed flag, latest values, and `status` (when each step ran). Section 22 |
| `POST /designs/{id}/mapping/understand` · `/generate` · `/apply` | Mapping's three steps: the model describes the metrics (`?refresh=true`), Python generates values (`?steps=12`), the page is built with them; 409 when run out of order. Section 22 |
| `PUT /designs/{id}/mapping/{widget_id}`, `POST /designs/{id}/mapping/refresh`, `POST /designs/{id}/mapping` | correct one widget's metric (marked reviewed); append the next time step; all three steps in one call |
| `GET /data/{metric_id}[?design_id=]` | the latest generated values of a metric (for a future Vista API data source) |
| `GET /legacy` | old Backend Manager page (`static/dashboard.html`) |

HTTP codes used: 200/202, 403 (the read-only base dataset), 404 (not found), 409 (model/extractor version, already reviewed, running job, trained batch), 422 (validation, nothing to generate), 500, 503 (no model).

---

## 11. Front end

`frontend/` — React + TypeScript + Vite; one codebase, two builds (landing site at `/`, Vista app at `/app`). All requests use relative URLs under `/api`
(`api.ts` is the only place that calls `fetch`). Fonts are bundled; design tokens are CSS variables in `tokens.css`.

**Vista app screens** (state in `App.tsx`; no router):
- **Designs:** list with search, pagination, per-row Open / Normalize / Classify / Generate / View JSON, bulk bar (Normalize, Classify, Generate, Download zip on ticked rows,
  one at a time with progress, Stop, Retry), shared Subject area / Topic.
- **Workspace** (one design): source panel beside the 12 × 12 generated panel, review report, raw JSON, saved-JSON drawer, Package details, hover popover with component facts
  (and an AI explanation), JSON drawers for each step including **Catalog JSON** (section 21). **Review from the tiles:** a tile marked Review opens a control with the flagged
  components and the four classes; a progress line ("3 of 5 flagged components reviewed"), stale-label warnings and the batch the design's rows are in sit above the panels.
  Below: **Review labels**, **Training rows of this design** (once the design is in a batch) and **Review queue**.
- **Add design:** paste a plugin export (validated in the browser; "Insert sample JSON") or import from a Figma link.
- **Score all:** generates every design and tabulates widgets, tiles, attention/info items, errors and time.
- **Batches:** every batch with "n of 10 designs", its designs (View CSV, Rows, Remove), Train when a batch is full, the result of the last run, and **Base dataset (read-only)**. Designs join a batch
  from the Workspace review (a removed design can be put back here with Add back). The CSV drawer (`CsvGrid`) is shared with the Workspace.
- **Mapping:** every design's mapping status (search, pages of 20, **Run all 3 steps**, **Open**); one design shows the three steps as numbered buttons
  (**1 · Understand (GPT)**, **2 · Generate data (Python)**, **3 · Map to design**), the widget table (Edit corrects a metric), Refresh data, a live demo and the 12 × 12 panel with
  the generated values. Section 22.
- **Status:** `GET /health?deep=true`.

**Structure:** `src/api.ts`, `types.ts`, `ops.ts` (Normalize/Classify/Generate wording), `review.ts` (report grouping), `format.ts`, `designs.ts`, `package.ts`,
`labelReview.ts`, `batches.ts`, `componentPopover.ts`, `tileReview.ts` (tile state and review wording), `trainingRows.ts` (grid query and edit rules), `mapping.ts` (Mapping: step states, wording, the edit form); `components/`, `hooks/` (`useBulk`, `usePlan`, `useScore`, `useHoverCard`, …), `figma/` (link form + hook),
`landing/` (marketing site: `/`, `/technicality`, `/limits`, `/about`). Pure logic has Vitest unit tests; there are no component or browser tests.

**Deploying:** only the landing site is meant for a public host (`npm run build:landing` → `frontend/dist-landing/`). Never deploy the backend or the app.

---

## 12. Figma plugin

`figma-plugin/figma report generator/`: `code.ts` (sandbox logic), `ui.html` (panel and the actual network call), `manifest.json`, `config.local.ts` (URL + key),
`package.json` (esbuild build). Flow: select frame → **Extract Design** → **Save to Database**. The saved row uses the columns in [7.1](#71-supabase-table).
The compiled `code.js` and `config.local.*` are ignored by `.gitignore` (but see [16](#16-deployment-and-security)).

---

## 13. Improving the model: review, batches, training CSVs

The model's labels come from Jev's (cleaned) guesses, so training on new designs only helps if a person corrects them first. The flow below is built on
**batches** (`ml/batches.py`); the older label editor, gated retrain and feedback queue are still in the repo (end of this section).

```
Workspace: tile marked Review -> pick chart / kpi_card / table / other for each flagged component   (PUT /designs/{id}/labels)
  -> last flagged component decided -> the design's rows (143 columns) are written to the open batch's CSV, the design joins the batch
  -> 10 designs: the batch closes ("ready to train")                                               (BATCH_SIZE = 10, nothing trains yet)
  -> a person presses Train -> batch rows + replay sample of old designs -> candidate model -> two gates -> live model or kept
  -> every CSV can be viewed, searched, downloaded and (before training) corrected in the app
```

**Review from the tile.** `GET /designs/{id}/review` lists the *flagged* components: the classifier's **widgets** with `needs_review` (class or structure confidence
below 0.7, or a note). Parts and containers are not asked about. A tile with undecided flagged components shows the amber **Review** badge; clicking it opens a
control next to the tile with each component's name, label, confidence, what the model said (`label`) and what Jev said (`jev_label`), and the four classes to
pick from. A pick is saved at once through `PUT /designs/{id}/labels` (`confirm_rest: false`); the design shows "3 of 5 flagged components reviewed". A reviewed
tile stops being amber unless something other than low confidence flags it; the hover popover is unchanged (it is hidden only while a review control is open). The full **Review labels** editor still works and its
save counts as decisions too (a fine label is collapsed to its class by `feedback/collapse.py`). Without a trained model (`ml/models/…` is missing here) the
pipeline's answer is Jev's, so the control shows only "Jev: …".

**Decisions** are appended to `ml/data/batch_files/decisions.jsonl` (`design_id, node_id, label, jev_label, source, at`); the latest per component wins and earlier ones
stay in the log. A decision is reused only while Jev's answer for that component is what it was when the person decided; if the design was classified again and the
answer changed, or the component is gone, the decision is listed as *stale* in the Workspace, is not reused, and the component counts as undecided.

**Completion** (`ml/review.py`): when every flagged component is decided, the extractor runs on the **whole** design (`pipeline.jev_rows`, the Jev-chosen
components, the same nodes as the base dataset) and the rows are written to `ml/data/batch_files/batch_<id>.csv`, then the design joins the open batch
(`batches.add_design(clean=True)`). Saving again replaces the design's rows (key = `design_id` + `node_id`, never duplicates). It is skipped, with the reason shown, when
the design is in a trained batch (rows are read-only), was removed from a batch (use **Add back**), or is part of the old training data (the 72 designs, the hold-out).
A design with nothing to review is stored with **Add to batch** (`POST /designs/{id}/review/complete`).

**The rows** have exactly the 143 columns of `ml/data/dataset_clean_v3.csv` (`ml/batch_data.py` builds them from the extractor's column lists and a test compares the header):

| Column | Value |
|---|---|
| `extractor_version` | the current `EXTRACTOR_VERSION` (`"6"`); a file with another version is refused ("mixed versions") |
| `group`, `family` | `norm_name(design_name)` and `Dashboard` / `Health` / `Design` (as `clean_dataset.py`) |
| `label` | the reviewer's class where a person decided; otherwise Jev's fine label collapsed to the 4 classes (no table-row or table-frame fixes of `clean_dataset.py`); blank for containers |
| `label_jev` | Jev's own fine answer, never changed (edits included) |
| `structure`, `jev_conf` | Jev's structure and confidence |
| `review_flags` | `low_conf` (< 0.8), `review_target_class`, `kpi_card_small`, `was_kpi_strip`, `was_ranked_list`, `widget_label_on_container`, plus `human_reviewed` / `human_changed` |
| `dup_features` | 1 for a feature vector equal to an earlier row of the same file |
| `notes` | `reviewed` for a decided or edited row, else `jev <confidence>` |

The base dataset is **never written**. Batch files are merged with it only at training time. `changed` (not a stored column) is true when `label` differs from
`label_jev` after collapsing Jev's fine label to the 4 classes (so `bar_chart` → `chart` is not a change). In the base file this also shows the rows `clean_dataset.py` fixed (175).

**Batches** (`ml/batches.py`): the open batch takes designs by themselves; at `BATCH_SIZE = 10` it closes ("Ready to train") and the next design opens a new one. A person can
still remove a design (its rows leave the file, it is never trained on) or drop single rows (**Rows**). Review-flow batches carry `"format": "clean"` in `batches.json`; a batch
without it is a legacy batch (trained on `dataset.csv` with fine labels, kept for old data and tests).

**Train** (`POST /batches/{id}/train`, only on a button press): batch rows (minus dropped rows and `dup_features = 1`) + a replay sample of old designs from
`dataset_clean_v3.csv` and from batches trained earlier (ratio 1.0, with a top-up so a class has at least 8 rows); hold-out designs, removed designs and designs sharing a `group` with a
hold-out design are never trained on. The candidate replaces the live model only if it passes both gates: cross-validated macro-F1 grouped by design (when the live model has a stored score)
and macro-F1 on the fixed hold-out of `HOLDOUT_SIZE = 10` old designs against a reference model fitted without them. The old model is kept as `component_clf.prev.joblib`; a rejected
batch stays closed and can be retried. Mixed extractor versions are refused. The **live model** is `ml/models/component_clf.joblib`, else the tracked `backend/component_clf.joblib`
(the 4-class model); with neither there is nothing to gate on, so it refuses unless `allow_ungated` is sent. An accepted model is written to `ml/models/`, so `auto` starts using it.

**Viewing and editing the CSVs.** Batches screen: **Base dataset (read-only)**, and **View CSV** on each batch and each design in it. Workspace: **Training rows of this design**
next to Review labels, once the design is in a batch. The grid shows `design_name, node_id, name, figma_type, text_sample, label, label_jev, structure, jev_conf, review_flags` and a
changed flag (changed rows highlighted); **Show all columns** reveals all 143; search, a column filter, "changed only" and pages (50 rows) are done by the backend. **Download CSV** gives the
file as stored. Only `label` is editable, with the 4 classes, in a batch that was not trained; after training the rows are read-only and the grid says why, and the base dataset never
changes. An edit keeps `label_jev`, is appended to `batch_<id>.edits.jsonl` (`design_id, node_id, old, new, at`) and to the decision log, so saving the design again does not undo it. The
Workspace section and the Batches screen use the same `PUT /training-data/{batch}/rows/label`.

**Older mechanisms, still present**

| Mechanism | Where | State |
|---|---|---|
| **Label review** | `ml/labels.py`, `GET/PUT /designs/{id}/labels`, `LabelReview.tsx` | The full editor (27 fine labels + structure). Its save is the path of every decision above and also writes `ml/data/labels/<id>.csv`. |
| **Gated retrain** | `ml/retrain.py`, `GET/POST /ml/retrain` | Trains on `dataset.csv`-style fine labels; not part of the flow above. |
| **Feedback queue** | `backend/feedback/`, `/review-queue…`, `/feedback…`, `ReviewQueue.tsx` | Its own queue (confidence < 0.60 plus a random 15 %), append-only `human_labels.csv`, and its own retrain after 25 labels. It needs a model at `ml/models/` (503 otherwise). Not connected to batches; `feedback/collapse.py` and `rows.py` (`norm_name`, `family`) are reused by the flow above. |

Rules shared by the loops: extractor version must match (mixed versions are refused), group-by-design keeps cross-validation honest, earlier labels are never
overwritten in a log, and a design from a held-out group is never trained on. Details for the feedback loop: `backend/feedback/README.md`.

---

## 14. Command-line tools

Run from `backend/`.

| Command | Purpose |
|---|---|
| `uvicorn main:app --reload` | run the API |
| `python -m generator.run_samples [ids]` | generate every saved design in `backend/samples/` (calls Jev once per design if no cached result) |
| `python -m generator.compare [--accept]` | regression check against `.cache/baseline.json` (no Jev calls) |
| `python -m generator.package <id> --slide-id … --subject-area … --topic … --slide-name …` | write `page.json` at the Vista path |
| `python -m generator.sample_check` | diff against the company sample (needs `handoff/company/`) |
| `python -m generator.validate_page path/to/page.json` | validate a page against the guide rules |
| `python -m figma_rest compare "<link>"` / `frames "<link>"` | compare REST import with the plugin copy / list a file's frames |
| `python -m ml.dataset extract \| prefill \| merge \| status` | build the labelled dataset |
| `python -m ml.train` | cross-validate and train (`--no-names` drops layer-name features) |
| `python -m ml.predict design.json` | predict components with the trained model |
| `python -m ml.walk [design.json] / evaluate` | model-driven walk; `evaluate` holds out a kit or design |
| `python -m ml.recall_check RAW_DIR` | does the extractor find each truth widget as one component |
| `python -m ml.lint_extract RAW_DIR` | count extractor defects per design |
| `python -m ml.retrain status \| run` | gated retrain (label review loop) |
| `python make_new_designs.py` | regenerate the four invented sample designs |

---

## 15. Testing

```bash
cd backend && python -m pytest            # needs typesafe-sdk installed (or stubbed) to import main.py
cd frontend && npm test                   # Vitest
```

Backend suites (`backend/test_*.py`, `backend/figma_rest/tests/`): normalizer, classifier, generator, API (FastAPI `TestClient`, fake Supabase, stubbed classifier,
no network), packaging, regroup, text attach, compare, oversized, stacked tables, surface guard, run summary, ML (extractor, dataset, train/predict, pipeline),
retrain/labels, batches, the review flow and batch files (`test_batch_flow.py`: completion, no duplicates, 143 columns, closing at the batch size, training gates, CSV reads, edits, downloads), feedback,
component info, catalog export, Figma REST (round-trip, no network). Three generator tests read `handoff/company/` and are skipped when it is absent.
`backend/conftest.py` makes the tests independent of any installed model. Test data is synthetic; no company data is committed.
Without `typesafe-sdk` installed, tests that import `main`/`classifier` error on import (use the real package or a stub).
Last run (Nov 2026, `typesafe-sdk` stubbed): backend 618 passed, 3 skipped; front end 164 tests in 19 files, `npm run build` clean. The training tests use small synthetic designs; a real training of the
~1,300-row dataset (400-tree forests, cross-validated) takes minutes and has not been timed here.

---

## 16. Deployment and security

- **Local use only.** The backend holds the Supabase, Jev, Figma (and AI) keys, reads real designs, has **no login and no CORS configuration**. The `Dockerfile` says so.
- **Row-level security is open** for the proof of concept (anon select/insert) in `setup_supabase.sql` and the README SQL; tighten before real data.
- **Secrets in git:** `.env` files are ignored, but `git ls-files` shows `figma-plugin/figma report generator/config.local.ts` and `config.local.js` as **tracked** despite
  the `.gitignore` rule (they hold the Supabase URL and publishable key). `backend/cert.pem` and `key.pem` exist locally and are ignored. Review and untrack the tracked files
  (TODO: confirm and rotate keys if they were pushed).
- **Shared copy of the project (review 2026-11-13):** the copy in the project folder has **no `.gitignore` or `.dockerignore`**, and it contains `backend/key.pem`
  (an RSA private key for a self-signed `CN=localhost` certificate, valid until 2027-10-29), `backend/cert.pem`, and `config.local.ts` with a live `sb_publishable_…` key.
  Without `.dockerignore`, `COPY backend/ ./` in the `Dockerfile` also puts `key.pem` and any `backend/.env` into the image. Restore both ignore files before
  sharing or building from this copy, and generate the certificate locally with `run_https.sh` instead of distributing it.
- **HTTPS (local):** `backend/run_https.sh` generates a self-signed certificate; browsers show a warning (see `backend/README_HTTPS.md`).
- Only the landing site may be deployed publicly (`frontend/dist-landing`).

---

## 17. Known limits and gaps

From the code and the older docs:

- **`POST /designs` writes the wrong column:** it inserts `design_json` (`backend/main.py:201`), but the plugin's table stores the tree in `raw_json`. Unless the table
  also has a `design_json` column, the front end's *Paste JSON* save is rejected by Supabase. The fix is to write `raw_json` (reads already accept either column).
- **Model file in the source tree:** `backend/component_clf.joblib` (15 MB binary) is kept beside the code; consider Git LFS or a release artifact.
- **Repository size and clutter:** about 70 per-design CSVs each in `ml/data/candidates/` and `ml/data/jev/`, two dataset versions, and overlapping docs
  (`README.md` 64 KB, this file 62 KB, `ARCHITECTURE.md`, `PROJECT_OVERVIEW.md`, `CHAT_SUMMARY.md`). Consider making this file the single reference and trimming the others.

- **No Vista runtime** to confirm the output; `table` and image templates, label + bar pairs, chart `paletteColors`, annotation offsets and chip margins are unverified.
- **Jev output varies between fresh runs**; results are cached per design, so reruns are stable until the design, `CLASSIFIER_VERSION` or definitions change.
- **Chart values** come only from numbers in the design; line and area charts get placeholder values; donut segments are generic unless text/legend exists.
- **Many thresholds are uncalibrated** (`STACK_*`, regroup gate, weak-label 0.5, grid tolerances, contrast levels) and were tuned on a handful of designs.
- **Flat frames** are handled approximately (`regroup.py`) and only at the frame's first multi-child node.
- **Training labels are not truth:** they are cleaned Jev labels; `ml/data/truth/` holds empty templates, so component recall has not been measured against hand-measured boxes.
- **A 4-class model cannot overrule Jev's finer labels** (e.g. `ranked_list` rows of a table).
- **Text panels** (KPI cards, headers, feeds) are annotation-only `column2d`; `combo_chart` and pie charts have no template.
- **No logging or metrics**, no retries for Supabase/Figma, no Jev call counter (cost per run cannot be measured today).
- **Local-only state:** `.cache/` and the model are not in git; a fresh clone starts without a cache and, under `auto`, falls back to Jev labels if no model file exists.
- **Model path mismatch:** code loads `ml/models/component_clf.joblib`; the tracked file is `backend/component_clf.joblib`. Only batch training falls back to the tracked file (to gate against it); the
  classifier backends and the feedback queue still need a model in `ml/models/`, which the first accepted batch creates.
- **Dependencies unpinned**; `typesafe-sdk` version only documented.
- **Overlapping retrain mechanisms** (section 13): only batches are connected to the Workspace tile review. The label editor's own data (`ml/data/labels/`), the gated retrain (`ml/retrain.py`, fine labels)
  and the feedback queue (`human_labels.csv`, its own retrain) remain with separate data and gates. Docs also disagree on default ports (8000 vs 8001), the table (`designs` vs `designs_new`) and the Groq default model.
- **Review flow limits:** only widgets with `needs_review` are asked about (parts and containers are not); rows of unflagged components keep Jev's label collapsed to 4 classes, without the table-row and
  table-frame fixes of `clean_dataset.py` (that script is not in the repo); the reviewer is not recorded in the decision log; `dup_features` is computed within a batch file only; a training run has no
  progress bar (the screen polls until it ends); a batch's rows, edit log and decisions are plain files that nothing backs up.

---

## 18. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Backend "unreachable", `[Errno 8] nodename nor servname provided` | `SUPABASE_URL` host does not resolve (project deleted/renamed). Put the new URL and key in `backend/.env` and restart (`--reload` does not watch `.env`). Check `/health?deep=true`. |
| Supabase errors about a missing table or column | The code uses `SUPABASE_TABLE` (default `designs_new`). Run `backend/setup_supabase.sql`; plugin saves need `raw_json`, `POST /designs` writes `design_json`. |
| Plugin: "Failed to fetch" / saves blocked | Old Supabase host in `config.local.ts` or missing from `manifest.json` network allow-list. |
| Plugin: `PGRST204 … column` | The table lacks the column the plugin sends (`raw_json`). |
| `ModuleNotFoundError: typesafe_sdk` | `pip install -r requirements.txt` (the package is listed there). |
| HTTP 500 "JEV_API_KEY is not set" | Add the key, or use a backend that needs no Jev (`ml`, `labels`) / a cached result. |
| HTTP 503 "No trained model yet" | `python -m ml.train`, and make sure the file is where `ml/train.py: MODEL_PATH` points. |
| HTTP 409 extractor version | The model or dataset was built with another `EXTRACTOR_VERSION`; re-extract, merge, retrain. |
| HTTP 422 "classifier returned no components" | A flat/ungrouped frame; try the regroup path or another design. Not cached. |
| Front end shows nothing / "Couldn't reach the server" | Backend not running, or the Vite proxy target port differs (`BACKEND_URL`). |
| `/app` is 404 after building | FastAPI looks for `frontend/dist` at start-up; restart uvicorn after `npm run build`. |
| Hover AI says unavailable | Set `GROQ_API_KEY` (or `ANTHROPIC_API_KEY`) in `backend/.env` and install the package. |

---

## 19. Glossary

- **Vista:** the company's reporting platform that consumes `page.json` (outside this repo).
- **Tile / widget:** a tile is a rectangle of cols × rows on the 12 × 12 grid; a widget is the chart/table/text it holds.
- **Component:** a node the classifier decided is one widget (KPI card, chart, table, …); **part:** a fragment of a widget; **container:** a wrapper split into several widgets.
- **Skeleton:** every visited node with its role (`root`, `container`, `widget`, `part`) and layout data.
- **Jev:** the TypeSafe AI model `jev-latest` used as the semantic classifier (acronym: TODO: confirm).
- **Page chrome:** sidebar, filter bars, search, pagination — left out of the tiles unless `include_chrome`.
- **Kit / family:** the design set a training design came from (`Design`, `Dashboard`, `Health`); used to hold out whole styles in evaluation.
- **Extractor version:** `EXTRACTOR_VERSION`; stamped on candidate rows, datasets and models; mismatches are refused.
- **Flagged component:** a classified widget with `needs_review` (class or structure confidence below 0.7): the ones a person must decide before the design counts as reviewed.
- **Decision:** a person's 4-class label for a component (`chart`, `kpi_card`, `table`, `other`), appended to `decisions.jsonl`; the latest one wins.
- **Batch / batch file:** the designs reviewed together (10 per batch) and the CSV of their rows in the format of `dataset_clean_v3.csv`; trained on, with a replay sample, when someone presses Train.
- **Replay:** old designs mixed into a training run so the new model does not forget them. **Hold-out:** fixed old designs never trained on, used only to check a new model.
- **`changed` row:** a row whose `label` differs from Jev's `label_jev` after collapsing Jev's fine label to the 4 classes.

---

## 20. Open questions (TODO: confirm)

1. What **JEV** stands for.
2. Which model file is deployed (`backend/component_clf.joblib` vs `ml/models/component_clf.joblib`), and where the dataset-cleaning script (`clean_dataset.py`, not in the repo) lives.
3. The live Supabase table name and columns (`designs_new` with both `raw_json` and `design_json`?).
4. Production dependency pins and the intended Groq default model.
5. Where the company guide (`handoff/docs/TARGET_FORMAT.md`) and the Vista runtime that reads `…/dashboard/…/page.json` are; no `dashboard.page.json` file exists in this repo.
6. Whether the older mechanisms (the label editor's own data, the gated retrain, the feedback queue) are kept now that the Workspace review feeds batches, and whether `ml/data/batch_files/` and `batches.json` belong in git.
7. Whether `config.local.ts` / `config.local.js` should be untracked and the keys rotated, and whether `backend/key.pem` / `cert.pem` were ever pushed.
8. Whether logging, retries and a Jev call counter should be added, and the team's actual evaluation setup for benchmarks.

---

## 21. Catalog export (`GET /designs/{id}/catalog`)

A plain, complete list of what each component of a design contains, tied to the page the generator builds. It exists so people or agents can later replace the design's placeholder data; it does
**not** map metrics to real data sources and does not change how `page.json` is generated.

**Notice (also returned in every response):** *every number or value in this export is a design placeholder (`is_sample=true`). Do not use it as real data.*

**In the app:** the Workspace has a **Catalog JSON** button (next to Normalized, Classifier and Generated JSON) that opens the export in the same drawer with Copy JSON and Download. It is enabled once the design is
classified; before that the drawer shows the 422 message. The JSON is built on every request and stored nowhere.

**How it works** (`backend/catalog_export.py`, route in `main.py`; also reachable under `/api`; `?classifier=` as on `/classify`):
- Reads the saved design (`raw_json` / `design_json`) and the **stored classification** only: it makes **no Jev call** and no Figma call. A design that was never classified answers `422` ("classify it first"); an unknown id `404`.
- Runs `regroup.prepare` first (so `regroup:<id>` nodes exist) and `generator.service.generate(…, design_id=…)` in memory for the tile and widget ids. It writes no file and does not call `run_summary.store`.
- Ids are the generator's own and are stable for a design (`stable_ids`), so they equal those of a `POST /designs/{id}/generate` for the same design and classification.

**Response** (`schema_version` `"1"`):

| Field | Meaning |
|---|---|
| `schema_version`, `design_id`, `design_name` | contract version, id and name of the design |
| `frame` | `{node_id, width, height}` of the page frame |
| `source` | `raw_json` |
| `extracted_at` | ISO 8601 UTC time of this export |
| `classification` | `{backend, classifier_version}` |
| `notice` | the placeholder notice above |
| `components[]` | every classified widget, page chrome included, in page reading order (top to bottom, then left to right); none is dropped |

Component: `{node_id, label, confidence, tile_id, widget_id, metric_name, texts[]}`
- `tile_id`, `widget_id`: from the generated page. `widget_id` is `null` when the component is not in a tile or its tile holds several components; `tile_id` is `null` when there is no tile.
- `texts[]`: **every visible TEXT node** of the component's whole subtree (hidden or zero-opacity nodes and blank strings are skipped), taken unchanged from `characters`, as `{node_id, text, is_sample, count?}` in reading order (rows left to right). No cap. Identical strings within one component are collapsed into the first, with `count` (left out when 1).
- `is_sample`: `true` when the string contains a digit, `false` otherwise. Nothing smarter.
- `metric_name`: the first text, in reading order, without a digit; `null` if none. It is a hint, not a fact.

```bash
curl -s http://127.0.0.1:8000/api/designs/<design_id>/catalog | python3 -m json.tool
```

---

## 22. Mapping and sample data

No real data exists for the designs, so Mapping gives every data widget of a classified design a **metric** and **generated sample values**, stores them in Supabase and
builds the page with them. **Every value is generated sample data, not real data**: the API says so in every Mapping answer, the report carries the notice and the app shows a
"Sample data" badge wherever such values appear.

### 22.1 Three steps

| Step | What happens | Model call | Writes |
|---|---|---|---|
| **1 · Understand (GPT)** | `data_synth/context.py` lists every classified widget (type, every visible text in reading order, position and size, page title), read from the **stored** classification only (never Jev; 422 "classify it first"). `data_synth/infer.py` sends them all in **one** call (structured JSON, temperature 0.2), so the page shares one domain. The model only **describes** the data (`data_synth/schema.py`: KPI, bar/line series, donut or table, with unit, range, trend, categories / time axis / segments / columns, `confidence`, `assumptions`); it never writes numbers. The answer is validated and asked for once more if invalid. A widget with little text gets confidence below 0.6 | yes, cached per design hash + classifier version in `backend/.cache/mapping/<id>.json` (**Ask again** / `?refresh=true` ignores it) | `widget_metric_map` (rows a person reviewed are kept) |
| **2 · Generate data (Python)** | `data_synth/generate.py` makes repeatable values from the definitions: the seed is a hash of design id, metric id, label and time bucket, values move gently from step to step. Rules: widgets with the same metric agree; a KPI with a chart's metric equals that chart's total; donut segments add up to exactly 100. **Time steps** (default 12, 2–60) sets the points of each time series | no | `metric_values` |
| **3 · Map to design** | each mapped widget gets its metric's latest values; the page is built with `data=synthetic` (`generator/synthetic.py`): chart and donut `staticData`, the KPI headline in its own style ("$128.4k" → "$131.9k") and its change line, table rows. Filled widgets get `value_sources` = `"synthetic"` and the report a `sample_data` notice. Uses the stored classification and writes **no** run summary, so the Designs list is unchanged | no | `mapping_runs.applied_at` |

Steps run in order: Generate data before Understand, or Map to design before Generate data, answers **409** ("Run Understand first" / "Generate data first"). `mapping_runs`
keeps when each step last ran, so the app shows which are done after a reload; a step is **outdated** when an earlier step ran after it (re-running Understand makes steps 2
and 3 outdated). **Edit** (a person's correction of one widget) marks the row reviewed, generates that metric again and makes step 3 outdated. **Refresh data** appends the next
time step (every refresh is a new step, even several within one bucket: `mapping_runs.bucket`); the app maps to the design again when step 3 was done. The **live demo** does
that every 10 s while the tab is visible. `MAPPING_REFRESH_MINUTES` runs the same refresh for every mapped design in the background (APScheduler, off unless set).

Without a mapping, or without `?data=synthetic`, `POST /designs/{id}/generate` is exactly what it was.

### 22.2 API (also under `/api`)

| Method + path | Answer |
|---|---|
| `GET /mapping` | every design: `status` (`not_mapped` / `mapped` / `reviewed`), `mapped`, `reviewed`, `low_confidence`, `domain`, `last_refreshed` |
| `GET /designs/{id}/mapping` | `domain`, `notice`, `last_refreshed`, `status: {understood_at, generated_at, applied_at, steps}`, `widgets[]` (tile title, label, widget type, metric id, definition, confidence, reviewed, low_confidence, the widget's latest values), `unmapped[]` |
| `POST /designs/{id}/mapping/understand[?refresh=true]` | `{domain, widgets, unmapped, model: fresh/cached, cached, mapped, saved, kept_reviewed, took_ms, status}`; 404, 422 not classified, 503 no key, 502 invalid answer twice |
| `POST /designs/{id}/mapping/generate[?steps=12]` | `{metrics, rows_written, steps, took_ms, status}`; 409 "Run Understand first"; 422 for steps outside 2–60 |
| `POST /designs/{id}/mapping/apply` | the `POST /designs/{id}/generate` answer plus `mapping: [{widget_id, tile_id, metric_id, values_preview}]` and `status`; 409 before steps 1 or 2 |
| `PUT /designs/{id}/mapping/{widget_id}` | body `{definition}` (validated like the model's answer: 422 with the reasons); 404 for a widget not on the page |
| `POST /designs/{id}/mapping/refresh` | the next time step for every metric; 409 before Understand |
| `POST /designs/{id}/mapping[?refresh=&steps=]` | all three steps in one call (kept for earlier callers) |
| `GET /data/{metric_id}[?design_id=]` | the latest values `{label, value}`; 404 when there are none |
| `POST /designs/{id}/generate?data=synthetic` | the page with the latest generated values (any other `data` value: 422) |

### 22.3 Supabase setup (safe to re-run)

Run the **"Mapping and sample data"** section at the end of `backend/setup_supabase.sql` in the SQL editor of the project in `SUPABASE_URL` (the project id is the first part of
that URL). It drops nothing: tables are created if missing, every column the code writes is added if missing (so older versions of the tables are upgraded), the open policies
are re-created and the last line (`notify pgrst, 'reload schema'`) makes the Supabase API see new columns at once. Run it again after pulling a version that adds columns.
Until then every Mapping request answers **503** naming the missing columns and the project, e.g. *"Missing columns: widget_metric_map.label, widget_type; mapping_runs.bucket …
in the SQL editor of Supabase project abcd…"*.

### 22.4 Code

| Path | Holds |
|---|---|
| `backend/data_synth/context.py` | the widgets of one design for the model (reuses `catalog_export`) |
| `backend/data_synth/schema.py` | the definition format (pydantic) |
| `backend/data_synth/infer.py` | the model call (OpenAI SDK; Groq fallback), validation, retry, cache; API keys are never logged or returned |
| `backend/data_synth/generate.py` | the value generator and its rules |
| `backend/data_synth/service.py` | the three steps, refresh, Edit, status, the views; `store.py` reads Supabase (and checks the schema); `scheduler.py` the optional background refresh |
| `backend/generator/synthetic.py` | fills a built page with the values (only with a mapping) |
| `frontend/src/components/MappingScreen.tsx`, `frontend/src/mapping.ts` | the Mapping tab; step states and wording (pure, Vitest) |
| `backend/test_data_synth.py`, `backend/test_mapping_api.py`, `frontend/src/mapping.test.ts` | tests; the model is always stubbed |

**Limits:** a table definition has no row names, so text cells read "Region / State 1", "Specialty 1", …; a KPI shows the generated total and change, other numbers on a card
(for example "▲ 126 this quarter") are left as designed; values are per design (two designs with the same metric id do not share values).
