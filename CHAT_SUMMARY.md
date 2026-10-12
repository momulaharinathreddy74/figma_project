# figma2code: summary of the working session

A structured summary of the whole conversation, in the order it happened. It is **not a word-for-word transcript**: it keeps what was asked, what was built, what was measured and what was decided. Numbers are from the runs described; **nothing here has been committed to git.**

---

## 1. Goal

Turn Figma dashboard designs into a Vista `page.json` for Evernorth. The target is KPI cards, charts and tables, in healthcare designs.

- A design reaches **Supabase** through the **Figma plugin**, or (added in this session) by **pasting a Figma link**, imported through the **Figma REST API**.
- The **backend** normalizes it, finds the components and labels them, then a **generator** builds `page.json`.
- Originally **Jev** (an LLM service) did the finding and labelling. The aim was to train a model of our own to replace Jev's labelling, and eventually Jev itself.

Working rules you set along the way:
- "Do not change code until I say."
- "Only each step at once, do not build all at once."
- Stop and report after each step so you can check.

---

## 2. Timeline

### Phase 1: Extractor fixes (versions 1 to 5)

Starting point: a rule-based extractor (`backend/ml/extractor.py`) that picks candidate components and measures 123 numeric features each.

- Pulled the raw JSON of the saved designs from Supabase and wrote `ml/lint_extract.py` for before/after counts.
- Fixes: clip everything to the page frame and clipping parents (removes hidden sidebar items); a column-built table is one component; wrapper overlap 0.9 to 0.6 with guards; a small KPI card keeps its mini chart; badges, thin progress bars, avatars and label+value lines count; icon-font glyphs are icons.
- Result across the designs then saved: 1323 components down to 517, off-frame 189 to 0, near-duplicate nests 145 to 14.
- Fix 2 (rotated groups) could not be reproduced: the stored JSON has no rotation data.

### Phase 2: Extractor v6, recall check, Figma-agent prompt

- v6: an avatar nested in small frames is found; masks and boolean operations clip like frames.
- New `ml/recall_check.py` compares output with hand-measured truth boxes. 19 empty truth files were created in `ml/data/truth/` and are **still empty**.
- Wrote a master prompt and a 12-page template list for Figma agents to create healthcare dashboards (dark, mobile, image charts, flat export and so on).

### Phase 3: Jev picks components, the model labels them

- Built `rows_for_nodes` (measures any node Jev picks), `relabel_jev_result` (swaps Jev's labels for the model's), `ml.dataset extract --jev` and `prefill`, and backends `auto` (default), `jev`, `jev_ml`, `ml`, `labels`.
- Only Jev's answer is cached, so a retrain needs no new Jev calls.

### Phase 4: New labels, mapping table, splitting fix

- Added labels `filter_bar`, `search_bar`, `pagination`, `badge` to Jev's list and the taxonomy; the first three are page chrome. `CLASSIFIER_VERSION` became 2.
- Saved the label to company region to Vista widget table in `README.md`.
- Examined how Jev classifies from 8 saved results (75 widgets): KPI cards are reliable (mean confidence 0.94); charts, strips and ranked lists are weak; a confident mistake existed ("Filter Section" labelled `table` at 0.99).
- **Splitting fix:** a node covering at least half the page is never kept whole as chrome, and a page-sized area holding several large frames is always looked into. `CLASSIFIER_VERSION` became 3. The first two designs went from 2 and 4 rows to 16 and 14.

### Phase 5: The pipeline, one step at a time

1. Plugin exports raw JSON, normalized (about 8 times smaller; over the normalizer's 32 KB warning size).
2. Jev finds and classifies the components.
3. Rule-based code turns each component into numbers, written to CSV.
4. Random forest trained on the CSV.
5. Stop at a trained model.

- All 72 designs went through Jev: **1,254 rows** in `ml/data/dataset.csv`, every label Jev's unchecked guess (`notes` says `jev <confidence>`).
- Fixed a test that leaked a file into `ml/data/jev/`.

### Phase 6: Training in Colab

- Colab scripts load the CSV, train two random forests (label and structure), save `component_clf.joblib`, and reload it.
- You produced a cleaned dataset, `dataset_clean_v3.csv`: 4 classes (`kpi_card`, `chart`, `table`, `other`) plus extra columns that must not be features (`label_jev`, `jev_conf`, `review_flags`, `dup_features`, `group`, `family`).
- Scores with a whole kit held out: label accuracy 0.874, macro-F1 0.847; structure accuracy 0.621. These measure agreement with cleaned Jev labels, not truth.

### Phase 7: Installing the model

- Installed your Colab model at `backend/ml/models/component_clf.joblib` (git-ignored). Same extractor version (6) and 123 features; trained under scikit-learn 1.6.1, it reproduces all its own labels under 1.9.1.
- Added the generic `chart` label and `merge_label`, so the 4-class model **combines with** Jev's finer labels instead of replacing them (otherwise headers, sidebars and chart types would break the generator). Added `conftest.py` so tests do not depend on an installed model.
- Fixed a regression (model-rejected table rows became image placeholders): a leaf the model calls `other` becomes a part, and a container whose children are rejected collapses back into one widget.
- On 72 designs with and without the model: all pages valid, `table` widgets 188 to 69, image placeholders 38 to 38, tiles 603 to 722.

### Phase 8: The model-driven walk and the extractor's candidates

- New `ml/walk.py`: extractor candidates, then model, then a top-down walk, giving final KPI cards, charts and tables. `python -m ml.walk evaluate` holds out a whole kit and trains a temporary model without it.
- First result on unseen kits: KPI 62%, chart 66%, table 77%. About half of the misses were the extractor not producing Jev's component.
- Root cause: my column-table rule took a row of KPI or chart cards for a table of columns. Fix: a column's body rows must have equal height. No feature value changes for any of Jev's 1,224 components, so the extractor version stayed 6 and the model stays valid.
- Extractor candidates against Jev's components (same box): KPI 79% to 93%, chart 80% to 99%, table 96% to 97%. Against the designers' layer names the extractor finds 100% of KPI cards and charts and 96% of tables.
- Walk on unseen kits after the fix: KPI 74%, chart 85%, table 77%.

### Phase 9: Architecture overview

Two diagrams (runtime flow, training loop) and a module-by-module explanation.

### Phase 10: When is Jev used, and could it be skipped?

- **Jev is called only** when a design has no valid saved result (new or edited design, `?reclassify=true`, or a classifier version change), with the `auto`, `jev` or `jev_ml` backends. The model did not reduce the calls; the cache does.
- **After training Jev still** decides which parts are components and supplies finer labels (header, sidebar, chart type). The model overrides the main-class labels.
- **Confidence gate** (skip Jev when the model is sure): not usable, AUC 0.58 to 0.61. **Similarity-to-training gate**: not usable, AUC 0.45 to 0.50.
- **Independent check against designer layer names** (42 "Design NN" files): Jev alone finds KPI 99%, chart 85%, table 59%; with the model, table 82%. Remaining table misses: Jev calling a table `calendar`, and containers whose rows Jev labelled `activity_feed`, `task_list`, `ranked_list` or `header` (finer labels the 4-class model cannot reject).
- Practical advice given for limiting Jev: do not bump the classifier version, avoid re-saving designs, avoid `?reclassify=true`, add designs in batches; next small code steps would be idempotent saves and a Jev call counter.

### Phase 11: The "Test 04 – Utilisation" table (you shared two screenshots)

- The generated page was right except for the table "Utilisation by service", which came out as about seven tiles. Cause: Jev opened the table container (unsure structure answer), labelled the rows `ranked_list`/`table`; the model correctly says "other" for every row but cannot overrule `ranked_list`, so five rows stayed widgets and the container stayed open.
- **Proposed fix (tested in a scratch copy, not applied):** if the model calls a container a `table` and none of its widget children is a KPI card, chart or table in the model's view, it is one table widget. On 78 cached designs it changed only 5 (Design 42, 47, 49, Test 10, Test 04), each replacing shredded pieces with one table; Test 04 became exactly the 9 widgets the Figma design shows.

### Phase 12: Import from a Figma link (Figma REST API)

You asked to select a design by pasting its URL, keep the plugin as well, and make the REST extraction the same as the plugin's. Treated as the go-ahead for this feature only (the table fix above stays unapplied).

- **New backend package `backend/figma_rest/`** (with its own tests and README): `url.py` (link to file key and node id), `client.py` (REST calls, error mapping), `convert.py` (REST node to **exactly the plugin's JSON**), `importer.py` (link to the row the plugin saves), `compare.py` (node-by-node diff), `cli.py` (`python -m figma_rest frames|compare <link>`).
- **Endpoints in `main.py`:** `GET /figma/status`, `POST /figma/frames` (a file's frames), `POST /figma/import` (fetch, convert, save to Supabase with the plugin's columns: `name`, `figma_node_id`, `file_name`, `page_name`, `extracted_at`, `raw_json`). Identical content already saved adds no new row. A bad link is reported before a missing token.
- **Front end (`frontend/src/figma/`)** on the Add design screen ("From Figma link" or "Paste JSON") and **the Backend Manager page at `http://127.0.0.1:8000/`** (new card 3, "Import from Figma Link"; old cards renumbered 4 and 5). Both list a file's frames when the link names none.
- **Token:** `FIGMA_TOKEN` in `.env` (personal access token, scope File content: read). The token was pasted into the chat several times; it should be **rotated**. I never used or stored a token that was pasted in chat; the working token was added to `.env` by you.
- **Verification, in order of strength:**
  1. 72 saved plugin designs (22,184 nodes) rewritten the REST way and converted back: no node or key lost; identical normalizer output and all 134 extractor columns.
  2. Checked against Figma's published REST API types (`figma/rest-api-spec`). This found two real bugs, both fixed: a corner radius that would have been dropped when REST sends `cornerRadius` and `rectangleCornerRadii` together, and the font style name (REST has `fontStyle`).
  3. **Live, with the real token:** all 30 frames saved from one file (7,641 nodes) re-fetched through REST and compared with the plugin copies by node id: 0 nodes missing or extra, no key differences, identical normalizer output and extractor rows for 30 of 30. Two small default differences found by live data were fixed (a shadow's `spread` and `boundVariables`; each gradient stop's `boundVariables`).
  4. **`page.json` parity:** with Jev's saved results and the trained model applied to both versions, the generated `page.json` is identical for all 30 frames (353 widgets), so the steps after extraction are the same.
- **What differs, because REST does not send it:** the plugin's `fontName.variationSettings` (variable-font axes; 2,495 text nodes) and a letter-spacing set in Figma's "raw" unit (10 nodes in 4 frames, imported as 0%). Neither is read by the pipeline.
- **Not tested live:** groups, boolean shapes, masks, rotated shapes, images and very deep nesting (your files have few); covered by unit tests following Figma's types.
- **UI checks:** type-check, 64 front-end tests and a production build pass; the dashboard flow (link, frame list, import) was clicked through in a browser against a stand-in database, so nothing was written to your real Supabase.

---

## 3. Current state

- **Backend tests:** 432 pass, 3 skipped. **Front-end tests:** 64 pass; type-check clean.
- **Pages:** all 72 saved designs generate valid pages with and without the model.
- **Default backend:** `auto` (Jev's components; the trained model's labels once a model file exists).
- **Training data:** `ml/data/dataset.csv` (1,254 rows) and your `dataset_clean_v3.csv`.
- **Nothing is committed to git.** `backend/ml/` and the new `backend/figma_rest/` and `frontend/src/figma/` are untracked.

---

## 4. Files created or changed

| Area | Files |
|---|---|
| Extractor and ML | `backend/ml/extractor.py`, `lint_extract.py` (new), `recall_check.py` (new), `walk.py` (new), `pipeline.py`, `dataset.py`, `taxonomy.py` |
| Classifier and generator | `backend/classifier.py`, `main.py`, `generator/mapping.py`, `generator/build_page.py` |
| Figma REST import | `backend/figma_rest/` (new package, with `tests/` and `README.md`), `backend/main.py` (3 endpoints), `backend/static/dashboard.html` (new card 3), `frontend/src/figma/` (new: `figmaUrl.ts` and test, `useFigmaImport.ts`, `FigmaLinkForm.tsx`), `frontend/src/api.ts`, `types.ts`, `App.tsx`, `components/AddDesignScreen.tsx` |
| Tests | `backend/test_ml.py`, `test_classifier.py`, `test_generator.py`, `conftest.py` (new), `figma_rest/tests/*` (new) |
| Docs | `README.md`, `PROJECT_OVERVIEW.md`, `backend/figma_rest/README.md`, this file |
| Data and model (git-ignored where noted) | `ml/data/` (candidates, jev, labels, overlays, truth, datasets), `ml/models/component_clf.joblib` (ignored) |

---

## 5. Useful commands (run from `backend/`)

```bash
python -m pytest -q                                   # all backend tests
python -m pytest figma_rest -q                        # the Figma REST package only
python -m ml.lint_extract RAW_DIR --compare snap.json # extractor defects before/after
python -m ml.dataset extract --supabase ID --design-id ID --jev   # Jev picks components, rows to CSV
python -m ml.dataset prefill ID                       # copy Jev's labels in (unchecked)
python -m ml.dataset merge                            # build dataset.csv
python -m ml.walk --supabase ID                       # the model-driven walk on one design
python -m ml.walk evaluate                            # held-out-kit test of the walk
python -m figma_rest frames "<figma link>"            # list a file's frames (needs FIGMA_TOKEN)
python -m figma_rest compare "<figma link>"           # live REST import vs the plugin-saved copy

cd ../frontend && npx tsc --noEmit && npx vitest run  # front end checks
```

---

## 6. Open decisions and next steps

1. **Rotate the Figma token** (it has been in the chat). Put a fresh one in `.env`.
2. **Try the full Add design flow against the real Supabase** (it adds a row, and classifying a new design uses Jev credits). If the frame was already saved with the plugin you will get a second copy, because the JSON differs slightly in the font fields.
3. **Table fix from Phase 11** (proposed, tested in scratch, not applied), plus letting the model overrule a `calendar` label.
4. **`POST /designs` bug:** it writes a `design_json` column the live table does not have (it has `raw_json`), so the dashboard's card 4 and the front end's "Paste JSON" cannot save. A one-line fix, not made.
5. **Figma rate limit:** the client reports a 429 clearly but does not retry; fine for one frame at a time, a bulk import would need a pause between frames.
6. **`ranked_list`:** the cleaned data folds it into `other`, but the generator draws it as a bar chart. Your call.
7. **Rings and gauges:** `kpi_card` or `chart`? Still undecided.
8. **Truth boxes:** `ml/data/truth/` is empty and refers to the earlier 19 designs. Hand-measured truth would let the model beat Jev instead of copying it.
9. **Removing Jev:** needs a better model on unseen kits (more varied designs), a source for finer labels, and a trustworthy gate. Neither a confidence nor a similarity gate is safe yet.
10. **Not built:** chart image export from the plugin; Vista widget types `msColumn2d`, `msLine`, `pie2d`, `msCombi2d`.
