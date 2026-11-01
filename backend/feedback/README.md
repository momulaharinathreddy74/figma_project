# Human-in-the-loop feedback loop

The model flags the components it is unsure about, a person labels them, and once enough labels are in the model is
retrained. The new model goes live only if it is not worse than the live one on a fixed held-out set.

```
design -> extractor (WHOLE design) -> model + top-down walk -> review queue
       -> reviewer picks a fine label -> collapse to 4 classes -> row from the whole-design extraction
       -> human_labels.csv (append-only) -> every N new labels: retrain -> gate on held-out designs -> promote or keep
```

## Modules

| File | Job |
|---|---|
| `config.py` | Paths and thresholds. Env overrides below. |
| `collapse.py` | Fine label -> `kpi_card` / `chart` / `table` / `other` (the mapping of `clean_dataset.py`). An unknown label is an error. |
| `components.py` | Top-down walk of the model's answers (container: look inside, single widget: emit, part: skip). `needs_review` when class or structure confidence is below its floor. |
| `queue.py` | Review queue (`ml/data/feedback/review_queue.json`). Flagged components plus a random sample of confident ones. Never queues a component that is waiting or already human-labelled. |
| `rows.py` | Reviewer decision -> training rows. Runs the extractor on the full design and takes that node's row. |
| `store.py` | `human_labels.csv`, append-only. `latest()` keeps the newest row per `(design_id, node_id)`. |
| `trainer.py` | Retrain trigger, held-out evaluation, promote gate, `retrain_log.jsonl`. |

## Rules it follows

- **Label**: the reviewer's fine label, collapsed. The fine label is kept in `label_fine`. The pipeline's own label and
  confidence stay untouched in `label_original`, `label_original_conf`.
- **Structure**: the pipeline's value (`structure_original`) is kept; the reviewer is not asked. Exception: a label of
  `table` means the frame is a whole table, so the frame is `single_widget` and every node inside it gets
  `structure = widget_part`, `label = other` (`derived_from` = the table's node id).
- **Columns recorded**: `label_source = human`, `reviewer`, `reviewed_at`, `queue_reason` (`flagged` / `sample`),
  `group`, `family` (for grouped cross-validation, same rule as `clean_dataset.py`).
- **Append-only**: no row is ever edited or removed. Labelling a component again adds a row; the latest wins.
- **Extractor version**: a queue item, the base data, the human log and the model must all carry the live
  `EXTRACTOR_VERSION`; otherwise queueing/labelling/training is refused with a message.

## Retrain and promote

1. Due when `new human decisions >= FEEDBACK_RETRAIN_AFTER` (default 25). Rows inferred from a table do not count.
2. Training set = `ml/data/dataset_clean_v3.csv` + latest human rows, minus the held-out designs and every design that
   shares a `group` with one of them. Feature list = the live model's, else all non-`name_*` features.
3. Old and new model are scored on the held-out rows: macro-F1 of the class and of the structure.
4. Promoted when neither score is lower than the old one by more than `FEEDBACK_TOLERANCE` (default 0).
   Otherwise the live model stays and the candidate is saved as `component_clf.candidate.joblib`.
5. Every attempt is one JSON line in `ml/data/feedback/retrain_log.jsonl`: row counts, old and new scores, promoted or
   not, and why. A promoted model keeps the old one as `component_clf.prev.joblib`.

**Held-out set.** `ml/data/feedback/heldout.json` as `{"design_ids": [...]}`; if absent, the `holdout` list of
`ml/data/batches.json` is used (read only). **With no held-out set, a new model never replaces a live one**
(it is saved as a candidate and the log says so). The first model, when none is live, is promoted without a comparison.
The live model may have been trained on the held-out designs; this makes the gate stricter, not looser.

## API

| Route | Does |
|---|---|
| `POST /designs/{id}/review-queue` | Extract, predict, queue. Needs a live model with a structure model. |
| `GET /review-queue?design_id=` | Pending items. |
| `POST /review-queue/label` `{item_id, label, reviewer}` | Store the decision; starts a background retrain when due. |
| `GET /feedback/status` | Counts, threshold, running flag, last log entries, fine label list. |
| `POST /feedback/retrain` | Retrain now, ignoring the threshold (the gate still applies). |

The React panel "Review queue" in the design workspace uses these.

## Config (`backend/.env`, all optional)

`FEEDBACK_RETRAIN_AFTER=25`, `FEEDBACK_SAMPLE_FRAC=0.15`, `FEEDBACK_LABEL_MIN=0.60`, `FEEDBACK_STRUCT_MIN=0.60`,
`FEEDBACK_TOLERANCE=0.0`, `FEEDBACK_SEED=0`.

## Tests

`python -m pytest test_feedback.py` (the endpoint test needs `typesafe_sdk` installed).
