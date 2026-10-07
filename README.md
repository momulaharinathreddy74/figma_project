# Figma Report Generator

A full-stack pipeline that extracts Figma design data, classifies dashboard components, and generates a Vista `page.json` (a 12 × 12 grid of tiles holding chart/text widgets) — all without requiring Figma's REST API or a paid integration.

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
     ├── classifier.py    → Jev classification (TypeSafe AI): top-down split into labelled components
     └── generator/       → components + raw Figma tree → validated Vista page.json + review report
```

---

## Repository Structure

```
figma2code/
├── backend/
│   ├── main.py               FastAPI app — all HTTP endpoints
│   ├── normalizer.py         Raw Figma JSON → normalized node tree
│   ├── regroup.py            Flat-frame regroup (runs before the classifier and the generator)
│   ├── classifier.py         Jev API integration → component classification
│   ├── generator/            Components → Vista page.json (see "Step 4")
│   │   ├── build_page.py       orchestrates the generator, produces page + report
│   │   ├── grid.py             pixel boxes → 12×12 tiles
│   │   ├── widgets.py          widget templates (text panels, charts, tables, bar pairs)
│   │   ├── chart_geometry.py   bars vs line check against the classifier label
│   │   ├── background.py       card/chip surfaces and text-contrast check
│   │   ├── mapping.py          classifier label → widget family
│   │   ├── validate_page.py    Vista guide rules + flow-order tile placement
│   │   ├── service.py          page + layout + source boxes for the API/UI
│   │   ├── package.py          page.json at the Vista path; target defaults, duplicate check and zip for several designs
│   │   └── run_samples.py      batch run over saved designs (offline report)
│   ├── fixtures/             small synthetic designs used by the tests
│   ├── test_*.py             pytest suites (normalizer, classifier, generator, API)
│   ├── static/
│   │   └── dashboard.html    Backend Manager UI (served at GET /)
│   └── .env                  SUPABASE_URL, SUPABASE_KEY, JEV_API_KEY (git-ignored)
│
├── frontend/                 New front end (React + TypeScript + Vite), served at /app once built (see "4. Front end")
│   ├── src/                  App, components, API calls, review-report grouping
│   └── dist/                 Build output (git-ignored); node_modules/ is git-ignored too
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
| Backend | Python 3.11 · FastAPI · Uvicorn |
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

Supports 18 labels: `kpi_card`, `kpi_strip`, `line_chart`, `bar_chart`, `table`, `ranked_list`, `sidebar_nav`, `donut_chart`, `header`, `progress_widget`, `activity_feed`, `task_list`, `calendar`, `map`, `profile_card`, `quick_actions`, `promo_card`, `other` (plus a second question per node: single widget, layout container or widget part).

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

### Step 4 — Generate (`backend/generator/`)

Turns the classified components and the raw Figma tree into a Vista `page.json`:

1. **Components.** Components labelled `sidebar_nav` are left out unless `include_chrome` is set (top bars and headers stay). Parts that sit inside the page frame but outside the grid (a header strip, say) and carry text or a fill become components; components mostly inside another are absorbed into it (their text is kept); text-only panels with no text are dropped. Loose text and parts are attached by containment first (the component whose box contains them, the largest overlap if several), then to a sibling component under the parent the classifier recorded, and only then to the nearest component; ties are broken by overlap, then the smaller component, then the id, never by tree order. Text nodes the classifier never labels (loose under the frame, or inside a committed container) are read the same way, except that a text lying on a loose filled shape that no tile draws (a header bar, search box, button or badge that holds no component) stays with that shape and is listed as unplaced instead of landing in an unrelated tile, and the largest loose text of at least 16 px that starts in the top quarter of the frame and lies outside every component becomes the page title (a number or a symbol never does).
2. **Grid.** The page is cut along whitespace gaps (bands first, then columns). Each region's 12 columns/rows are split by pixel size with largest-remainder rounding; near-equal siblings get equal widths. Boxes are clipped to the frame and the bounds are the union of what is tiled. Tiles are emitted in flow order (Vista tiles have no x/y).
3. **Widgets.** One template per label family: text panels (`column2d` with annotations), `line` / `column2d` / `bar2d` charts, `doughnut2d`, tables, label + bar pairs (`bar2d` 30 % + `msBar2d` 70 %) and image placeholders. A chart template consumes only what it can chart (axis labels, numbers lining up as the tick column, legend entries, donut segments, bar value labels, the title and subtitle); every other text line in the component (a headline value, a trend line, a button, legend text, a stray number) is kept as an annotation text item, left-anchored, in reading order, so a chart tile never drops text silently. A component labelled as a chart where not one line is consumed is not a chart and becomes a text panel. Text, fonts and colours come from the raw tree; chart colours (`paletteColors`) come from the chart's own shapes when they give a clear solid colour (the most common bar fill, the line's stroke, the area's fill, the legend markers or arc fills for donuts), ignoring white, near-white and card/plot backgrounds. Chart values are read where the design contains them: label-and-bar rows use their displayed numbers (`text`); bar charts map bar sizes through a straight line fitted to the axis tick labels (`axis_ticks`), or relative to the tallest bar (`relative`, max = 100) when there are fewer than two usable ticks; donuts read `Name: 45.0%`, `Name (141)` / `Name (45%)` text or name/number pairs when at least two segments sum to about 100, or are plain counts (`text`); line and area charts only have bounding boxes, so they get deterministic placeholder values (`placeholder`); anything else stays `0` (`none`). The source of each chart widget's values is recorded in the report (`value_sources`), shown in the tile details, and counted by `generator.compare`. Axis labels and legends only fill the chart's categories; a legend needs two or more distinct solid markers in a row or column. A chart or bar template that would silently drop all, or more than half, of its component's text lines (axis labels, legend entries, titles and, for a chart with valid axis data, numeric ticks count as used) becomes a text panel that keeps the text, with a needs-attention reason.
4. **Chart geometry.** For `line_chart` / `bar_chart` labels, the chart's own shapes are checked: regularly spaced, equal-width shapes sharing a baseline and varying in height are bars; a wide continuous vector with no such shapes is a line. A clear disagreement uses the geometry's type and adds a review reason; ambiguous geometry keeps the label. A chart-type label (`ranked_list`, `line_chart`, `bar_chart`, `donut_chart`) with a classifier confidence below 0.5 (`WEAK_LABEL_CONFIDENCE`) does not build a chart by itself: unless the shapes show three or more aligned bars or a wide vector, the component becomes a text panel that keeps all its text, with an info flag ("Label ... has low confidence (...); kept as text instead of a chart."). Clear shapes still build the chart, whatever the label's confidence.
5. **Backgrounds.** `backgroundPaths` get a rectangle per card (own fill, background child, or ancestor fill; gradients use their average colour), plus rounded rectangles for chips and absorbed banners, positioned with pixel margins in one page-wide unit (frame ÷ 12).
6. **Page metadata.** The title is the large loose text at the top of the frame when there is one; otherwise the design's name, or, when that is a generic Figma name (`Frame 29`, `Desktop - 3`, `draft`, `body`, `div`, `Main Content`, ...), the first header text. Two or more `msBar2d` widgets get one `shared-chart-limits` group in `widgetGroups`, as in the company sample.
7. **Checks and report.** The page is validated against the guide's rules. The report lists `needs_review` (with reasons), unverified templates, text with a WCAG contrast ratio below 1.5 (likely invisible) or 1.5–3 (low contrast), invalid categories, parts that were not placed, and more. `page.json` itself carries only Vista keys.

Known limits:

- **No Vista runtime to confirm against.** The output follows the company guide and one sample page; nothing here has been rendered by Vista. The `table` and image templates, the label + bar pair, the chart `paletteColors`, annotation offsets (design pixels used 1:1) and the chip margins (page frame ÷ 12, 1 design px = 1 margin px) are all unverified.
- **Chart values are read only where the design contains them:** numbers shown in the design (label + bar rows, donut legends such as `Name: 45.0%` or `Name (141)`), or bar sizes fitted through readable axis tick labels (relative to the tallest bar, max 100, when there are fewer than two ticks). Line and area charts only carry bounding boxes, so their values are deterministic placeholders. Charts with nothing readable stay at `0`. Each chart widget's value source is recorded in the report (`value_sources`).
- **Chart colours come from the design only when clear:** the most common bar fill, the line's stroke (or an area's fill), legend markers or arc fills for donuts; white, near-white and background rectangles/frames are ignored, otherwise `paletteColors` stays unset (donuts fall back to the guide's default).
- **The sidebar is left out by default** (`include_chrome=false`), so the content reflows to 12 columns; top bars and headers stay.
- **Flat frames are handled only approximately.** When a frame is mostly flat (its first node with 2+ children has at least 8 children and at least 30% of them are bare leaves) `regroup.py` wraps each large filled rectangle and the siblings lying inside its box into one synthetic frame (`"synthetic": true`, id `regroup:<rectangle id>`), nested by containment, before the classifier and the generator run; the report says how many were created and a "Frame is mostly flat" attention flag is always raised. The gate numbers and the rectangle rules (longest side over 64 px, under 95% of its parent, siblings at least 80% inside) are uncalibrated: they were written down after looking at two flat designs and were not tested on others. Grouping is by position only, so decorative shapes and charts drawn as bare vectors can still come out wrong. The gate counts every bare leaf, separator lines and a loose title included, so it can fire on a well-grouped design: then (no card rectangle to regroup) the flag is info, not attention. The classifier cache key gets a `|flat-regroup-1` marker only for designs where the step fires. A flat frame with no card rectangles gets the flag and is otherwise unchanged; if the classifier still returns no components, `/generate` answers `422` ("no components") and nothing is cached.
- Classifier output varies between fresh runs, so the same design can produce different widgets, labels and review flags. Results are cached per design (see above) so repeated generates are stable until the design or `CLASSIFIER_VERSION` changes or you re-classify. The generator trusts the labels except for the chart-geometry check.
- Donut segments are generic placeholders unless the design has readable segment text or a proper legend, and several mini-charts inside one component become one widget.
- Text and feed panels (activity feeds, task lists, KPI cards, headers) are generated as annotation-only `column2d`, not as the `comment` widget, because the guide and sample show no body-text field for `comment`.
- Many numeric thresholds (grid tolerances, chip and chart-geometry limits, contrast levels) were chosen while reviewing a small set of dashboard designs and are not validated on a wide range of designs; `python -m generator.compare` shows what a change moves.
- **Text attachment and title rules are uncalibrated and positional.** The loose-text cascade, the page-title numbers (top quarter of the frame, at least 16 px) and the bar value-label reach were set while reviewing a few designs. A loose text with no recorded parent (or with the page frame as its parent) goes to the nearest component however far away; several texts attached from outside a tile are pinned to its top edge and stacked.
- **Text panels now become charts with generic placeholder categories** when a chart label fits but the values are not in the design (a chart template given only placeholder segments or categories keeps its text next to them instead of turning into a text panel). Only a chart-labelled component where not one line is a title, axis label, tick, legend entry, value or segment is still a text panel.
- **The 0.5 weak-label cut-off is uncalibrated.** It was chosen from an audit of 69 chart components across 25 designs, where 8 of the 9 components below it were wrong. It only looks at the classifier's confidence and at bars / a wide vector in the node tree: a low-confidence label on a component that really is a chart but draws no bars or line (for example a chart made of images or pattern fills) becomes a text panel.
- Chart components that the classifier mislabels with confidence of 0.5 or more are not caught, and charts labelled as non-charts (for example a candlestick plot labelled as a KPI strip) never become chart widgets.
- **A loose row exactly equidistant from two components** is attached deterministically (overlap, then the smaller component, then the id) but can still land in the wrong one.
- **A set of sibling ring gauges can end up as a mix of donuts and text panels**: a title attached to one ring gives it a title, so it becomes a donut with placeholder segments while its siblings, with no title or segments, stay text panels.
- **Flat-frame regrouping is by position only** (see above); it is applied to the frame's first multi-child node and not to flat cards deeper down.

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Backend Manager UI (the old dashboard, unchanged) |
| `GET` | `/app/` | The new front end, served from `frontend/dist` when that folder exists (see "4. Front end") |
| `GET` | `/health?deep=` | Health check. Plain: `{status: "ok", message}`. `?deep=true`: `{status, supabase, jev_key, classifier_version}`: `supabase` is `"ok"` or `"error"` (a one-row read of the designs table, given up after 3 seconds; `status` is `"ok"` only when it is `"ok"`), `jev_key` is `true`/`false` (whether `JEV_API_KEY` is set; the key itself is never returned), `classifier_version` is `CLASSIFIER_VERSION`. The classifier is not called, no failure reason is returned, and the answer is always HTTP 200 while the app runs. |
| `GET` | `/designs?limit=&offset=` | List saved designs (metadata only, paginated, `limit` ≤ 500, newest first). Returns `{success, data, total}`: `data` is the requested page, `total` is the exact number of saved designs (Supabase `count="exact"`), the same on every page. |
| `POST` | `/designs` | Save a new design |
| `GET` | `/designs/{id}` | Get raw design JSON |
| `POST` | `/designs/{id}/normalize` | Normalize node tree |
| `POST` | `/designs/{id}/classify?reclassify=` | Classify components. Uses the cached classifier result when valid (see below); `reclassify=true` forces a fresh Jev call and overwrites the cache. |
| `POST` | `/designs/{id}/generate?reclassify=&include_chrome=` | Normalize → classify → generate. Returns `{page, report, layout, source, flags, unplaced, classifier}`: the `page.json`, the review report, one layout entry per tile (cell position, widget type, title, source node ids, flagged), the classified boxes with the frame size, the flags split into `attention` and `info`, the parts that were not placed, and where the classifier result came from (`cached`, `fresh` or `fresh (cache outdated)`). By default components labelled `sidebar_nav` (and anything nested in them) are left out of the tiles so the grid reflows to the content, and listed as info ("page chrome excluded: sidebar_nav"); `include_chrome=true` keeps them. Responds `422` with a message when the classifier returns no components or the generator produces 0 widgets; such results are not cached. |
| `POST` | `/package/plan` | Body `{entries: [{design_id, name?, slide_id?, subject_area?, topic?, slide_name?}], shared?: {subject_area?, topic?}}`; `design_id` must be a **string**: send `"52"`, not `52`, even when `GET /designs` returns the id as a number (a number is refused with `422` "Input should be a valid string"); empty strings and nulls are accepted, but leaving a field out is cleaner. Resolves where each design of a batch goes (see "Several designs at once"): an entry's own values win, then `shared`, then the defaults. Returns each entry's `path`, `errors` (invalid values) and `duplicates` (same path or slide id as another design), and `shared_errors` (problems of the shared values). No database, no classifier. |
| `POST` | `/package/zip` | Body `{entries: [{design_id, slide_id?, subject_area?, topic?, slide_name?, error?}], shared?, include_chrome?}` (`design_id` a string, as for `/package/plan`). Returns one zip (`vista-pages.zip`): `src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json` per design and `summary.json` next to `src/`. See "Several designs at once". |

**Classifier cache.** Classifier results are stored per design in `backend/.cache/classify/{id}.json` (git-ignored). An entry is used only if the design id, a hash of the design JSON and `CLASSIFIER_VERSION` (a constant in `classifier.py`; bump it whenever the splitter, normalizer or Jev prompt/model changes) all match; otherwise Jev is called again. Delete the folder, or pass `?reclassify=true` (the dashboard's Re-classify checkbox), to refresh. A cached result needs no `JEV_API_KEY`.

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

# For the tests (httpx is also needed by FastAPI's TestClient)
pip install pytest httpx

# Create .env
echo "SUPABASE_URL=https://your-project.supabase.co" >> .env
echo "SUPABASE_KEY=your-anon-key" >> .env
echo "JEV_API_KEY=your-jev-api-key" >> .env

# Run
uvicorn main:app --reload        # serves on http://127.0.0.1:8000
```

Open `http://127.0.0.1:8000` for the Backend Manager UI.  
Open `http://127.0.0.1:8000/docs` for Swagger.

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

-- Allow anon reads and writes (POC only: these open policies are not safe for production)
CREATE POLICY "allow anon insert" ON public.designs FOR INSERT TO anon WITH CHECK (true);
CREATE POLICY "allow anon select" ON public.designs FOR SELECT TO anon USING (true);
```

The anon insert/select policies above are for the proof of concept only; restrict them (auth, row-level rules, a server-side key) before using real data.

---

### 4. Front end (`frontend/`)

A React + TypeScript app built with Vite, replacing the Backend Manager page step by step. Everything is bundled: the fonts (Poppins, Geist Mono) come from `@fontsource` packages and nothing is loaded from a CDN at runtime. Design tokens (colours, spacing, type sizes) are CSS variables in `frontend/src/tokens.css`. Tabs:

- **Designs:** the list with the `total`, search, pagination and per-row Open / Normalize / Classify / Generate / View JSON. Tick rows (click, shift-click for a range, Ctrl+A for the page) and a **bulk bar** appears: Normalize, Classify, Generate and Download zip run on the ticked designs one at a time, with progress (`3 of 5 done · 1 failed`), Stop, Clear and a per-row Retry; a failure marks that design and the run carries on. Above the list are the shared **Subject area** and **Topic** (remembered in `localStorage`); each ticked row shows its slide name and slide id, an "edit path" link for an own subject area and topic, and the resulting path. These come from `POST /package/plan` (debounced), which also gives the duplicate-path and duplicate-slide-id warnings. **Download zip** generates what is not generated yet, then downloads the zip built by `POST /package/zip` (company layout plus `summary.json`; the browser builds nothing). A refused zip (422, for a clash or an invalid value) is shown in the bar; designs that failed are listed in `summary.json`.
- **Design workspace** (Open): the source panel and the 12 × 12 generated panel from the real `generate` response, review report, raw JSON, the saved JSON drawer, and **Package details** (slide id, title, subject area, topic, slide name), which go out as the generate query parameters; the `target_path` of the response is shown.
- **Add design:** paste a plugin export and save it with `POST /designs`. The checks run in the browser first (name, node id such as `1234:5678`, `1234-5678` or an instance id like `I1:2;3:4`, JSON syntax and a `children` list); **Insert sample JSON** fills the form with `frontend/src/sampleDesign.json`, a small synthetic design shaped like the plugin export (a backend test checks that it normalizes).
- **Score all:** generates every design of the list one at a time (score only: the same `generate` call, nothing changes in the generator) and fills a table of widgets, tiles, items needing attention, info items, validation errors and time, with a Total row and the elapsed time. Stop ends it; a failure stops it and offers "Retry from this design".
- **Status:** `GET /health?deep=true` (the service answers, Supabase, whether the classifier key is set, the classifier version) with a link to `/docs`; the dot in the top bar uses the same check.

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173/app/ ; API calls are forwarded to http://127.0.0.1:8000 (see vite.config.ts)
npm run build    # type-checks, then builds to frontend/dist
npm test         # unit tests (Vitest) for the pure logic, no browser
```

Start the backend (`uvicorn main:app --reload` in `backend/`) for the dev server to have something to talk to. After `npm run build`, FastAPI serves the built files at `http://127.0.0.1:8000/app/` (the folder is looked for when the backend starts, so restart uvicorn if you built after starting it); the old dashboard stays at `http://127.0.0.1:8000/`. If `npm run build` in Git Bash on Windows reports that `"node"` is not recognized, run it from PowerShell or cmd instead.

A design id is an opaque string in the app: the table's own id (a number in some databases, a uuid in the SQL above) is converted once, in `api.ts`, as responses come in, and request bodies are built from strings and carry only what was typed. The list asks for up to 500 designs (`GET /designs?limit=500`) and shows the `total`; search and pagination run in the browser over those. Tile placement is never computed in the front end: every tile sits where `layout[]` says. The unit tests (`npm test`, Vitest, in `frontend/src/*.test.ts`) cover the pure logic only: search filtering and pagination, the selection rules (click, shift-click range, select the page), the node-id and JSON checks of Add design, and the report grouping, including kinds the report does not know. There are no component or browser tests in the repo; the screens were checked by hand and with throw-away Playwright scripts against a fake backend. The backend suite covers the `/app` mount and the sample design.

---

## Running the generator

### From the dashboard

Open `http://127.0.0.1:8000`. **Generate** (next to the Design ID field and on each saved-design row; tick **Re-classify** to bypass the classifier cache, **Include page chrome** to keep the sidebar) calls `POST /designs/{id}/generate` and shows the source boxes beside the generated 12 × 12 tiles. Hovering or clicking a box or tile highlights its counterpart; clicking a tile shows its widget JSON and review reasons. The summary line shows the classifier source (cached / fresh). Flags are split into **Needs attention** (rejected legends, bad categories, validation errors, invisible text (contrast ratio below 1.5), label/geometry overrides, low label confidence, unverified templates, a widget that fell back to a text widget) and **Info** (low-contrast text with a ratio of 1.5 to 3, digit-roll numbers joined or moved); only attention items count in the "!" marker, the summary and the table. Unplaced parts are listed with name, size and position. There are also Copy / Download `page.json` and a collapsed raw JSON view. In the design list each design has a checkbox, with **Select all**, **Clear selection**, **Generate selected** and **Download zip** above the list (see "Several designs at once"); the result line of a design shows its widgets, tiles, attention and info items, validation errors and time, and clicking it previews that page. The results are for scoring only, not for tuning the generator.

### From the command line (offline report)

The sample designs are not in the repo (they are company data):

1. Open the Backend Manager UI (`http://127.0.0.1:8000`), load a design with `GET /designs/{id}` and use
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

`python -m generator.compare` is a regression check: it regenerates every saved design that has a cached classification (no Jev calls) and compares per-design metrics (tile count, the ordered list of cols × rows × widget type, and the number of attention and info items) with a saved baseline in `backend/.cache/baseline.json` (git-ignored). It prints every difference and exits 1 if there are any; `--accept` rewrites the baseline after you have reviewed a change.

### Packaging for the Vista static API

`python -m generator.package` writes a page where the company's static API expects it, using a saved design and its cached classification (no Jev calls):

```bash
cd backend
python -m generator.package 36 --slide-id EC001 --subject-area sales --topic ecommerce \
    --slide-name revenue-summary --title "E-commerce Revenue Summary"
# -> samples/out/vista-static-api/src/data/page/dashboard/sales/ecommerce/revenue-summary/page.json
```

`--slide-id` must be exactly 5 characters and becomes `contentId` and `slideId` (the `staticData` labels follow it); `--slide-name` must be kebab-case; `--subject-area` and `--topic` must be lowercase. `--out` changes the output folder (default `backend/samples/out/vista-static-api`, git-ignored) and `--include-chrome` keeps the sidebar. The same values work as query parameters on `POST /designs/{id}/generate` (`slide_id`, `title`, `subject_area`, `topic`, `slide_name`; invalid values answer `422`, and with all three path parts the response includes `target_path`); the dashboard has matching optional inputs that show the target path. The API does not write files. The single-design **Download page.json** button is unchanged.

#### Several designs at once (dashboard)

Above the list are two shared fields, **Subject area** and **Topic**. They apply to every ticked design that has no override of its own, and the last values are kept in the browser's `localStorage` and restored on load (if storage is blocked the fields simply start empty and nothing is saved). Tick designs in the list (or **Select all**). Each ticked design shows its **slide name** and **slide id**, the resulting path in small text and, after generating, its result line. A small **edit path** link on the row reveals that design's own subject area and topic (hidden by default); **use the shared path** hides them again and drops the overrides. An empty field uses the default:

- **Subject area and topic**, in this order: the design's own value, else the shared field, else the design name, kebab-cased (accents dropped; `design-<start of the id>` when the name has no letters or digits).
- **Slide name:** the design name, kebab-cased. The shared fields never change it.
- **Slide id:** `G` + the last four letters/digits of the design id, as for a single generate. If two designs would get the same id the later one is changed just enough to differ (`G1111`, `G1112`, ...), so the zip never repeats a slide id by default; this depends on the order in the list, so it can change when the selection changes. A typed id is never changed.

The same validation as the command line applies (5-character slide id, kebab-case slide name, lowercase subject area and topic: letters, digits, `-` or `_`). A problem in a shared field is shown once beside the fields, not on every design that uses it. Two designs that would end up at the same path, or with the same slide id (case-insensitive), are flagged beside both designs as you type; the zip is refused (`422`, nothing built) until that is fixed, or while a shared field is invalid, because the second file would overwrite the first.

**Generate selected** runs the ticked designs one at a time with their values (cached classifier result when valid, otherwise Jev; the Re-classify checkbox is ignored here; Include page chrome is used) and shows `3 of 5 done`. A design that fails, for example with `422` for an empty classification, gets its error beside it and the others carry on; **Stop** ends the run after the current design. **Download zip** sends the ticked designs that have been generated (failures with their error text), their slide names and slide ids, their own subject areas and topics and the shared values to `POST /package/zip`. The server resolves the paths the same way as the list does and regenerates each page from the cached classifier result, so the zip matches the list and no page data goes back and forth; designs not generated yet are left out. The zip holds one `src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json` per design that generated and a top-level `summary.json` outside `src/`:

```json
{"designs": [{"design_id": "...", "title": "...", "path": "src/data/page/dashboard/.../page.json",
              "widgets": 7, "attention_items": 2, "info_items": 1, "error": null}]}
```

There is one row per design, in list order; a failed design has `path`, `title` and the counts as `null` and its `error`. `attention_items` and `info_items` are the counts of the Needs attention and Info lists (not tiles). Nothing else from the design goes into the summary.

`python -m generator.sample_check` compares the generator with the company's sample page and needs the
`handoff/company/` folder; without it the three sample tests are skipped.

---

## Tests

```bash
cd backend
python -m pytest
```

- `test_generator.py` — generator rules (grid, widgets, charts, backgrounds, contrast, parts) on synthetic trees.
- `test_api.py` — `POST /designs/{id}/generate`, the list/classify endpoints (including the list `total`), `GET /health?deep=true` (no classifier call, no key leaked, a hanging Supabase cut off) and `POST /package/plan` / `/package/zip` (layout, summary, failures that carry on, refused clashes), using FastAPI's `TestClient`, a fake Supabase client, a stubbed classifier and `fixtures/`; no network.
- `test_api.py` also posts the front end's `/package/plan` and `/package/zip` payloads to the real app (the shared examples in `fixtures/package_payloads.json`, with a table whose ids are integers, all fields empty, shared fields only, per-row overrides, a mix and uuid ids), and pins that `design_id` must be a string; the same file is what the front end's Vitest suite checks its payload builders against. It also covers serving `frontend/dist` at `/app` (only when the folder exists) the old dashboard still answering at `/`, and that the front end's sample design (`frontend/src/sampleDesign.json`) is shaped like the plugin export and normalizes.
- `test_package.py` — packaging several designs: kebab-case defaults, path building (own value over shared value over the design name), unique default slide ids, duplicate path / slide id detection, shared-value validation, `summary.json` rows and the zip contents.
- `test_compare.py` — the `generator.compare` regression tool on the synthetic design.
- `test_regroup.py` — the flat-frame regroup on synthetic frames: nested cards, a well-grouped frame that stays byte-identical, the gate numbers, the report entry and flag, and the cache key.
- `test_text_attach.py` — chart tiles keep every unconsumed text line, loose text attaches by containment then recorded parent then nearest (order-independent), skipped titles are read, the page title rule, and the info-level flat-frame flag.
- Three generator tests read the company sample from `handoff/company/` and are skipped when it is absent.
- `test_normalizer.py` — its two regression fixtures (`fixtures/synthetic_dashboard_samples.json`, `fixtures/synthetic_sales_funnel.json`) are synthetic stand-ins; no company data is committed.

---

## Key Design Decisions

**Why delegate Supabase fetch to the UI iframe?**  
Figma's plugin sandbox has unreliable `fetch` support. The UI panel runs in a real browser iframe with full network access, so `code.ts` passes the URL + API key to `ui.html` which performs the actual HTTP request.

**Why does the normalizer de-duplicate bubbled texts?**  
Figma component instances share masters. Without deduplication, the same text string (e.g. `"Revenues"`) appears 2–3× at every ancestor, inflating text counts and causing the classifier to misfire on thresholds like `len(texts) <= 6`.
