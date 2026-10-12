# figma2code: Project Overview and Change Log

Written 2026-10-07. Covers the whole repository, and then every change made in the session that added the rule-based extractor and ML classifier.

---

## 1. What the project does

Turns a Figma dashboard design into a Vista `page.json` (a 12 x 12 grid of tiles holding chart and text widgets).

```
Figma frame
   |  Figma plugin: extracts the node tree
   |  or: a pasted Figma link -> Figma REST API -> converted to the plugin's JSON (backend/figma_rest.py)
   v
Supabase  (table: designs)
   |
   v
FastAPI backend (backend/main.py)
   |-- normalizer.py   raw tree -> normalized tree
   |-- regroup.py      regroup flat frames into cards
   |-- classifier      labels each component   <-- the part that is changing
   |       jev    (original, calls the Jev model through TypeSafe AI)
   |       ml     (new: rule-based extractor + trained model)
   |       labels (new: stored, human/Claude-made labels)
   '-- generator/      components + raw tree -> Vista page.json + review report
```

The new approach replaces "ask Jev about every node" with:

1. A **rule-based extractor** finds the important components of a design and measures them.
2. **Claude labels** the extracted components from screenshots (KPI card, table, chart ...). Labels go into a CSV.
3. **An ML model is trained** on that CSV.
4. For a new design: extractor -> trained model -> labels -> the rest of the pipeline (generator).
   Once the model is good, the Jev path is removed.

---

## 2. Repository layout

```
figma2code/
|-- README.md                 Original project docs, plus a new "ML classifier" section
|-- PROJECT_OVERVIEW.md       This file
|-- .gitignore
|-- backend/
|   |-- main.py               FastAPI app, all HTTP endpoints
|   |-- normalizer.py         Raw Figma JSON -> normalized tree (buckets, texts bubbled up)
|   |-- regroup.py            Flat-frame regroup (runs before classify and generate)
|   |-- classifier.py         Jev integration + top-down split into components
|   |-- layout_capture.py     NEW: attach_layout (moved out of classifier.py)
|   |-- classify_cache.py     On-disk cache of Jev results (Jev backend only)
|   |-- generator/            Components -> Vista page.json (grid, widgets, charts, validation, package)
|   |-- ml/                   NEW: rule-based extractor + ML classifier (section 4)
|   |-- static/dashboard.html Backend Manager UI served at GET /
|   |-- fixtures/             Small synthetic designs used by tests
|   |-- test_*.py             pytest suites (test_ml.py is new)
|   '-- requirements.txt
|-- frontend/                 React + TypeScript + Vite app, served at /app once built
'-- figma-plugin/             Figma plugin copy that saves to Supabase (edited, see section 6)
```

Other plugin copies exist outside the repo (not part of it): `Documents/figma_newml/plugin`
("Figma to Vista Extractor") and `Desktop/figma/figma-plugin/` (old, points at a dead project).

---

## 3. Data in Supabase

Table `designs` in the backend's project (host from `figma2code/.env`):

| Column | Meaning |
|---|---|
| `id` | design id (uuid) |
| `name`, `figma_node_id` | frame name and Figma node id |
| `file_name`, `page_name`, `extracted_at` | where it came from |
| `raw_json` | the Figma tree, as `{document, styles, components, schemaVersion, ...}` |
| `created_at` | |

Older rows and this backend's `POST /designs` use a column called `design_json` instead.
The backend now accepts either (section 5).

---

## 4. The new `backend/ml/` package

| File | Role |
|---|---|
| `taxonomy.py` | `LABELS` (the same 18 as the Jev classifier) and `STRUCTURES` (`single_widget`, `layout_container`, `widget_part`) |
| `extractor.py` | The rule-based extractor: picks important components and computes about 120 features each |
| `overlay.py` | Draws tagged boxes (c01, c02 ...) on a screenshot (or a schematic) so components can be labelled by eye |
| `dataset.py` | CLI and functions: `extract`, `merge`, `status`; builds `ml/data/dataset.csv` |
| `train.py` | Random forests for `label` and `structure`; cross-validation grouped by design; saves the model |
| `predict.py` | Per-component predictions from the trained model |
| `pipeline.py` | `classify_design_ml` and `classify_design_from_labels`: the same `{widgets, parts, skeleton}` result the generator reads |

### Extractor rules (constants at the top of `extractor.py`)

A node is an important component if it is:
- a visible FRAME, GROUP, COMPONENT, INSTANCE or SECTION (or a large image-filled shape);
- larger than an icon: longest side over 64 px, shortest at least 24 px (image shapes: long side at least 96 px);
- not empty: it holds text, shapes, a large vector or an image.

Further rules:
- A node with the same box as its parent (IoU 0.9 or more) is a pass-through wrapper. It is skipped and its children are looked at.
- A list, menu or table (3 or more similar, stacked, wide rows, each at most 64 px tall) is one component; its rows are not extracted separately. KPI cards are taller, so they stay separate.
- Up to 6 levels deep and 400 components per design.
- A flat frame is regrouped first (`regroup.py`), and a `{document: ...}` wrapper is unwrapped (`root_of()`).

### Features (about 120 per component)

Geometry relative to the page; fill, stroke, shadow; child counts; text statistics (numbers, currency,
percent, trend, "ago", dates, weekdays/months, status words, fonts); text layout (rows, columns, header row,
tick column, label row); shape counts (rectangles, ellipses, arcs, lines, big and small vectors, images,
legend markers, buttons, icons); bars and progress pairs; repeated sibling rows; and 0/1 layer-name hints
(`name_*`, dropped with `--no-names`).

### One extractor for labelling and prediction

`EXTRACTOR_VERSION` in `extractor.py` is stamped on every candidate row, dataset row and trained model. Bump it when a
rule, threshold or feature changes. `merge` skips stale candidate files (re-run `extract`; labels stay valid),
`train` refuses a mixed dataset, and prediction refuses a model from another version (API `409`).

### Labelling convention

`ml/data/labels/<design_id>.csv` with columns `node_id,label,structure,notes`.
`label` is required for a `single_widget`; a `layout_container` or `widget_part` may leave it blank.

### Commands (run from `backend/`)

```bash
python -m ml.dataset extract design.json --design-id d01 --screenshot d01.png   # or --supabase <id>
python -m ml.dataset status          # label counts; reports unlabelled and unknown rows
python -m ml.dataset merge           # -> ml/data/dataset.csv
python -m ml.train                   # cross-validated by design, then final fit (--no-names to ignore layer names)
python -m ml.predict new_design.json --csv out.csv
```

Outputs: `ml/data/candidates/`, `ml/data/overlays/`, `ml/data/labels/`, `ml/data/dataset.csv`, `ml/models/component_clf.joblib`.

### Classifier backends

Jev's split decides which nodes are components, before and after training. Only the labels change source.

| Backend | Components from | Labels from | Status |
|---|---|---|---|
| `auto` (default) | Jev | trained model once one exists, Jev before | the normal setting |
| `jev` | Jev | Jev | before training |
| `jev_ml` | Jev | trained model | after training |
| `ml` | rule-based extractor | trained model | comparison |
| `labels` | rule-based extractor | `ml/data/labels/<design_id>.csv` | rule-extracted designs labelled by hand |

Labels and how each maps to the company's regions and Vista widget types: see "Labels and the company's widget types" in `README.md`.

Chosen by `CLASSIFIER_BACKEND` in `.env`, or per request with `?classifier=`.
Jev's answer is cached; the model labels Jev's components on every call, so a retrain needs no new Jev call.
`ml` and `labels` are not cached. No trained model gives a `503` with the command to run.
Training data: `python -m ml.dataset extract --supabase <id> --design-id <id> --jev`, then `prefill <id>` copies
Jev's labels into the label file for checking.

---

## 5. Backend and UI changes

### API (`backend/main.py`)

| Change | Why |
|---|---|
| `_with_design_json(row)`, used by `normalize` and `_fetch_design_row` | Rows store the tree in `raw_json`; this stopped `500 'design_json'` on normalize, classify, generate |
| `POST /extract` (body: `design_json`, optional `name`) | Run the extractor on pasted JSON, no Supabase needed |
| `POST /designs/{id}/extract` | Run the extractor on a saved design. `?features=true` returns all features |
| `?classifier=auto\|jev\|jev_ml\|ml\|labels` on `/classify` and `/generate` | Choose where components and labels come from |
| `GET /health?deep=true` adds `classifier_backend` and `ml_model` | `ml_model` is null until trained |

### Other files

| File | Change |
|---|---|
| `backend/layout_capture.py` (new) | `attach_layout` and `_index_raw` moved out of `classifier.py` so the ML path does not need the Jev SDK. `classifier.py` imports them back; behaviour is unchanged |
| `backend/static/dashboard.html` | New **Extract** button per design row, and an `/extract` button in the "Design Operations by ID" section |
| `frontend/src/format.ts`, `types.ts` | Show "ML model ran" and "stored labels used"; types for the new health fields |
| `backend/requirements.txt` | Added numpy, scikit-learn, pandas, Pillow, joblib |
| `.gitignore` | Ignores `backend/ml/data/overlays/` and `backend/ml/models/` |
| `README.md` | New "ML classifier", "Trying the extractor alone" and "Using it in the pipeline" sections |
| `backend/test_ml.py` (new) | Extractor selection and features, dataset merge, train and predict, pipeline resolver, wrapped-document handling, row-list rule, new endpoints |
| `backend/test_api.py` | Two exact-match health-check tests updated for the two new fields |

Test status at the last full run: 350 passed, 3 skipped (run with a stub for `typesafe_sdk`, which is not installed locally).

---

## 6. Figma plugin change

File: `figma-plugin/figma report generator/code.ts` and the compiled `code.js` next to it.

The save request sent the design as `design_json`, but the backend's table has `raw_json`. Supabase answered
`PGRST204: Could not find the 'design_json' column`. The body is now:

```
name, figma_node_id,
file_name:    figma.root.name,
page_name:    figma.currentPage.name,
extracted_at: <ISO time>,
raw_json:     <extracted design>        (was design_json)
```

Close and re-run the plugin in Figma so it loads the new `code.js`. The save is untested in Figma.

### Which plugin copy to run

| Copy | Saves to | Note |
|---|---|---|
| `figma-plugin/figma report generator` (edited) | backend's project, `raw_json` | use this one or the Vista Extractor |
| "Figma to Vista Extractor" (`Documents/figma_newml/plugin`) | backend's project, `raw_json` | already matches the backend |
| `Desktop/figma/figma-plugin/...` | dead project | "Failed to fetch" |

---

## 7. Problems found and how they were resolved

| Symptom | Cause | Resolution |
|---|---|---|
| Normalize: `500 "'design_json'"` | Column is `raw_json` | Backend accepts both |
| Plugin: "Backend connection failed: Failed to fetch" | Old plugin copy pointed at a Supabase host that no longer resolves | Run a plugin copy that points at the backend's project |
| Plugin: `PGRST204 ... 'design_json'` | Plugin sent `design_json` to a table without it | Plugin now sends `raw_json` |
| Extractor ignored real rows | `{document: ...}` wrapper | `root_of()` unwraps it |
| 43 to 63 components per real design | Every menu item and table row was extracted | Row-list rule; "Wons" design 43 -> 24 |

---

## 8. Open items

- **No labelled data and no trained model yet.** The 3 designs saved earlier were gone from the database when last checked. Needed for each design: a Figma link to the frame (the plugin records no file key) or a screenshot.
- **Plugin save is untested in Figma.**
- **Extractor thresholds** (sizes, 0.9 wrapper cut-off, row-list rule) were tuned by eye on 2 real designs.
- **ChartJS-style designs** export only titles and card frames, with no bars or lines, so chart labels will rest on titles and layer names (train with layer names included).
- **Jev stays** after training: it decides which nodes are components, and the model replaces only its labels. `JEV_API_KEY` is still needed for any design without a valid cached Jev result.
- **`.gitignore` no longer ignores `figma-plugin/`** (a change that was not part of this work), so `figma-plugin/*/config.local.ts`, which holds a Supabase key, could be committed. Suggested: ignore `figma-plugin/*/config.local.*`.
- `POST /designs` still writes `design_json`; if the live table has no such column, "Add design" will fail the same way the plugin did.
