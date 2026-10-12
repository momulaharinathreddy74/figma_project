# figma2code: Architecture

Current state of the repository on 2026-10-12 (backend `CLASSIFIER_VERSION` 3, extractor v6, model v1). Facts here were
read from the code and checked against the running app; where something is inferred it says so.
For setup and day-to-day commands see `README.md`; this file is the map.

---

## 1. What the system does

It turns a Figma dashboard design (KPI cards, charts, tables) into a **Vista `page.json`**: a 12 x 12 grid of tiles
holding chart, table and text widgets, plus a review report saying what a person should check.

```
Figma frame  ->  Supabase (designs)  ->  backend pipeline  ->  page.json + review report  ->  front end / zip
```

Three outside services are involved: **Figma** (the design, through a plugin or the REST API), **Supabase** (stores the
designs) and **TypeSafe AI "Jev"** (an LLM classifier that says which parts of a design are KPI cards, charts, tables).
A random-forest model trained in this repo is meant to take over Jev's labelling.

---

## 2. System diagram

```
  FIGMA                                                          TYPESAFE AI (Jev)
  +--------------------------------+                             +-------------------+
  | Plugin  (figma-plugin/)        |                             | jev-latest        |
  |   code.ts extracts the frame   |                             | 2 questions/node  |
  | REST API (api.figma.com)       |                             +---------^---------+
  +---------+----------------+-----+                                       |  typesafe-sdk
            |                |  X-Figma-Token (FIGMA_TOKEN)                |
            | direct insert  |                                             |
            | (publishable   |                                             |
            |  key, REST)    |                                             |
            v                v                                             |
  +------------------+   +------------------------------------------------------------------+
  | SUPABASE         |<--|  FASTAPI BACKEND  backend/main.py   (uvicorn, port 8000)         |
  | table: designs   |-->|                                                                  |
  | id, name,        |   |  figma_rest/   link -> plugin-shaped JSON  (/figma/*)            |
  | figma_node_id,   |   |  regroup.py    flat frames -> cards                              |
  | file_name,       |   |  normalizer.py raw tree -> lean tree for the classifier          |
  | page_name,       |   |  classifier.py Jev top-down split  <---- classify_cache (disk)   |
  | raw_json,        |   |  ml/           relabel with the trained model                    |
  | extracted_at,    |   |  generator/    grid + widgets + validation -> page.json          |
  | created_at       |   |  generator/package.py   paths + zip (/package/*)                 |
  +------------------+   +----------+---------------------------+---------------------------+
                                    |                           |
                       /app  (built React front end)       /  (older dashboard)   /docs
                                    |
                                    v
                         BROWSER:  frontend/  (React + TypeScript + Vite)
```

One process serves everything: the API, the built front end at `/app`, the older dashboard at `/` and Swagger at `/docs`.

---

## 3. Components

### 3.1 Getting a design in

| Path | How it works |
|---|---|
| **Figma plugin** `figma-plugin/figma report generator/` | `code.ts` (Figma sandbox) walks the selected frame (`extractNode`, depth up to 50). `ui.html` then POSTs the result **straight to Supabase's REST endpoint** (`/rest/v1/designs`) with the publishable key from `config.local.ts`. The backend is not involved. |
| **Figma link** `backend/figma_rest/` | `client.py` calls the Figma REST API with `FIGMA_TOKEN` (`/v1/files/:key/nodes`, `/v1/files/:key?depth=2`; 403, 404, 429 and 502 are mapped to clear errors). `convert.py` turns a REST node into the **same JSON the plugin saves**. `importer.py` builds the row. `compare.py` / `cli.py` diff REST output against plugin output. Exposed as `/figma/status`, `/figma/frames`, `/figma/import`. Importing the same frame with identical JSON again adds no row (`status: "unchanged"`). |
| **Paste JSON** `POST /designs` | Saves a pasted export. See gap 1 in section 9. |

Both routes write the same columns, so everything after this point does not care which one was used.

### 3.2 Storage

**Supabase table `designs`** (columns read from the live API): `id` (uuid string), `name`, `figma_node_id`, `file_name`,
`page_name`, `raw_json` (the Figma node tree), `extracted_at`, `created_at`. Only the backend and the plugin talk to
Supabase; the front end never does. Older rows may keep the tree in `design_json`; `_with_design_json()` accepts either.

**On disk, local to the machine running the backend:**

| Location | Holds | In git? |
|---|---|---|
| `backend/.cache/classify/{design_id}.json` | Jev's split of a design (the classifier cache) | no |
| `backend/ml/data/candidates, jev, labels, truth` | extractor rows, Jev results, labels, ground truth | yes |
| `backend/ml/data/dataset.csv`, `dataset_clean_v3.csv` | labelled training data | yes |
| `backend/ml/models/component_clf.joblib` | the trained model (15 MB) | **no** |
| `backend/ml/data/overlays/` | pictures for labelling | no |
| browser `localStorage` | shared subject area and topic, page size | n/a |

### 3.3 The backend pipeline (what `POST /designs/{id}/generate` runs)

```
 Supabase row
   -> raw_json
   -> regroup.prepare           flat frame? wrap each big filled rectangle and what lies inside it into a card
   -> normalizer                numbers bucketed, texts bubbled up, depth capped; no pixel coordinates
   -> classifier (Jev)          what is each node: label + structure; split down to components     [cached]
   -> ml.relabel_jev_result     the trained model re-labels Jev's components                       [when a model exists]
   -> generator.service         grid, widgets, backgrounds, checks
   -> {page, report, layout, source, flags, unplaced, classifier}
```

**regroup.py**: only fires on "flat" exports; a well-grouped design passes through unchanged.

**normalizer.py**: raw Figma tree to a lean tree for Jev. Layer names are never sent (`SEND_NAMES = False`).

**classifier.py (Jev)**: for each node Jev answers two questions, `component_type` (22 labels) and `structure`
(`single_widget` / `layout_container` / `widget_part`). The traversal then decides, top-down:

- a container is only opened if at least 2 of its children look like widgets (look-ahead);
- a node with its own card surface and fewer than 2 surface-owning children is one card (surface guard);
- page chrome (`header`, `sidebar_nav`, `filter_bar`, `search_bar`, `pagination`, confidence 0.5 or more) is one component;
- a node covering at least half the page and holding 2 or more large frames is a content area and is always looked into (page-sized rule);
- **a container Jev calls `table` (0.5 or more) whose 3 or more children are stacked, touching and edge-aligned stays one table** (stacked-table rule; thresholds uncalibrated; not applied to a page-sized node).

Settings: model `jev-latest`, 4 parallel workers, depth cap 6, review threshold 0.7. A fresh classification of
Test 04 took 22 Jev calls and about 5 seconds.

**classify_cache.py**: the cache key is design id + hash of the design JSON (+ a regroup marker) + `CLASSIFIER_VERSION`.
A change to the traversal rules does **not** invalidate old entries unless the version is bumped, so a design keeps its
stored split until it is re-classified (`?reclassify=true`).

**ml/**: a rule-based extractor (`extractor.py`, 123 numeric features per component, version 6) and two random forests
(`train.py`: one for the label, one for the structure). The shipped model is a 4-class one (`kpi_card`, `chart`, `table`,
`other`) trained on 1,224 rows from 72 designs. `pipeline.relabel_jev_result` keeps Jev's choice of components and
Jev's finer labels (header, chart type...) wherever the model has nothing to say against them (`merge_label`).

**Classifier backends** (`CLASSIFIER_BACKEND` env var, or `?classifier=` per request):

| Backend | Components from | Labels from |
|---|---|---|
| `auto` (default) | Jev | the model if `component_clf.joblib` exists, else Jev |
| `jev` | Jev | Jev |
| `jev_ml` | Jev | the model |
| `ml` | rule-based extractor | the model (no Jev call) |
| `labels` | rule-based extractor | stored `ml/data/labels/<id>.csv` |

**generator/**: label to Vista widget family (`mapping.py`), then `build_page.py` does the work:

1. components get pixel boxes from the raw tree (`grid.components_from_result`);
2. page chrome is left out unless `include_chrome=true`; nested components are absorbed into their parent;
3. `grid.build_tiles` cuts the page into bands and columns (XY-cut) and apportions the **12 x 12** grid; tiles are listed in flow order, so the format has no x/y;
4. `widgets.py` builds each widget from the raw subtree: `column2d`, `bar2d` + `msBar2d`, `line`, `doughnut2d`, `table`, `comment`, `image` (`chart_values.py` and `chart_geometry.py` read real values or bar/line geometry);
5. `background.py` draws card surfaces and checks text contrast;
6. `validate_page.py` checks the Vista rules (5-character `contentId`/`slideId`, uuid ids, tiles fit the grid).

`service.py` then reshapes the result for a UI: `layout[]` (one entry per tile with its cell position, so a front end never
places tiles itself), `source` (the classified boxes and the frame size), `flags` (`attention` / `info` / counts) and
`unplaced` parts.

**generator/package.py**: slide ids, target folders (`src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json`),
duplicate detection and the zip with `summary.json`.

### 3.4 Front ends

| | Where | Notes |
|---|---|---|
| **One front end** | `frontend/`, built to `frontend/dist` and served by FastAPI | React 19, TypeScript 5.9, Vite 8, Vitest, `react-router`. The landing site (Story, Technicality, Limits, About) is at `/`, `/technicality`, `/limits`, `/about` (`src/landing/`, Tailwind 4, shadcn `cn()`/`components.json`, copy and data in `src/landing/content.ts`); the Vista UI (hand-written CSS, state-based screens, no state library) is at `/app/*`. Each side is its own lazily loaded chunk with its own CSS, and the links between them are plain `<a href>` page loads, so Tailwind's preflight never reaches the Vista UI. |
| **Older dashboard** | `backend/static/dashboard.html`, served at `/legacy` | One vanilla-JS page (987 lines) calling the same endpoints (at their bare paths). |
| **Story site** | merged into `frontend/src/landing/` | The separate Lovable project (TanStack Start, Nitro) was removed; its pages are plain React components now. It makes no API calls yet. |

---

## 4. Request flows

**Ingest.** Plugin: Figma frame, `code.ts`, `ui.html`, Supabase insert. Link: browser, `POST /figma/frames` (pick a frame),
`POST /figma/import`, Figma REST API, `convert.py`, Supabase insert (or "unchanged").

**Generate one design.** Browser, `POST /designs/{id}/generate?...`; backend reads the row, reads the cache (hit: no
Jev call), otherwise normalizes and calls Jev, stores the split, relabels with the model, generates; the browser
receives `{page, report, layout, source, flags, unplaced, classifier}`. `classifier` says where the answer came from
(`cached + ml`, `fresh + ml`, `fresh (cache outdated) + ml`, `ml`, `labels`).

**Several designs.** `POST /package/plan` (where each would go; no database, no classifier), then `POST /package/zip`
(generates each from its cached split and returns `vista-pages.zip`).

**Training loop (offline, from `backend/`).** `python -m ml.dataset extract` (candidates), label them against the screenshot,
`python -m ml.dataset merge` (dataset.csv), `python -m ml.train` (cross-validated by design, then a final fit). The
extractor version stamped on rows and model must match, or prediction refuses (HTTP 409).

---

## 5. API contract

Base URL `http://127.0.0.1:8000`. Errors are `{"detail": "text"}` (or a list for body validation). Design ids are strings.

| Method and path | Purpose | Used by the React app |
|---|---|---|
| `GET /health` · `GET /health?deep=true` | alive · `{status, supabase, jev_key, classifier_version, classifier_backend, ml_model}` | yes (status dot, Status tab) |
| `GET /designs?limit=&offset=` | metadata only, newest first, `limit` up to 500: `{data, total}` | yes (asks for 500) |
| `GET /designs/{id}` | the full row including `raw_json` (can be large) | yes (JSON drawer, workspace) |
| `POST /designs` | save a pasted design `{name, figma_node_id, design_json}` | yes (Add design, Paste JSON) |
| `GET /figma/status` | `{token_set}` | yes |
| `POST /figma/frames` | `{url}`: the frames of the linked file | yes |
| `POST /figma/import` | `{url, node_id?, name?}`: import and save; `created` or `unchanged` | yes |
| `POST /designs/{id}/normalize` | the normalized tree | yes |
| `POST /designs/{id}/classify?reclassify=&classifier=` | components, parts, skeleton | yes (no `classifier=`) |
| `POST /designs/{id}/generate?reclassify=&include_chrome=&classifier=&slide_id=&title=&subject_area=&topic=&slide_name=` | the page and the review data | yes |
| `POST /package/plan` | targets for a batch | yes |
| `POST /package/zip` | the zip | yes |
| `POST /extract` · `POST /designs/{id}/extract` | rule-based extractor output | no |
| `GET /` · `GET /app/*` | the single-page app (landing · Vista UI): any path that is not an API route or a file in `dist/` answers `index.html` | n/a |
| `GET /legacy` · `GET /api/docs` | older dashboard · Swagger | n/a |

Every route is served under **`/api`** (`/api/designs`, `/api/health`, `/api/figma/import` ...), which is the only prefix the front end calls; an unknown `/api/...` path is a 404, never `index.html`. The bare paths (`/designs`) still answer too, for the older dashboard and the tests. `python backend/export_openapi.py` + `npm run gen:api` (in `frontend/`) regenerate `src/api/schema.d.ts` from FastAPI's OpenAPI schema.

The endpoints return plain dictionaries, with no declared response models, so `/docs` shows no response shapes. The real
contract is `frontend/src/types.ts` (for example `GenerateResponse`, `LayoutEntry`, `Flags`).

**The `page.json` it produces:** `{contentId, slideId, pageId, title, description, widgets[], tiles[], footnotes[],
widgetGroups[], backgroundPaths[]}`. A tile is `{tileId, cols, rows, widgetIds[], isHorizontalStack?}`; a widget has a
`widgetId` (uuid), a `type` and its template body.

---

## 6. React front end

```
frontend/src/
  main.tsx                 mounts <App/>
  App.tsx                  all state; the screen is a variable (no router): designs | workspace | add | score | status
  api.ts                   the only place that calls fetch: call<T>(), ApiError, FastAPI "detail" parsing, timeouts
  types.ts                 shapes of the backend responses
  designs.ts               turns a numeric or uuid id into a string as a response comes in
  ops.ts                   Normalize / Classify / Generate with the wording each screen shows
  components/
    DesignsScreen, BulkBar, PackageDetails      list, search, pagination, bulk run, zip, slide id and path
    Workspace, SourcePanel, GeneratedPanel,
    ReviewReport, JsonDrawer                    one design: source boxes beside the 12 x 12 result, flags, raw JSON
    AddDesignScreen (+ figma/FigmaLinkForm)     paste JSON, or import from a Figma link
    ScoreScreen, StatusScreen                   generate every design and tabulate; health
  hooks/                   useConn, useBulk, usePlan, useScore, useAddDesign (+ figma/useFigmaImport)
  *.ts                     pure logic with unit tests: selection, package, review, format, addDesign, figma/figmaUrl
```

- All calls use **relative URLs under `/api`** (`fetch("/api/designs/...")`), so the app must be served from the same origin as the API, or sit behind a proxy.
- **Served by the backend (production-like):** `npm run build` writes `frontend/dist`; uvicorn serves `dist/assets` at `/assets` and answers every other non-API path with `index.html` (looked for when the backend starts).
- **Dev server:** `npm run dev` serves `http://localhost:5173/` (landing) and `/app` (Vista) and proxies `/api` to `127.0.0.1:8001` (`vite.config.ts`; `BACKEND_URL` changes it).
- Tile placement is never computed in the browser; every tile sits where `layout[]` says.
- 64 unit tests (Vitest) cover the pure logic only; there are no component or browser tests.

---

## 7. Configuration

`.env` in the repository root (values are never printed or committed; `.env` is git-ignored):

| Variable | Used for |
|---|---|
| `SUPABASE_URL`, `SUPABASE_KEY` | database access (the key in use is a publishable key) |
| `JEV_API_KEY` | Jev; not needed while a design's split is cached |
| `FIGMA_TOKEN` (or `FIGMA_ACCESS_TOKEN`) | Figma link import only |
| `CLASSIFIER_BACKEND` | optional; default `auto` |

Run (from the repository root):

```bash
cd backend && python -m uvicorn main:app --reload --port 8001   # API under /api, landing at /, Vista at /app, docs at /api/docs
cd frontend && npm run build                           # then restart uvicorn if it started before the first build
cd frontend && npm run dev                             # optional: dev server on :5173 (landing) and :5173/app
cd backend && python -m pytest                          # 515 passed, 3 skipped
cd frontend && npm test                                # 118 passed
cd frontend && npm run gen:api                        # regenerate src/api/schema.d.ts from the backend's OpenAPI schema
docker build -t vista-poc . && docker run --rm -p 8000:8000 --env-file backend/.env vista-poc   # one image: Node builds dist, Python serves it
```

---

## 8. Connecting a front end: checklist

The bundled React app needs nothing more to run next to the backend. For any front end that is **not** served by this
backend, or before putting this on a shared server:

1. **Origin.** Either serve it from the backend (`/app`), or put both behind one proxy, or add CORS to `main.py` (there is none).
2. **API base URL.** The React app has none (relative paths); a separate deployment needs one setting in `api.ts`.
3. **Authentication.** None exists. Anyone who can reach the API can start Jev runs (cost) and Figma imports.
4. **Ids.** Strings (uuid). Send them back as strings.
5. **Size and time.** `GET /designs/{id}` returns the whole tree; a fresh `generate` calls Jev (seconds to a minute); the list is metadata only.
6. **Contract.** Treat `types.ts` as the source of truth; `/docs` has no response shapes.

---

## 9. Gaps found while reading the code

Ordered by how much they matter for connecting a front end.

1. **`POST /designs` writes a column that does not exist.** It inserts `design_json`; the real table has `raw_json` (plus `file_name`, `page_name`, `extracted_at`) and no `design_json`, so saving a pasted JSON from the React app's *Paste JSON* tab would be rejected by Supabase. Plugin and link import are unaffected. The fix is small: write `raw_json`.
2. ~~The Vite dev proxy forwards only some paths~~ Fixed: the proxy forwards everything under `/api`, including `/api/figma/*`.
3. **No CORS and no authentication** (see section 8).
4. **`backend/requirements.txt` omits `typesafe-sdk`** (the Jev client; version 0.7.2 is installed in the venv), so `pip install -r requirements.txt` on a clean machine gives an import error in `classifier.py`. The README's install line also omits the ML packages (numpy, scikit-learn, pandas, Pillow, joblib).
5. **The README's Supabase SQL describes a different table** (`design_json` only, no plugin columns).
6. **Local-only state.** The classifier cache and the trained model are not in git, so a fresh clone or a second server starts with no cache and, under `auto`, quietly falls back to Jev for labels.
7. **Row-level security is open for the POC** (anon insert and select), the plugin ships the publishable key in `config.local.ts`, and that file is tracked in git. Fine for a proof of concept; tighten before real data.
8. **Stored classifications predate the stacked-table rule.** Designs keep their old split until re-classified; at least 17 designs in the replay would change. Re-classifying is a Jev cost, or a small no-credit step could re-apply the rules to stored answers (not built).

---

## 10. Where to read more

- `README.md`: endpoints, setup, the generator, the ML section, tests, design decisions.
- `PROJECT_OVERVIEW.md`: the ML work and its change log (written 2026-10-07; this file is newer for the REST import and the front end).
- `backend/figma_rest/README.md`: the link import and how it was checked against the plugin output.
- `CHAT_SUMMARY.md`: the history of the decisions, phase by phase.
