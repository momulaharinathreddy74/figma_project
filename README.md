# Figma Report Generator

A full-stack pipeline that extracts Figma design data, classifies dashboard components, and generates a Vista `page.json` (a 12 × 12 grid of tiles holding chart/text widgets) — with no paid integration. Designs come in through the Figma plugin, or by pasting a Figma link (imported through the Figma REST API with a free personal access token).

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
│   ├── figma_rest/           Import from a Figma link through the REST API, in the plugin's JSON (see its README)
│   │   ├── url.py, client.py, convert.py, importer.py, compare.py, cli.py
│   │   └── tests/              pytest suites (no network)
│   ├── fixtures/             small synthetic designs used by the tests
│   ├── test_*.py             pytest suites (normalizer, classifier, generator, API)
│   ├── static/
│   │   └── dashboard.html    Backend Manager UI (served at GET /)
│   └── .env                  SUPABASE_URL, SUPABASE_KEY, JEV_API_KEY, FIGMA_TOKEN (git-ignored)
│
├── frontend/                 New front end (React + TypeScript + Vite), served at /app once built (see "4. Front end")
│   ├── src/                  App, components, API calls, review-report grouping
│   │   └── figma/              Add design from a Figma link: link check, hook, form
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

#### Step 1b — Import from a Figma link (REST API)

The plugin is not the only way in. Paste the link of a frame (in Figma: right-click the frame, **Copy link to selection**) on the front end's **Add design** screen (**From Figma link**), in card 3 (**Import from Figma Link**) of the Backend Manager page at `http://127.0.0.1:8000/`, or call `POST /figma/import`. The backend fetches that frame from the Figma REST API (`GET /v1/files/:key/nodes?ids=…`) and **converts it to the plugin's JSON** (the `backend/figma_rest/` package, `convert.py`; its README has the details), then saves it with the same columns the plugin fills (`name`, `figma_node_id`, `file_name`, `page_name`, `extracted_at`, `raw_json`). Both ways stay: a design from either is the same row, and everything after it (normalize, Jev, the model, the generator) cannot tell them apart.

- **Same output.** The REST API describes a node differently (defaults left out, RGBA colours, the font settings in a `style` object, `visible` and `opacity` missing when default). The converter writes the plugin's keys, per node type, with the defaults spelled out, colour and opacity apart, `x`/`y` absolute, the `POLYGON` type name, "mixed" for text styled in several ways, and the plugin's 50-level depth limit. Checked on the 72 saved designs (22,184 nodes): rewritten the way REST describes them and converted back, every node and key comes back, and the normalizer output and all 134 extractor columns are identical to the plugin's. The property names, value sets and defaults the converter relies on were checked against Figma's published REST API types (`figma/rest-api-spec`); on 30 live frames (7,641 nodes) fetched again through the REST API and compared with their plugin-saved copies, there was no node or key difference and the normalizer output and extractor rows were identical; only the variable-font axes and a "raw" letter-spacing, which REST does not send, differ. `python -m figma_rest compare` repeats this on your own frames. What REST cannot give is not invented: variable-font axes (`fontName.variationSettings`) and the letter-spacing unit label.
- **Setup.** Create a personal access token in Figma (Settings > Security > Personal access tokens, scope **File content: read**) and put it in `.env` as `FIGMA_TOKEN`. It is sent only to `api.figma.com`, never returned or logged (`GET /figma/status` says only whether it is set).
- **A link to a file without a frame** (no `?node-id=`) lists the file's frames (`POST /figma/frames`) to pick from. A link to a page is refused.
- **No duplicates.** If the same frame of the same file is already saved with identical content, no row is added (`"status": "unchanged"`), so a repeated import costs no second Jev run. Content that changed in Figma is saved as a new design, like a plugin save.
- **Checking it against the plugin on your own file.** Save a frame with the plugin, then: `cd backend && python -m figma_rest compare "<link to the same frame>"`. It fetches the frame through the REST API and diffs it, node by node, with the plugin-saved row of the same node id (keys only one side has, values that differ, nodes missing). `python -m figma_rest frames "<link>"` lists a file's frames.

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

Supports 22 labels: `kpi_card`, `kpi_strip`, `line_chart`, `bar_chart`, `table`, `ranked_list`, `sidebar_nav`, `donut_chart`, `header`, `progress_widget`, `activity_feed`, `task_list`, `calendar`, `map`, `profile_card`, `quick_actions`, `promo_card`, `filter_bar`, `search_bar`, `pagination`, `badge`, `other` (plus a second question per node: single widget, layout container or widget part). `filter_bar`, `search_bar` and `pagination` are the controls around a table or chart: they exist so a filter bar of dropdowns is not read as a `table`, and Jev treats them like `header` / `sidebar_nav` (one component, children not looked at). `CLASSIFIER_VERSION` is `2`: results cached under version 1 are recomputed by the next classify call.

**Top-down traversal.** Classification walks the tree from the root: each node is classified, then its children are looked at to decide whether to commit the node as one component or descend into it. Key rules:

- Primitive shapes (and empty / non-component nodes) never count as widgets on their own.
- A container is only split when it has at least two widget-like children (look-ahead).
- If Jev is unsure of the structure but gives `layout_container` a minimum hint, children are still inspected (e.g. page-sized frames with hidden names).
- Page chrome labelled by Jev with high confidence (e.g. `top_navbar`) is kept atomic; its children are not split out.
- A table drawn as a stack of strips stays one component: a container Jev labels `table` (confidence 0.5 or more) whose 3 or more children are stacked vertically, touching (gap of 2 px or less) and share the same left and right edge is not split, however Jev labels the strips; the strips' text is read through the parent. The component carries a `stacked_table` note (and `stacked_table: true` in the skeleton). It does not apply to a page-sized node, and the thresholds (`STACK_*` in `classifier.py`) are uncalibrated. It acts only when a design is classified afresh; a cached result keeps its old split until re-classified (`?reclassify=true`).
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

1. **Components.** Components labelled `sidebar_nav`, `filter_bar`, `search_bar` or `pagination` (page chrome) are left out unless `include_chrome` is set (top bars and headers stay). Parts that sit inside the page frame but outside the grid (a header strip, say) and carry text or a fill become components; components mostly inside another are absorbed into it (their text is kept); text-only panels with no text are dropped. Loose text and parts are attached by containment first (the component whose box contains them, the largest overlap if several), then to a sibling component under the parent the classifier recorded, and only then to the nearest component; ties are broken by overlap, then the smaller component, then the id, never by tree order. Text nodes the classifier never labels (loose under the frame, or inside a committed container) are read the same way, except that a text lying on a loose filled shape that no tile draws (a header bar, search box, button or badge that holds no component) stays with that shape and is listed as unplaced instead of landing in an unrelated tile, and the largest loose text of at least 16 px that starts in the top quarter of the frame and lies outside every component becomes the page title (a number or a symbol never does).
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

## ML classifier (Jev picks the components, a model trained on labelled designs names them)

Jev's split decides which nodes of a design are components; a model trained on labelled examples names them, in place of Jev's labels (see "Jev picks the components" below). A rule-based extractor (`ml/extractor.py`) is also available as a second source of components, and its feature code measures every component whichever source picked it. Code: `backend/ml/`, tests: `backend/test_ml.py`.

```
design JSON ──► ml.extractor ──► candidates (one row per important component, ~120 numeric features)
                                        │  + screenshot overlay (c01, c02 ... drawn on the design)
                                        ▼
                           labelled by Claude / by hand ──► ml/data/labels/<design>.csv
                                        ▼
                             ml.dataset merge ──► ml/data/dataset.csv ──► ml.train ──► ml/models/component_clf.joblib
new design ──► ml.extractor ──► ml.predict ──► label + structure + confidence per component
```

**Extractor rules** (`ml/extractor.py`, constants at the top):
- **Visible content only.** The tree is first cut to the page frame and to every ancestor that clips its content. A node with nothing visible is dropped (a scrolling sidebar's items below the fold, a card pushed outside the frame), and a partly visible one keeps only its visible part as its box. A mask cuts the layers above it in its group the same way, and the operand shapes of a boolean operation are cut to its result.
- **What counts.** A visible frame/group/component/instance whose longest side is over 64 px and shortest at least 24 px, with text, shapes or an image inside (or its own image fill). Also, regardless of size: a badge (rounded, filled or stroked, one text, 16–36 × 24–200 px); a progress bar of any thickness (a track and fill pair at least 40 px wide); a horizontal line of 2–3 texts at least 12 px tall (label + value); an image-filled shape with a 96 px long side; and an avatar from 24 px (a round picture, or a small square frame whose content is one picture; it is one leaf).
- **Wrappers.** A child whose box overlaps its parent's by IoU ≥ 0.6 is a pass-through wrapper and is skipped in favour of its children, unless it is the drawn card inside an undrawn layout frame. An undrawn frame whose single child repeats its box is a shell, and the child stands in its place.
- **One component, not its pieces.** A list or table of similar rows is one component: three or more rows up to 64 px tall, or five or more up to 100 px, each at least 2.5 times wider than tall and together filling at least 30% of the node. A table drawn column by column (three or more side-by-side columns, each a stack of three or more rows whose body rows have one height, empty ones such as Actions included) is one component; a row of KPI or chart cards is not, because the label, value and trend (or title, plot and legend) inside a card differ in height. A small KPI card (at most 520 × 200 px, a number, 2–6 texts) keeps its info rows and mini chart inside it. Three or more avatars in a list stay part of the list.
- **Icon fonts.** Text made only of private-use glyphs (FontAwesome in AdminLTE) counts as an icon, not as text.
- Up to 6 levels and 400 components. Flat frames are regrouped first (`regroup.py`). Every row has a parent link and a depth.

`python -m ml.lint_extract RAW_DIR [--save snap.json] [--compare snap.json]` runs the extractor over a folder of raw designs and counts the known defects per design: off-frame boxes, near-duplicate nests, table fragments, the share of components inside the largest one, and small parts kept. Run it before and after each extractor change.

`python -m ml.recall_check RAW_DIR [--save/--compare snap.json] [-v]` is the other half: for each design with a truth file in `ml/data/truth/<design id>.json` (the boxes of every real KPI card, chart and table, measured by a person on the screenshot, in page px), it reports per type how many the extractor found as one component, how many it split into pieces, folded into a bigger component or missed, and how many components it nested inside a found widget. `--template` writes an empty truth file for every design that has none.

**Features** are raw numbers, not Jev's buckets: geometry relative to the page, fill/stroke/shadow, child counts, text statistics (numbers, currency, percent, trend, "ago", dates, weekdays/months, status words), text layout (rows, columns, header row, tick column, label row), shape counts (rects, ellipses, arcs, lines, big/small vectors, images, legend markers, buttons, icons), bars and progress pairs, repeated sibling rows, and 0/1 layer-name hints (`name_*`, dropped with `--no-names`).

**One extractor for labelling and prediction.** `EXTRACTOR_VERSION` (top of `ml/extractor.py`) is stamped on every candidate row, dataset row and trained model. Bump it whenever a selection rule, a threshold or a feature changes. Mixing versions is refused: `merge` skips stale candidate files (re-run `extract`; labels are keyed by node id and stay valid), `ml.train` refuses a mixed dataset, and prediction refuses a model from another version (API: `409`).

**Labels** are `ml/taxonomy.py` (the 22 of `classifier.py` plus `chart`, `pie_chart`, `combo_chart`, `text_block` and `image`, and the three structures `single_widget` / `layout_container` / `widget_part`). `label` is required for a single widget; a container or part may leave it blank.

```
cd backend
python -m ml.dataset extract design.json --design-id d01 --screenshot d01.png   # or --supabase <id>
#   write ml/data/labels/d01.csv:  node_id,label,structure,notes
python -m ml.dataset status          # label counts; reports unlabelled and unknown rows
python -m ml.dataset merge           # -> ml/data/dataset.csv
python -m ml.train                   # cross-validated by design, then final fit; add --no-names to ignore layer names
python -m ml.predict new_design.json --csv out.csv
```

`ml.train` prints a report for designs the model has not seen (GroupKFold by design). With only a few designs those numbers are noisy: add designs until each label has a dozen or more examples spread over several designs.

### Trying the extractor alone (no model, no labels)

`POST /extract` (paste a `design_json`) and `POST /designs/{id}/extract` return the components the extractor finds, with box, depth, parent and a short feature summary (`?features=true` for all of them). Both show up in the backend docs at `/docs`.

### Jev picks the components, the model names them (the default flow)

Jev's top-down split (`classifier.classify_design`: normalizer, then one Jev call per node for its type and structure) decides **which nodes are components**: widgets, containers and parts. That stays the same before and after training; only where the **labels** come from changes.

```
before training   design ──► Jev split ──► components + Jev's labels ───────────────────────────► generator
                                    │
                                    └─► ml.dataset extract --supabase <id> --jev   (training data)
                                          candidates = Jev's components, measured by ml/extractor's feature code
                                          jev/<id>.csv = Jev's answers ──► prefill ──► labels/<id>.csv (check, fix)
                                          ──► merge ──► ml.train ──► ml/models/component_clf.joblib
after training    design ──► Jev split (cached) ──► components ──► trained model labels them ──► generator
```

- `ml.extractor.rows_for_nodes` measures any node with the same ~120 features the rule-based extractor uses, so training rows and prediction rows come from the same code whichever source picked the node.
- `ml.pipeline.relabel_jev_result(raw, jev_result)` keeps everything Jev decided (which nodes, their structure, the skeleton and roles) and replaces the label of every widget and part with the model's. Jev's answer stays on each entry as `jev_label` / `jev_confidence`, and `label_source` says `ml` or `jev`. A widget the model calls `other` becomes a part to review. A component with nothing visible in the frame cannot be measured: it keeps Jev's label and is marked for review.
- Only Jev's answer is cached (the classify cache, as before). The model labels the components on every call, so a retrain takes effect without calling Jev again.

Training data from Jev's components:

```
cd backend
python -m ml.dataset extract --supabase <id> --design-id <id> --jev      # uses the cached Jev result, else calls Jev
python -m ml.dataset extract design.json --design-id d01 --jev-result classify.json   # from a saved result
python -m ml.dataset prefill <id>    # Jev's labels -> labels/<id>.csv for unlabelled components, notes "jev <confidence>"
#   check and fix labels/<id>.csv against the screenshot (overlays/<id>_dN.png), then:
python -m ml.dataset merge && python -m ml.train
```

`prefill` never changes a label that is already there, so it is safe to run again. Rows it adds are marked `jev <confidence>` in `notes`, so checked labels can be told from Jev's guesses; a Jev label outside the taxonomy is left blank to fill in.

### The trained model in use

`ml/models/component_clf.joblib` is the model the `auto` and `jev_ml` backends use (git-ignored; copy a trained file there and the next request picks it up, no restart). The current one was trained in Colab on `ml/data/dataset_clean_v3.csv` (72 designs, 1,224 rows after dropping rows flagged `dup_features`; extractor version 6, 123 features). It has four label classes, `kpi_card`, `chart`, `table` and `other`, and a structure model that is not used after training because Jev decides structure. It was saved with scikit-learn 1.6.1 and loads and predicts identically under 1.9.1 (checked: it reproduces every one of its own training labels); a model file is only guaranteed to load in the scikit-learn version it was saved with, so retrain here if a future version refuses it.

A four-class model cannot name a chart's type or page chrome, which the generator needs, so the labels are **combined**, not replaced (`ml/pipeline.merge_label`):

| Model says | Final label |
|---|---|
| `chart` | Jev's chart type if it named one (`bar_chart`, `line_chart`, `donut_chart`, `ranked_list` ...), else `chart` (type unknown, flagged for review, drawn as an image) |
| `kpi_card`, `table` | that label |
| `other` | Jev's label if it is finer than the model can judge (`header`, `sidebar_nav`, `filter_bar`, `pagination`, `ranked_list`, `kpi_strip` ...); `other` (a part to review) if Jev said `kpi_card`, `table` or a chart type |

Each entry keeps `jev_label`, `ml_label` and `label_source` (`ml` when the final label is the model's, `jev` when Jev's finer label was kept). A model with more classes than these four (a fine-grained one trained by `ml.train`) replaces Jev's labels outright, as before.

Two rules follow once the labels have changed (`pipeline.relabel_jev_result`). A leaf widget the model calls `other` becomes a part, whatever its structure. And Jev's container decision is made again: Jev committed a container because at least two of its children were widgets, and if the model's labels leave fewer than two (Jev cut a table into one widget per row and the model calls each row `other`), the container is one widget again, labelled by the model, and the pieces below it are dropped, as in Jev's own look-ahead. They are not kept as parts, because the generator draws parts as image placeholders. This runs from the deepest container upwards, so a table split into a header and a body of rows ends as one `table` widget.

Everything after labelling is unchanged: the same `{"widgets", "parts", "skeleton"}` goes to the grid, widget, validation and packaging steps. On the 72 saved designs the pages generated with and without the model (all valid, 0 errors): widgets 885 → 736, `table` widgets 188 → 69 (the over-split rows collapsed into whole tables), image placeholders 38 → 38, tiles 603 → 722. Tiles rise because 15 designs that Jev alone laid out as one 12 × 12 tile holding every widget (overlapping row widgets left no gaps for the grid) now come out as separate tiles. The model was trained on these designs, so this shows the wiring works, not accuracy.

### The model-driven walk and its test on unseen designs (`ml/walk.py`)

`ml/walk.py` is the path that does not use Jev: the rule-based extractor picks the candidate components, the model predicts a label and a structure for each, and the same top-down split as the `ml` backend (`pipeline.resolve`) decides what is one widget, what is a container to open and what is a part. The **final components** are the widgets that are a KPI card, a chart (any type) or a table; everything else is listed apart.

```
cd backend
python -m ml.walk --supabase <id>                     # the walk as a tree, then the final components
python -m ml.walk design.json --csv out.csv --json out.json
python -m ml.walk evaluate                            # each kit held out in turn (see below)
python -m ml.walk evaluate --holdout group --value "Dashboard 15" --min-iou 0.6
```

`evaluate` is the test on designs the model has not seen. It holds out one `family` (the kit a design came from: Design, Dashboard, Health) or one `group` (a design) of `ml/data/dataset_clean_v3.csv`, trains a temporary model on the rest with the `ml.train` recipe (never written to `ml/models/`), and walks the held-out designs. The reference is the cleaned dataset's `kpi_card` / `chart` / `table` rows (Jev's labels after cleaning, matched by box at IoU >= 0.7; there are no hand-measured truth boxes yet). Per class it reports found, wrong class, split, merged, missing, recall, and the walk's components that match no reference widget.

On the 72 saved designs (kits held out in turn, reference widgets found with the right class): `kpi_card` 171 of 230 (74 %), `chart` 109 of 128 (85 %), `table` 58 of 75 (77 %); 21, 33 and 8 components matched nothing.

**How close the extractor's candidates are to Jev's components.** Measured on the 1,224 components in the cleaned dataset (same box, IoU >= 0.7, no model involved): the extractor picks 93 % of Jev's `kpi_card`s, 99 % of its `chart`s and 97 % of its `table`s, 55 % of the rest (`other`: headers, filter bars, sidebar pieces) and 74 % of its containers; it picks about 1.6 times as many nodes as Jev, mostly `other`. An earlier version of the column-table rule took a row of KPI cards (label, value and trend stacked in each card) or of chart cards for a table of columns and listed none of the cards; that was 58 of the 75 missed KPI cards, charts and tables, and fixing it moved the three numbers from 79 / 80 / 96 %. What remains of the walk's misses is mostly the model: the Dashboard kit's KPI cards (54 %) look unlike the other kits', and Jev's own labelling differs from the model's in many "extra" components (a "bar chart card" Jev called `other`, a KPI card Jev called a chart).

### Choosing the backend (`ml/pipeline.py`, `main.py`)

Every backend returns the same `{"widgets", "parts", "skeleton"}` as `classifier.classify_design()`, so the generator, the API and the front end are unchanged.

| Backend | Components from | Labels from | Use |
|---|---|---|---|
| `auto` (default) | Jev | the trained model once `ml/models/component_clf.joblib` exists, Jev before | the normal setting |
| `jev` | Jev | Jev | force Jev's labels |
| `jev_ml` | Jev | the trained model (low confidence → `needs_review`) | force the model's labels |
| `ml` | the rule-based extractor | the trained model | comparison with the extractor |
| `labels` | the rule-based extractor | `ml/data/labels/<design_id>.csv` (confidence 1.0; unlabelled → a part to review) | rule-extracted designs labelled by hand |

Pick the default with `CLASSIFIER_BACKEND=auto|jev|jev_ml|ml|labels` in `.env`, or per request: `POST /designs/{id}/classify?classifier=jev_ml` and `POST /designs/{id}/generate?classifier=jev_ml`. The response's `classifier` field says where the result came from: `cached`, `fresh` or `fresh (cache outdated)` for Jev, with ` + ml` when the model labelled Jev's components; `ml` or `labels` for those two backends. `GET /health?deep=true` reports `classifier_backend` and `ml_model` (`null` until trained). A model from another extractor version → `409`; `jev_ml` with no model → `503` with the command to run. The Jev path needs `JEV_API_KEY` whenever a design has no valid cached Jev result.

`layout_capture.py` (shared layout lookup) is used by both paths.

### Labels and the company's widget types

The company guide asks for five kinds of region and lists 12 widget types; our labels are our own set built on top of them. KPI and header tiles are not separate widget types: they are a hidden `column2d` with the text, lines and rectangles placed on it as annotations. The mapping is `backend/generator/mapping.py`.

| Our label | Guide region | Vista widget | Status |
|---|---|---|---|
| `kpi_card`, `kpi_strip`, `progress_widget` | KPI tile | `column2d`, annotation text | built |
| `header` | Header tile | `column2d`, annotation text | built |
| `bar_chart` | Chart tile | `bar2d` / `column2d` | built |
| `ranked_list` | Chart tile | `bar2d` + `msBar2d` pair (label + bar rows) | built, pair unverified |
| `line_chart` | Chart tile | `line` | built; values are placeholders |
| `donut_chart` | Chart tile | `doughnut2d` | built |
| `chart` (ML only) | Chart tile | none, shown as `image` | a chart of unknown type: flagged for review |
| `pie_chart` (ML only) | Chart tile | drawn as `doughnut2d` | stand-in: `pie2d` not built |
| `combo_chart` (ML only) | Chart tile | none, shown as `image` | no template: reported as unmapped |
| `table` | Table tile | `table` | built, format unverified |
| `text_block` (ML only), `activity_feed`, `task_list` | Comments tile | annotation text in `column2d` | stand-in: `comment` parked |
| `profile_card`, `promo_card`, `quick_actions` | none | `column2d`, annotation text | our own addition |
| `sidebar_nav`, `filter_bar`, `search_bar`, `pagination` | none (page chrome) | `column2d` text if kept | left out of the tiles unless `include_chrome` |
| `badge` | none | `column2d` text | absorbed into the card it sits in |
| `calendar`, `map`, `image` (ML only), `other` | none | `image` placeholder | built, unverified |

| Vista widget | What it is | Fed by | Status |
|---|---|---|---|
| `column2d` | vertical bar; also hosts every KPI, header and text annotation | `bar_chart` and all text-like labels | built |
| `bar2d` | horizontal bar | `bar_chart`, `ranked_list` | built |
| `msBar2d` | multi-series horizontal bar | `ranked_list` (the 70 % half of the pair) | built, unverified |
| `line` | line chart | `line_chart` | built |
| `doughnut2d` | donut | `donut_chart`, `pie_chart` | built |
| `table` | data table | `table` | built, unverified |
| `image` | static image | `calendar`, `map`, `image`, `other` | built, unverified |
| `msColumn2d` | multi-series vertical bar | none | not built |
| `msLine` | multi-series line | none | not built |
| `pie2d` | pie | `pie_chart` (as a donut) | not built |
| `msCombi2d` | bar + line combination | `combo_chart` | not built, no template |
| `comment` | insights / text block | none (text goes to annotation instead) | parked: the template exists, no label points at it |

Series count is a feature of a chart, not a label, so multi-series bar and line charts carry the same label as single-series ones. Rings and gauges are labelled `donut_chart` today; whether a single-value ring is a `kpi_card` is not decided.

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/legacy` | Backend Manager UI (the older dashboard; card 3, **Import from Figma Link**, takes a link and stores the design) |
| `GET` | `/` · `/app/*` | The single front end (landing site at `/`, Vista UI at `/app`), served from `frontend/dist` when that folder exists (see "4. Front end"). Every API route below is also served under `/api` (`/api/designs`); the front end calls only `/api`. |
| `GET` | `/health?deep=` | Health check. Plain: `{status: "ok", message}`. `?deep=true`: `{status, supabase, jev_key, classifier_version}`: `supabase` is `"ok"` or `"error"` (a one-row read of the designs table, given up after 3 seconds; `status` is `"ok"` only when it is `"ok"`), `jev_key` is `true`/`false` (whether `JEV_API_KEY` is set; the key itself is never returned), `classifier_version` is `CLASSIFIER_VERSION`. The classifier is not called, no failure reason is returned, and the answer is always HTTP 200 while the app runs. |
| `GET` | `/designs?limit=&offset=` | List saved designs (metadata only, paginated, `limit` ≤ 500, newest first). Returns `{success, data, total}`: `data` is the requested page, `total` is the exact number of saved designs (Supabase `count="exact"`), the same on every page. |
| `POST` | `/designs` | Save a new design |
| `GET` | `/designs/{id}` | Get raw design JSON |
| `GET` | `/figma/status` | `{token_set}`: whether `FIGMA_TOKEN` is set (never the token) |
| `POST` | `/figma/frames` | Body `{url}`: the top-level frames of the file a Figma link points at, `{file_name, node_id, frames: [{id, name, type, page, width, height}]}`. Needs `FIGMA_TOKEN` (`503` without), `422` for a link that is not a Figma file link |
| `POST` | `/figma/import` | Body `{url, node_id?, name?}`: fetch the frame the link names (or `node_id`, from `/figma/frames`) through the REST API, convert it to the plugin's JSON and save it as a design. `{status: "created" \| "unchanged", data: [row metadata], source: {file_key, node_id, file_name, page_name, nodes}}`. `422` for a link with no frame or one to a page, `403`/`404`/`429` as Figma answers |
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
echo "FIGMA_TOKEN=your-figma-personal-access-token" >> .env     # only for importing from a Figma link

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
npm run dev      # http://localhost:5173/ (landing) and /app (Vista); /api is forwarded to http://127.0.0.1:8001 (BACKEND_URL changes it)
npm run build    # type-checks, then builds to frontend/dist (landing site + the app, for local use)
npm run build:landing   # the landing site only, to frontend/dist-landing (the only thing to deploy; see below)
npm test         # unit tests (Vitest) for the pure logic, no browser
```

Start the backend (`uvicorn main:app --reload` in `backend/`) for the dev server to have something to talk to. After `npm run build`, FastAPI serves the built files at `http://127.0.0.1:8001/` (landing) and `/app/` (Vista) (the folder is looked for when the backend starts, so restart uvicorn if you built after starting it); the old dashboard stays at `http://127.0.0.1:8000/`. If `npm run build` in Git Bash on Windows reports that `"node"` is not recognized, run it from PowerShell or cmd instead.

**Deploying.** Deploy only the landing site, as a static site: `npm run build:landing` and upload `frontend/dist-landing/`. It has the four pages (`/`, `/technicality`, `/limits`, `/about`), no app and no API; each route has its own `index.html`, and `404.html` and `_redirects` cover hosts that fall back to the home page. Never deploy the backend or the app: they hold the Supabase, Jev and Figma keys, read real designs and have no login.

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
