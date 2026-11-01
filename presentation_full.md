---
marp: true
theme: default
paginate: true
---

# figma2code

### Turning a Figma dashboard into a Vista `page.json`

Technical presentation

**Author / team:** TODO: confirm &nbsp;|&nbsp; **Date:** TODO: confirm

<!--
Notes: figma2code reads a dashboard frame from Figma, finds the KPI cards, charts and tables in it, and writes a Vista page.json (a 12x12 grid of tiles holding widgets) plus a review report that says what a person must check. Everything in this deck was read from the repository (backend/, figma-plugin/, frontend/). Anything I could not determine from the code is marked "TODO: confirm"; benchmark values are "TBD".
-->

---

# Introduction and problem statement

- **Input:** a dashboard frame in Figma (KPI cards, charts, tables, headers, sidebars)
- **Output:** a Vista `page.json` — tiles on a **12 × 12 grid**, each holding a widget (`column2d`, `bar2d`, `msBar2d`, `line`, `doughnut2d`, `table`, `image`)
- **Users:** designers and Vista page builders who rebuild each page by hand today (TODO: confirm exact team)
- **Why it matters:** removes repetitive rebuild work and shows *what still needs a person* (review report)

## Scope and constraints

- Output follows the company Vista guide and one sample page; **never rendered by a real Vista runtime** (`README.md`, Step 4 "Known limits")
- Proof of concept: local use only, no login, open Supabase policies (`Dockerfile` header, `ARCHITECTURE.md` §9)

<!--
Notes: 12x12 comes from generator/validate_page.py (GRID = 12); widget types from generator/mapping.py and generator/widgets.py. The Dockerfile says "FOR LOCAL USE ONLY. Do not put this image on a public host". The guide the output follows is referenced as handoff/docs/TARGET_FORMAT.md in generator/mapping.py but that folder is not in the repository.
-->

---

# Problems with existing approaches

| Approach | Limitation | How our design addresses it |
|---|---|---|
| Rebuild pages by hand | Slow, inconsistent, grows linearly with designs | Automatic pipeline, bulk generate + zip (`POST /package/zip`) |
| Rules on layer names / sizes | Rigid; names are often generic (`Frame 29`, `Desktop - 3`) | Semantic classifier (Jev) + model on ~123 structural features; names not sent to Jev |
| One LLM call for the whole page | Output varies between runs; no per-part confidence | Per-node answers with confidence, top-down walk, per-design cache |
| Output without a quality signal | Everything must be re-checked | `needs_review`, contrast, value-source and unplaced-part flags |
| Closed-box classifier | Cannot improve on our own designs | Trainable random forest + review-and-retrain loop (`feedback/`) |

<!--
Notes: The "existing approaches" column is general reasoning about the problem, not a measurement (TODO: confirm which alternatives the team actually evaluated). Evidence in code: Jev output varies between fresh runs (README Known limits) which is why classify_cache.py exists; generic Figma names are matched in generator/build_page.py (GENERIC_NAME); SEND_NAMES = False in classifier.py.
-->

---

# Our approach

1. **Capture** the Figma tree faithfully — plugin or REST API, same JSON
2. **Normalize** it to bucketed signals (no raw pixels to the classifier)
3. **Classify top-down:** *which nodes are widgets* and *what is each*
4. **Generate** tiles with deterministic code, validate, report

## Key decisions and why

- **Two questions per node** (label + structure) so a wrapper can be split into widgets — a label alone cannot tell a card from a page section
- **Components and labels are separable:** Jev finds components, a trained model can supply labels (`ml/pipeline.py: relabel_jev_result`)
- **Generator is plain code** (`generator/grid.py`) → testable and diff-able (`python -m generator.compare`)
- **Cache** classifier results per design (`classify_cache.py`) → stable reruns, bounded Jev cost

<!--
Notes: Alternatives not chosen: asking an LLM to emit page.json directly (no determinism, no per-part confidence); layer-name rules only (rigid). The deterministic generator is why 400+ pytest tests are possible (backend/test_*.py). The code does not record a formal decision log, so rationale here is inferred from comments and docs: TODO: confirm with the authors.
-->

---

# Architecture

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
    N[normalizer.py<br/>regroup.py]
    C[classifier.py<br/>Jev]
    M[ml/<br/>extractor + RandomForest]
    G[generator/<br/>grid, widgets, validate]
    X[component_info.py<br/>hover facts + AI]
    F[feedback/<br/>review queue + retrain]
  end
  FR --> DB
  DB --> N --> C --> G
  C -.relabel.-> M
  M -.-> G
  C --> X
  M --> F
  G --> OUT[page.json + review report]
  OUT --> UI[React app /app<br/>legacy dashboard /legacy]
```

<!--
Notes: Sources: ARCHITECTURE.md §2, backend/main.py (mount_frontend, /legacy route). One uvicorn process serves /api, the built React app, /docs and /legacy. component_info.py serves GET /designs/{id}/components/{node_id}?ai=true for the hover popover. feedback/ (review queue, gated retrain) and ml/batches.py exist in this checkout; they are extra to the original README.
-->

---

# Tech stack

| Layer | Technology (version) |
|---|---|
| Backend | Python 3.11 (`Dockerfile`), FastAPI 0.128.8, Uvicorn 0.39.0, pydantic 2.13.4 |
| Storage | Supabase (`supabase` 2.31.0), table `designs_new` (`SUPABASE_TABLE`) |
| Classifier | TypeSafe AI `typesafe-sdk` (model `jev-latest`); `ARCHITECTURE.md` notes 0.7.2 |
| ML | scikit-learn 1.6.1, pandas 2.3.3, numpy 2.0.2, joblib 1.5.3, Pillow |
| Hover explanation | `groq` (preferred) or `anthropic` SDK |
| Figma plugin | TypeScript, esbuild |
| Frontend | React ^19.3.0, Vite ^8.3.3, TypeScript ~5.9, Tailwind ^4.3.3, react-router ^7.18.4, Vitest ^5.0.3 |
| Packaging | Docker multi-stage (node:22-alpine → python:3.11-slim) |

- `backend/requirements.txt` is **unpinned** (versions above = installed locally; TODO: confirm production pins)

<!--
Notes: Versions were read with pip list in the local environment and from frontend/package.json. The model file was trained under scikit-learn 1.6.1 (CHAT_SUMMARY.md). The typesafe-sdk version is only documented, not pinned.
-->

---

# Configuration (`backend/.env`)

| Variable | Needed | Purpose |
|---|---|---|
| `SUPABASE_URL`, `SUPABASE_KEY` | required | app refuses to start without them |
| `SUPABASE_TABLE` | optional | default `designs_new` |
| `JEV_API_KEY` | for Jev paths | `jev`, `jev_ml`, `auto` (HTTP 500 if missing and no cache) |
| `FIGMA_TOKEN` | for link import | also accepts `FIGMA_ACCESS_TOKEN` |
| `CLASSIFIER_BACKEND` | optional | `auto` (default) \| `jev` \| `jev_ml` \| `ml` \| `labels` |
| `GROQ_API_KEY`, `GROQ_MODEL` | optional | hover AI; code default model `openai/gpt-oss-120b` |
| `ANTHROPIC_API_KEY`, `COMPONENT_AI_MODEL` | optional | fallback when no Groq key |
| `FEEDBACK_RETRAIN_AFTER` (25), `FEEDBACK_SAMPLE_FRAC` (0.15), `FEEDBACK_LABEL_MIN`/`STRUCT_MIN` (0.60), `FEEDBACK_TOLERANCE` (0.0) | optional | review-and-retrain loop |

<!--
Notes: Read from main.py, classifier.py, figma_rest/client.py, component_info.py and feedback/config.py. AI_EXPLANATIONS.md says the Groq default model is llama-3.3-70b-versatile but component_info.py defaults to openai/gpt-oss-120b: TODO: confirm which is intended.
-->

---

# Pipeline overview

```mermaid
flowchart LR
  A[1. Ingest<br/>plugin / Figma link / paste] --> B[(Supabase<br/>raw_json)]
  B --> C[2. Normalize<br/>regroup + bucket]
  C --> D[3. Classify<br/>Jev top-down walk]
  D --> E{trained model<br/>present?}
  E -->|yes| F[relabel with<br/>RandomForest]
  E -->|no| G[keep Jev labels]
  F --> H
  G --> H[4. Orchestrate<br/>cache, errors, run summary]
  H --> I[5. Generate<br/>grid + widgets + validate]
  I --> J[page.json<br/>+ review report]
```

- Run end to end by `POST /designs/{id}/generate`
- Each step is also an endpoint: `/normalize`, `/classify`, `/extract`

<!--
Notes: The model branch is the default "auto" backend: jev_ml when a trained model file exists, else jev (main.py _backend). The "ml" and "labels" backends use the rule-based extractor to find components instead of Jev.
-->

---

# Data flow: what each stage hands on

```mermaid
flowchart LR
  A[raw_json<br/>Figma node tree] --> B[normalized tree<br/>buckets + texts]
  B --> C[Jev state per node<br/>~0.5 KB]
  C --> D["classification<br/>{widgets, parts, skeleton}"]
  D --> E[components with<br/>pixel boxes]
  E --> F[tiles on 12x12]
  F --> G[page.json + report + layout]
```

| Stage | Function | Output shape |
|---|---|---|
| Normalize | `normalize_figma_document` | tree with `size_magnitude`, `metrics`, `content_preview` |
| Jev state | `node_to_jev_state` | flat dict of signal keys (no `name`, no children) |
| Classify | `classify_design` | `{widgets, parts, skeleton}` |
| Generate | `generator.service.generate` | `{page, report, layout, source, flags, unplaced, caveats}` |

<!--
Notes: The 0.5 KB figure is from the fixture example on the normalization slide (511 bytes for one KPI card). Every classifier backend returns the same {widgets, parts, skeleton} shape, so the generator does not change when the backend does.
-->

---

# Stage 1: Data ingestion — Figma plugin

- `figma-plugin/figma report generator/code.ts`: `extractNode(node, depth)` walks the selected frame, **`MAX_DEPTH = 50`**
- Per node: id, name, type, x/y/size, fills, strokes, characters, auto-layout, typography
- `ui.html` POSTs `{name, figma_node_id, file_name, page_name, extracted_at, raw_json}` straight to Supabase REST with the publishable key from `config.local.ts`

```ts
// code.ts
const MAX_DEPTH = 50;
function extractNode(node: SceneNode, depth = 0): any {
  if (depth > MAX_DEPTH) { /* stop recursing */ }
  ...
}
```

- Validation on this path: depth limit only (TODO: confirm other checks in `ui.html`)

<!--
Notes: The plugin saves directly to Supabase because the Figma sandbox has unreliable fetch but the UI iframe does not (README Step 1). The backend is not involved in this path, so nothing validates the row until normalize/classify run. The plugin and SUPABASE_TABLE must point to the same table; setup_supabase.sql creates designs_new with both raw_json and design_json columns.
-->

---

# Stage 1: Data ingestion — Figma link, paste, samples

- **Figma link:** `POST /figma/import` → `figma_rest/importer.py: import_from_url`
  - `url.py: parse_figma_url` → file key + node id; `client.py: fetch_node` (`FIGMA_TOKEN`)
  - `convert.py: to_plugin_json` rewrites the REST node into **exactly the plugin's JSON**
  - Same file + frame + identical JSON → `"status": "unchanged"` (no new row, no new Jev run)
  - File link without `?node-id=` → frames listed (`POST /figma/frames`); page link → 422
- **Paste JSON:** `POST /designs` (`{name, figma_node_id, design_json}`)
- **Samples:** `backend/fixtures/*.json`, `new_designs/*.json` (4 invented dashboards from `make_new_designs.py`)
- Errors: `FigmaError(message, status)` mapped to HTTP codes

<!--
Notes: main.py _with_design_json lets every later step read either raw_json (plugin/REST rows) or design_json (pasted rows). POST /designs writes design_json while the plugin and REST import write raw_json; setup_supabase.sql defines both columns (TODO: confirm the live table has both). The node-by-node comparison with plugin output is figma_rest/compare.py (python -m figma_rest compare).
-->

---

# Stage 2: Normalization — what it does

`backend/normalizer.py: normalize_figma_document(raw, max_depth)`

1. Resolve root (`document` wrapper or bare node) → `normalize_node`
2. `prune_internal_metadata` → assert no `_internal_*` key survived → `check_output_size`
3. **Bucket** numbers: `aspect_ratio`, `size_magnitude`, `font_tier`, `text_density`, `shape_density`, `roundedness`, `rect_arrangement`
4. Count shapes per type (line / rect / ellipse / large vs small vector)
5. `content_preview`: texts from the whole subtree (cap 14)
6. Leaf collapse, background-rectangle detection, repeated-row detection

| Constant | Value |
|---|---|
| `MAX_DEPTH_DEFAULT` (classifier path passes 8) | 4 |
| `ICON_SIZE_PX` | 48 |
| `is_candidate` | drops `size_magnitude == "small"` (≤ 64 px) and `TEXT` |
| `OUTPUT_SIZE_WARN_BYTES` | 32,768 |

<!--
Notes: Design policy in the module docstring: no raw canvas coordinates or pixel sizes reach the classifier. node_to_jev_state copies only _JEV_KEYS plus selected metrics, and adds candidate_children (digest of the first 6 candidate children) only when a node has at least 2 candidate children and at least 2 of them are medium/large/hero.
-->

---

# Normalization: before / after (real fixture)

`backend/fixtures/design_demo.json`, node `1:14` ("KPI 0"): **2,270 bytes → 511 bytes**

```json
// RAW (trimmed)
{"id":"1:14","name":"KPI 0","type":"FRAME",
 "absoluteBoundingBox":{"x":40,"y":184,"width":330,"height":120},
 "fills":[{"type":"SOLID","color":{"r":0.227,"g":0.165,"b":0.133}}],
 "cornerRadius":14, "children":[ /* 3 TEXT nodes */ ]}
```

```json
// SENT TO JEV (trimmed)
{"id":"1:14","figma_type":"FRAME","region":"top",
 "size_magnitude":"large","aspect_ratio":"wide",
 "has_visual_surface":true,"roundedness":"rounded",
 "content_preview":["Net sales","$128.4k","+6.2% vs last month"],
 "metrics":{"text_density":"low","shape_density":"none","font_tier":"heading"}}
```

- Layer name is withheld (`SEND_NAMES = False`)

<!--
Notes: Produced by running normalize_figma_document and node_to_jev_state on the fixture (a made-up cafe dashboard, not production data). Running the full demo tree through the normalizer printed the size warning (44,186 bytes > 32,768) from check_output_size.
-->

---

# Normalization: flat and malformed designs

- **Flat frames** (`regroup.py: prepare`): first multi-child node with ≥ 8 children and ≥ 30 % bare leaves → each large filled rectangle + siblings inside it become a synthetic FRAME `regroup:<rect id>`
- Gate values are **uncalibrated**: `GATE_MIN_CHILDREN = 8`, `GATE_MIN_LEAF_SHARE = 0.30`, `CARD_MIN_SIDE = 64`, `MEMBER_INSIDE = 0.80`
- Marker `flat-regroup-1` joins the cache key only when the step fires
- Hidden nodes ignored; content outside the page frame dropped (extractor / generator)
- No raw design or box → size-dependent rules switch off (`area_share` returns `None`)
- Oversized output: warning, never an exception

<!--
Notes: regroup.prepare is deterministic and idempotent and is called by both classify and generate so they see the same tree. Malformed-input coverage beyond these cases: TODO: confirm by reading test_normalizer.py and test_regroup.py.
-->

---

# Stage 3: Classification — routing

```mermaid
flowchart TD
  R["POST /designs/{id}/classify or /generate"] --> B{"_backend(name)"}
  B -->|jev| J[Jev finds components<br/>and labels them]
  B -->|jev_ml| JM[Jev finds components<br/>model labels them]
  B -->|ml| E[extractor finds components<br/>model labels them]
  B -->|labels| L[extractor + stored label CSV]
  B -->|auto| A{model file exists?}
  A -->|yes| JM
  A -->|no| J
```

- All backends return `{widgets, parts, skeleton}`
- Per request: `?classifier=`; default `CLASSIFIER_BACKEND=auto`
- No model for `jev_ml`/`ml` → **503**; model from another extractor version → **409**

<!--
Notes: main.py: CLASSIFIER_BACKENDS, _backend, _has_model, _ml_errors, _classify_cached. In jev_ml mode only Jev's part is cached; the model labels again on each call so a retrain needs no new Jev call.
-->

---

# ML model: what it is

- **Type:** two `RandomForestClassifier`s — `n_estimators=400`, `class_weight="balanced_subsample"`, `random_state=0` (`ml/train.py: new_forest`)
  - **label model:** `chart`, `kpi_card`, `other`, `table`
  - **structure model:** `layout_container`, `single_widget`, `widget_part`
- **Inputs:** **123 numeric features** per component (`ml/extractor.py`): geometry relative to the page, fills/strokes, text statistics, shape counts, bars, repeated rows, `name_*` layer-name hints
- **Outputs:** class + confidence + top probabilities; structure + confidence
- **Tracked model** `backend/component_clf.joblib`: version "1", `extractor_version` "6", 72 designs, 1,224 rows, trained 2026-10-11

<!--
Notes: The extractor picks candidates by rules (FRAME/GROUP/COMPONENT/INSTANCE/SECTION; long side > 64 px, short side ≥ 24; depth ≤ 6; ≤ 400 candidates; table/list rows collapsed into one component). Features must be computed on the FULL design because many are relative to page and parents. The code loads ml/models/component_clf.joblib (MODEL_PATH in ml/train.py) which is not in this checkout; the tracked file is backend/component_clf.joblib. TODO: confirm which file is deployed.
-->

---

# ML model: training, loading, serving

- **Data:** `ml/data/dataset.csv` (Jev labels, unchecked) → cleaned 4-class `ml/data/dataset_clean_v3.csv` (1,254 rows); built by `python -m ml.dataset extract | prefill | merge`
- **Train:** `python -m ml.train` — cross-validation with **GroupKFold by `design_id`**, then final fit; refuses mixed `extractor_version`
- **Load:** `ml/pipeline.py: get_model` caches by file mtime → a retrain is picked up without a restart
- **Serve:** `predict_rows`; `needs_review` when confidence < 0.7; `ExtractorMismatch` → HTTP 409
- **Improve:** `feedback/` review queue → human labels → gated retrain (old vs new on held-out designs)

```python
def new_forest():
    return RandomForestClassifier(n_estimators=400,
        class_weight="balanced_subsample", random_state=0, n_jobs=-1)
```

<!--
Notes: The cleaning script that made dataset_clean_v3.csv (relabel thin table rows to other, promote the table frame, collapse to 4 classes) is not in the repository: TODO: confirm and add it. Labels are Jev's cleaned guesses, not hand-measured truth (ml/data/truth/ holds empty templates per CHAT_SUMMARY.md). Reported cross-validation numbers in the docs were not re-run for this deck.
-->

---

# JEV in this project

- **In the code:** `MODEL = "jev-latest"`, called via `typesafe_sdk.TypeSafeClient.system_one(...)` with `JEV_API_KEY`; docs call it "the Jev model via TypeSafe AI"
- **Role:** the semantic classifier. For each candidate node it answers two questions:
  1. `component_type` → one of **22 labels** (`kpi_card`, `bar_chart`, `line_chart`, `table`, `header`, `sidebar_nav`, … `other`)
  2. `structure` → `single_widget` / `layout_container` / `widget_part`
- Also decides **which nodes become components** (top-down walk)
- **What the acronym JEV stands for: TODO: confirm** — not stated in the code or docs

```python
response = client.system_one(state=component, questions=questions, model=MODEL)
ans_type, ans_struct = response.choices["component_type"], response.choices["structure"]
```

<!--
Notes: classifier.py defines CRITERIA (label -> what / not_for text) and STRUCTURE_CRITERIA; they are sent as Choice(instructions, criteria). definitions_hash() hashes them, so editing a definition invalidates the cache. The ML taxonomy (ml/taxonomy.py) has 27 labels (adds chart, pie_chart, combo_chart, text_block, image).
-->

---

# JEV: how it works

- Input per node: `node_to_jev_state` (bucketed signals, **no name**)
- Output: label, confidence, probabilities, structure, structure confidence
- `needs_review = confidence < 0.7` (`CONFIDENCE_THRESHOLD`)
- Parallel: `ThreadPoolExecutor(MAX_WORKERS = 4)`; **one retry** per node, then an error result (`label: None`, flagged)

```python
def _worker(component):
    client = _get_client()
    for attempt in range(2):
        try:
            return classify_component(component, client)
        except Exception as e:
            if attempt == 1:
                return {"id": component.get("id"), "label": None,
                        "confidence": 0.0, "needs_review": True, "error": str(e)}
```

<!--
Notes: Each worker builds its own client from JEV_API_KEY (sets TYPESAFE_API_KEY). An error node is never counted as widget-like in the look-ahead (_is_error). Final needs_review for an emitted widget depends on the LABEL confidence only (structure confidence no longer matters once the node is decided).
-->

---

# JEV: top-down walk and guard rails

| Jev says | Walk does |
|---|---|
| `single_widget` | emit as widget, stop |
| `widget_part` | record as a part of its parent |
| `layout_container` | **look ahead** at children; split if ≥ `MIN_WIDGET_CHILDREN` (2) are widgets, else emit as one widget |

- `MAX_DESCENT = 6`; at the cap the node is emitted and flagged
- **Page chrome stays whole** (`header`, `sidebar_nav`, `filter_bar`, `search_bar`, `pagination` at confidence ≥ 0.5)
- **Page-sized nodes** (≥ 50 % of the page, ≥ 2 large children) are always looked into; a page-sized wrapper with one container child and fragment siblings is committed (newest rule)
- **Stacked strips** labelled `table` stay one table (`STACK_*`, uncalibrated)
- Cache key: design id + design hash + `CLASSIFIER_VERSION` ("4") + definitions hash

<!--
Notes: classifier.py constants SURFACE_GUARD, HINT_MIN, UNSURE_BELOW, ATOMIC_*, PAGE_SIZED_SHARE, LARGE_CHILD_SHARE, STACK_*. Comments cite specific designs (01, 02, 36, 43, Test 04) where Jev alone failed; CHAT_SUMMARY.md lists more failure patterns. The "wrapper" rule and CLASSIFIER_VERSION 4 are uncommitted working-tree changes in this checkout (git diff).
-->

---

# JEV + ML: how they work together

- **Jev decides WHICH nodes are components** (+ structure); **the model decides WHAT each is**
- `ml/pipeline.py: relabel_jev_result(raw, jev_result)` measures each Jev component with the extractor, predicts, keeps Jev's answer as `jev_label` / `jev_confidence`
- `merge_label(jev_label, model_label)` for the 4-class model:
  - model `chart` → Jev's chart type if it named one, else `chart`
  - model `other` → keep Jev's finer label (`header`, `sidebar_nav`, `filter_bar`…) unless Jev said `kpi_card` / `table` / chart
- **Fallback:** a component with nothing visible keeps Jev's label and is flagged
- A container whose widget children are all rejected collapses back into one widget
- Every widget records `label_source` = `ml` or `jev`

<!--
Notes: A trained 4-class model cannot reject Jev's finer labels such as ranked_list; CHAT_SUMMARY.md records that as a remaining source of errors (a table split into ranked_list rows). Without a model, "auto" uses Jev labels unchanged. There is no confidence-weighted blending: the model's label wins unless merge_label keeps Jev's finer one.
-->

---

# Orchestrator: control flow

```mermaid
sequenceDiagram
  participant UI as React / client
  participant API as main.py
  participant Cache as classify_cache
  participant Jev as Jev (TypeSafe AI)
  participant ML as ml/pipeline
  participant Gen as generator/service
  UI->>API: POST /designs/{id}/generate
  API->>API: validate_target, _fetch_design_row (Supabase)
  API->>Cache: load(id, hash, version, defs)
  alt cache miss
    API->>Jev: classify_design (parallel, 2 tries per node)
  end
  opt trained model present
    API->>ML: relabel_jev_result
  end
  API->>Gen: generate(raw, result)
  Gen-->>API: page, report, layout, flags
  API->>API: run_summary.store
  API-->>UI: JSON + classifier status
```

<!--
Notes: There is no orchestrator class: the orchestration is main.py (_generate_one -> _generate_one_run -> _classify_cached -> generate_page). For many designs the frontend loops (hooks/useBulk.ts) and POST /package/zip builds one zip with summary.json. Entry point: uvicorn main:app (Dockerfile CMD).
-->

---

# Orchestrator: errors, retries, logging

| Concern | Behaviour |
|---|---|
| No components | HTTP **422**, not cached |
| 0 widgets generated | HTTP **422**, not cached |
| Bad target path / slide id | HTTP 422 (`validate_target`) |
| No model / wrong extractor version | **503** / **409** (`_ml_errors`) |
| Missing `JEV_API_KEY` | HTTP 500 (`_classify_raw`) |
| Jev call fails | 1 retry per node, then flagged error result |
| Any other exception | HTTP 500 with message |
| Run history | `run_summary.store` after every generate → `.cache/runs/<id>.json` |

- **Logging:** no use of Python `logging` in the project code → **TODO: confirm / add**
- **Retries:** only inside the Jev worker; none for Supabase or Figma REST
- Health: `GET /health?deep=true`

<!--
Notes: Results are cached only if the classification is non-empty and the page has widgets (_remember is called after both checks in _generate_one_run). run_summary stores counts and tile rectangles only, no design content, so the design list can show state. HTTP-level request logging comes only from uvicorn.
-->

---

# Generator: from classification to tiles

`generator/service.py: generate` → `generator/build_page.py: build_page_traced`

1. Components from the result; **chrome** (`sidebar_nav`, `filter_bar`, `search_bar`, `pagination`) dropped unless `include_chrome`
2. Label → widget family (`generator/mapping.py`)
3. Absorb nested components; attach loose text/parts by containment
4. **Grid** (`grid.py`): whitespace XY-cut → 12 cols/rows by pixel size, largest-remainder rounding; flow order
5. Widgets (`widgets.py`), chart values (`chart_values.py`), chart geometry (`chart_geometry.py`), backgrounds (`background.py`)
6. Title, **validation** (`validate_page.py`), report

```python
"kpi_card":   ("annotation", "column2d"),   "bar_chart":  ("bar", "bar2d"),
"line_chart": ("line", "line"),             "donut_chart":("donut", "doughnut2d"),
"table":      ("table", "table"),           "other":      ("image", "image"),
```

<!--
Notes: A chart label with confidence < 0.5 (WEAK_LABEL_CONFIDENCE) does not build a chart unless the shapes show bars or a wide vector; it becomes a text panel with an info flag. Chart values are read only from the design (value_sources: text, axis_ticks, relative, placeholder, none).
-->

---

# Final `page.json` — schema

| Field | Type | Meaning |
|---|---|---|
| `contentId`, `slideId` | string (5 chars) | `G` + last 4 of design id, or `?slide_id=` |
| `pageId` | uuid | per page |
| `title`, `description` | string | top loose text, design name, or `?title=` |
| `widgets[]` | object | `widgetId`, `type`, `chart{}`, `annotations{groups[]}` **or** `table{title,columns,rows}`, `dataRequest{moduleCode:"CMP", type:"static", staticData[{id,label,data[{label,value}]}]}` |
| `tiles[]` | object | `tileId`, `cols`, `rows`, `widgetIds[]` — **no x/y**, flow order on the grid |
| `footnotes[]`, `widgetGroups[]` | array | e.g. `shared-chart-limits` for ≥ 2 `msBar2d` |
| `backgroundPaths[]` | object | `type` (`rectangle`, `rectangle-leaf`), `color`, `borderColor`, `borderRadius`, `colOffset`, `colSpan`, `rowOffset`, `rowSpan` |

- Widget `type` values produced: `column2d`, `bar2d`, `msBar2d`, `line`, `doughnut2d`, `table`, `image`
- Checked by `generator/validate_page.py` (uuid v4 ids, positive int `cols/rows`, fits 12 × 12)

<!--
Notes: Field list read from a real run of generator.service.generate on backend/fixtures/design_demo.json. The format rules come from the company guide (handoff/docs/TARGET_FORMAT.md, not in the repo: TODO: confirm). The guide's comment widget exists but is not generated; text panels are annotation-only column2d.
-->

---

# Final `page.json` — sample (trimmed, real output)

From `backend/fixtures/design_demo.json` + `design_demo_classify.json` (invented café dashboard):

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
      {"type": "text", "text": "Sample Roastery", "x": "$chartLeftMargin+40",
       "fontSize": "20", "font": "Lora", "color": "#3A2A22"}]}]},
    "dataRequest": {"moduleCode": "CMP", "type": "static",
      "staticData": [{"label": "gdemo-widget-1-collection-1",
                      "data": [{"label": "header", "value": 1}]}]}
  }],
  "backgroundPaths": [{"type": "rectangle", "color": "#FFFFFF",
                       "colOffset": 0, "colSpan": 12, "rowOffset": 0, "rowSpan": 1}]
}
```

<!--
Notes: Full output has 9 widgets, 9 tiles and 10 backgroundPaths; ids shortened. The classification fixture may be hand-written rather than real Jev output (TODO: confirm; see backend/make_demo_design.py). In this fixture the line chart has placeholder values (value_sources: "placeholder") and the table template is listed under unverified_templates.
-->

---

# How `page.json` and the report are consumed

**`POST /designs/{id}/generate` returns** `{page, report, layout, source, flags, unplaced, caveats, classifier, target_path?}`

- `report`: `validation_errors`, `needs_review` + reasons, `unverified_templates`, `low_contrast_text`, `parts_not_placed`, `value_sources`, `regroup`
- `flags`: **attention** vs **info** (`generator/service.py: reason_kind`)

| Consumer | How |
|---|---|
| Vista static API folder | `?subject_area=&topic=&slide_name=` → `src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json`; zip adds `summary.json` (`generator/package.py`) |
| React app `/app` | `GeneratedPanel.tsx` draws `layout[]` on 12 × 12; `ReviewReport`; copy / download `page.json` |
| Hover popover | `GET /designs/{id}/components/{node_id}?ai=true` (facts + Groq/Claude explanation) |
| Legacy dashboard | `backend/static/dashboard.html` at `/legacy` |

- **`dashboard.page.json`: TODO: confirm** — no such file exists in the repo; the Vista runtime that reads the `…/dashboard/…/page.json` path is outside it

<!--
Notes: The React app never computes tile placement; every tile sits where layout[] says. How the Vista runtime renders page.json is not verifiable from this repository.
-->

---

# Benchmarks — setup and comparison

*Numbers are for the team to fill in; none are claimed here.*

| Evaluation setup | Value |
|---|---|
| Dataset, number of designs / components | TBD |
| Reference ("truth") source | TBD (`ml/data/truth/*.json`: TODO: confirm) |
| Hardware / network | TBD |
| Jev version, `CLASSIFIER_VERSION`, `CLASSIFIER_BACKEND`, `EXTRACTOR_VERSION` | TBD |

| Approach | Accuracy | P / R / F1 | Latency / design | Cost / run | Manual effort |
|---|---|---|---|---|---|
| **Ours: Jev components + ML labels** (`jev_ml`) | TBD | TBD | TBD | TBD | TBD |
| Ours: Jev only (`jev`) | TBD | TBD | TBD | TBD | TBD |
| Ours: extractor + ML (`ml`) | TBD | TBD | TBD | TBD | TBD |
| Rules on names / sizes only | TBD | TBD | TBD | TBD | TBD |
| One general LLM on the whole page | TBD | TBD | TBD | TBD | TBD |
| Manual rebuild | TBD | n/a | TBD | TBD | TBD |

<!--
Notes: Baselines are suggestions from what the project does. The rule-only and single-LLM rows have no implementation in the repo (TODO: confirm whether to build them). Use the same designs and truth for every row and report per class (kpi_card, chart, table). Earlier measurements exist in README.md and CHAT_SUMMARY.md but measure agreement with cleaned Jev labels, not truth, and were not re-run, so none are reproduced here.
-->

---

# Benchmarks — how to measure with existing code

| Metric | Script / function |
|---|---|
| Label accuracy, macro-F1 on unseen designs | `python -m ml.train` (GroupKFold); `python -m ml.walk evaluate` (holds out a kit or design) |
| Component recall (found / split / merged / missed) | `python -m ml.recall_check RAW_DIR` + truth files |
| Extractor noise | `python -m ml.lint_extract RAW_DIR` |
| Generator regression | `python -m generator.compare` (baseline in `.cache/baseline.json`) |
| Batch over saved designs | `python -m generator.run_samples` |
| Format validity | `generator/validate_page.py`; `python -m generator.sample_check` |
| Retrain gate (old vs new on held-out) | `feedback/trainer.py: retrain` → `retrain_log.jsonl` |
| Latency / design | `run_summary` stores duration per run (`.cache/runs/<id>.json`) |
| Cost / run | Jev calls ≈ one per node per fresh classify; **no counter exists** (TODO) |
| Manual effort | `flags.counts`, `needs_review` in the report |

<!--
Notes: ml/data/truth/ holds 19 truth files that CHAT_SUMMARY.md says were still empty templates, so recall_check needs real hand-measured boxes first (TODO: confirm current state). To count Jev calls add a counter in classifier._worker.
-->

---

# Future steps

**Quality**
- Hand-measured truth set; track label *and* component recall
- Calibrate `STACK_*`, regroup gate, weak-label 0.5 on more designs
- Move component finding from Jev to the extractor once recall allows (`ml` backend)

**Robustness**
- Add logging/metrics (none today); retries for Supabase and Figma REST
- Pin dependencies and `typesafe-sdk`; commit the dataset-cleaning script
- Move `.cache/` and `ml/models/` off local disk for multi-server use

**Product**
- Render in a real Vista runtime to verify `table` / `image` templates
- Authentication and tighter Supabase policies before real data

<!--
Notes: Each item comes from a gap seen in the code or ARCHITECTURE.md §9 (gaps found while reading the code).
-->

---

# Roadmap

| Phase | Focus | Exit check |
|---|---|---|
| 1 | Measure: truth set, fill the TBD tables | baseline recorded |
| 2 | Harden: logging, retries, pins, security | runs unattended |
| 3 | Learn: reviewed labels → gated retrain, fewer Jev calls | same quality, fewer calls |
| 4 | Verify: render in Vista | pages open without manual fixes |

<!--
Notes: The roadmap is a suggestion derived from the gaps on the previous slide, not a plan that exists in the repository. Timeline and owners: TODO: confirm.
-->
