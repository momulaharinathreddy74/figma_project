"""The live classification step: extractor -> labeller -> the result the generator reads.

    classify_design_ml(raw)                    labels from the trained model        (the end state)
    classify_design_from_labels(raw, id)       labels from ml/data/labels/<id>.csv  (before the model exists:
                                                the LLM-labelled examples drive the pipeline)

    jev_components(jev_result)                 the nodes the Jev splitter chose, as specs for ml.extractor.rows_for_nodes
    relabel_jev_result(raw, jev_result)        Jev decides WHICH nodes are components, the trained model says WHAT
                                                each one is (the backend used after training)

All return {"widgets", "parts", "skeleton"}, the same shape as classifier.classify_design(), so
generator/ and main.py need no changes beyond choosing the backend.  For the first three the rule-based
extractor decides which components exist; for the Jev path the Jev splitter (classifier.classify_design) does,
and the extractor's feature code only measures the nodes it picked.  Either way the labeller only says what
each one is, so switching from labels to the model changes one argument.

Walking the extracted tree top-down mirrors classifier.classify_design():
  widget_part                          -> a part (kept for the generator, needs review)
  single_widget labelled "other"       -> a part (logo, avatar, photo ...)
  layout_container with >= 2 widget-like children -> a container, recurse into the children
  layout_container otherwise / single_widget      -> one widget, its children are not visited
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional

import copy

from layout_capture import attach_layout
from ml import dataset
from ml.extractor import extract_candidates, root_of, rows_for_nodes
from ml.predict import CONFIDENCE_THRESHOLD, ExtractorMismatch, load_model, predict_rows  # noqa: F401
from ml.train import MODEL_PATH

MIN_WIDGET_CHILDREN = 2        # same rule as classifier.MIN_WIDGET_CHILDREN
ATOMIC_LABELS = {"header", "sidebar_nav", "filter_bar", "search_bar", "pagination"}   # page chrome: one component even if the model calls it a container
ATOMIC_MIN_CONF = 0.5

_model_cache: Dict[str, tuple] = {}


def get_model(path: str = MODEL_PATH) -> dict:
    """The trained model, reloaded when the file changes (a retrain is picked up without a restart)."""
    mtime = os.path.getmtime(path)
    hit = _model_cache.get(path)
    if hit is None or hit[0] != mtime:
        _model_cache[path] = (mtime, load_model(path))
    return _model_cache[path][1]


def model_info(path: str = MODEL_PATH) -> Optional[dict]:
    """{version, trained_at, n_rows, n_designs} of the trained model, or None when there is none."""
    try:
        m = get_model(path)
    except OSError:
        return None
    return {k: m.get(k) for k in ("version", "extractor_version", "trained_at", "n_rows", "n_designs")}


def labels_to_predictions(rows: List[dict], labels: Dict[str, dict]) -> List[Optional[dict]]:
    """Stored labels as model-shaped predictions (confidence 1.0); None where a component has no label yet."""
    out: List[Optional[dict]] = []
    for r in rows:
        lab = labels.get(r["node_id"]) or {}
        label, structure = (lab.get("label") or "").strip(), (lab.get("structure") or "").strip()
        if not label and not structure:
            out.append(None)
            continue
        out.append({"label": label or None, "confidence": 1.0, "probabilities": {label: 1.0} if label else {},
                    "structure": structure or "single_widget", "structure_confidence": 1.0})
    return out


def _widget_like(pred: Optional[dict]) -> bool:
    if not pred:
        return False
    if pred["structure"] == "layout_container":
        return True
    return pred["structure"] == "single_widget" and pred["label"] != "other"


def resolve(rows: List[dict], preds: List[Optional[dict]], root: dict) -> dict:
    """Top-down split of the extracted tree into {"widgets", "parts", "skeleton"} (see the module docstring)."""
    root_id = root.get("id")
    by_id = {r["node_id"]: (r, p) for r, p in zip(rows, preds)}
    kids_of: Dict[str, List[str]] = {}
    for r in rows:
        kids_of.setdefault(r["parent_node_id"], []).append(r["node_id"])
    widgets, parts, skeleton = [], [], []
    skeleton.append({"id": root_id, "name": root.get("name"), "parent_id": None, "depth": -1, "child_index": 0,
                     "role": "root", "label": None, "structure": None, "candidate_children": kids_of.get("", [])})

    def result(r, p, parent_id, role, **extra):
        res = {"id": r["node_id"], "name": r["name"], "label": (p or {}).get("label"),
               "confidence": (p or {}).get("confidence", 0.0), "probabilities": (p or {}).get("probabilities", {}),
               "structure": (p or {}).get("structure"), "structure_confidence": (p or {}).get("structure_confidence"),
               "depth": r["depth"] - 1, "parent_id": parent_id, "role": role, "needs_review": False}
        res.update(extra)
        return res

    def record(r, p, parent_id, index, role, extra=None):
        entry = {"id": r["node_id"], "name": r["name"], "parent_id": parent_id, "depth": r["depth"] - 1,
                 "child_index": index, "role": role, "label": None if role == "container" else (p or {}).get("label"),
                 "structure": (p or {}).get("structure")}
        entry.update(extra or {})
        skeleton.append(entry)

    def visit(nid: str, parent_id: str, index: int) -> None:
        r, p = by_id[nid]
        kids = kids_of.get(nid, [])
        if p is None:                                  # never labelled: keep it as a part, do not guess
            parts.append(result(r, p, parent_id, "part", needs_review=True, note="not labelled"))
            record(r, p, parent_id, index, "part")
            return
        if p["structure"] == "widget_part" or (p["label"] == "other" and p["structure"] == "single_widget"):
            parts.append(result(r, p, parent_id, "part", needs_review=True))
            record(r, p, parent_id, index, "part")
            return
        if p["structure"] == "layout_container" and kids:
            if p["label"] in ATOMIC_LABELS and p["confidence"] >= ATOMIC_MIN_CONF:
                widgets.append(result(r, p, parent_id, "widget", atomic_label="page chrome, treated as one component"))
                record(r, p, parent_id, index, "widget", {"atomic_label": True})
                return
            widget_kids = [k for k in kids if _widget_like(by_id[k][1])]
            if len(widget_kids) >= MIN_WIDGET_CHILDREN:
                record(r, p, parent_id, index, "container", {
                    "commit": "%d/%d children are widgets" % (len(widget_kids), len(kids)), "children": kids})
                for i, k in enumerate(kids):
                    visit(k, nid, i)
                return
            widgets.append(result(r, p, parent_id, "widget", lookahead_rejected=(
                "model said container but only %d/%d children are widgets" % (len(widget_kids), len(kids)))))
            record(r, p, parent_id, index, "widget", {"lookahead_rejected": True})
            return
        widgets.append(result(r, p, parent_id, "widget"))
        record(r, p, parent_id, index, "widget")

    for i, nid in enumerate(kids_of.get("", [])):
        visit(nid, root_id, i)

    for w in widgets:       # only the label confidence decides review once the node is one widget
        w["needs_review"] = bool(w.get("note")) or not w["label"] or w["confidence"] < CONFIDENCE_THRESHOLD
    return {"widgets": widgets, "parts": parts, "skeleton": skeleton}


def _classify(raw: dict, design_id: str, predict) -> dict:
    rows = extract_candidates(raw, design_id)
    result = resolve(rows, predict(rows), root_of(raw))
    attach_layout(result["skeleton"], raw)
    return result


def classify_design_ml(raw: dict, model: Optional[dict] = None, design_id: str = "") -> dict:
    """Extractor -> trained model -> {"widgets", "parts", "skeleton"}."""
    model = model or get_model()
    return _classify(raw, design_id, lambda rows: predict_rows(rows, model))


def classify_design_from_labels(raw: dict, design_id: str) -> dict:
    """Extractor -> stored labels (ml/data/labels/<design_id>.csv) -> {"widgets", "parts", "skeleton"}."""
    labels = dataset.read_labels(design_id)
    return _classify(raw, design_id, lambda rows: labels_to_predictions(rows, labels))


# ---------------------------------------------------------------------------------------------
# Jev decides which nodes are components; the model says what they are
# ---------------------------------------------------------------------------------------------
def jev_components(jev_result: dict, hidden=()) -> List[dict]:
    """Every component the Jev splitter produced (widgets, parts and containers; not the page root) as specs for
    ml.extractor.rows_for_nodes: node id, parent, depth (1 = top level) and the components sharing its parent."""
    skel = [e for e in jev_result.get("skeleton") or [] if e.get("role") != "root"]
    listed = {e["id"] for e in skel}
    for role, key in (("widget", "widgets"), ("part", "parts")):     # a result whose skeleton leaves them out
        skel += [{"id": r["id"], "parent_id": r.get("parent_id"), "depth": r.get("depth") or 0, "role": role}
                 for r in jev_result.get(key) or [] if r["id"] not in listed]
    by_parent: Dict[Optional[str], List[str]] = {}
    for e in skel:
        by_parent.setdefault(e.get("parent_id"), []).append(e["id"])
    root_id = next((e["id"] for e in jev_result.get("skeleton") or [] if e.get("role") == "root"), None)
    return [{"node_id": e["id"], "parent_id": "" if e.get("parent_id") == root_id else e.get("parent_id"),
             "depth": int(e.get("depth") or 0) + 1, "sibling_ids": by_parent.get(e.get("parent_id"), [e["id"]])}
            for e in skel]


def jev_rows(raw: dict, jev_result: dict, design_id: str = "", design_name: str = "") -> List[dict]:
    """Feature rows (see ml.extractor) for the components in a Jev result, in skeleton order; a component that
    cannot be measured (nothing of it is visible in the frame) is left out."""
    return [r for r in rows_for_nodes(raw, jev_components(jev_result), design_id, design_name) if r is not None]


# A model trained on the cleaned dataset only knows four classes.  The generator needs more than that (a chart's
# type, page chrome such as header / sidebar_nav / filter_bar), and only Jev's answer has it, so with such a model
# Jev's finer label survives wherever the model has nothing to say against it (merge_label).
COARSE_LABELS = {"kpi_card", "chart", "table", "other"}
CHART_LABELS = {"bar_chart", "line_chart", "donut_chart", "pie_chart", "combo_chart", "ranked_list"}
# labels the model may reject: a Jev "kpi_card / table / chart" the model calls "other" is not one.  ranked_list and
# kpi_strip are not here: the cleaned dataset folds them into "other", so "other" does not contradict them.
REJECTABLE_LABELS = {"kpi_card", "table", "bar_chart", "line_chart", "donut_chart", "pie_chart", "combo_chart"}


def merge_label(jev_label: Optional[str], model_label: str) -> str:
    """Final label from Jev's label and a four-class model's (kpi_card / chart / table / other).

      model chart     -> Jev's chart type when Jev named one (bar_chart, line_chart, donut_chart ...), else "chart"
      model kpi_card  -> kpi_card;  model table -> table
      model other     -> Jev's label when it is a finer label the model cannot judge (header, sidebar_nav,
                         filter_bar, pagination, ranked_list ...); "other" when Jev said kpi_card, table or a chart
                         type, because the model disagrees with that
    """
    if model_label == "chart":
        return jev_label if jev_label in CHART_LABELS else "chart"
    if model_label == "other":
        return "other" if (jev_label in REJECTABLE_LABELS or not jev_label) else jev_label
    return model_label


def relabel_jev_result(raw: dict, jev_result: dict, model: Optional[dict] = None, design_id: str = "") -> dict:
    """The Jev result with the trained model's labels in place of Jev's.

    Jev's decisions stay: which nodes are components, whether each is one widget, a container or a part (structure),
    the skeleton and its roles.  What changes is the label of every widget and part: label, confidence and
    probabilities come from the model, and Jev's answer is kept as `jev_label` / `jev_confidence`.  A widget the
    model calls "other" (logo, avatar, photo) becomes a part that needs review, as in resolve().  A component the
    model cannot measure because nothing of it is visible keeps its Jev label and is marked for review.
    With a four-class model (COARSE_LABELS) the labels are combined, not replaced: see merge_label.  `label_source`
    says "ml" when the final label is the model's and "jev" when Jev's finer label was kept; `ml_label` is always the
    model's answer.
    The input is not changed (it may be the cached Jev result)."""
    model = model or get_model()
    coarse = set(model["label_model"].classes_) <= COARSE_LABELS
    out = copy.deepcopy(jev_result)
    specs = jev_components(out)
    rows = rows_for_nodes(raw, specs, design_id)
    measurable = {sp["node_id"]: r for sp, r in zip(specs, rows) if r is not None}
    roles = {r["id"]: "widget" for r in out["widgets"]}
    roles.update({r["id"]: "part" for r in out["parts"]})
    roles.update({e["id"]: e.get("role") for e in out["skeleton"]})
    ids = [nid for nid in measurable if roles.get(nid) in ("widget", "part", "container")]
    allpreds = dict(zip(ids, predict_rows([measurable[i] for i in ids], model)))
    preds = {i: p for i, p in allpreds.items() if roles.get(i) in ("widget", "part")}
    cpreds = {i: p for i, p in allpreds.items() if roles.get(i) == "container"}      # only used if a container is demoted

    def relabel(res: dict) -> None:
        p = preds.get(res["id"])
        if p is None:
            res["needs_review"] = True
            res["note"] = "not measurable (nothing of it is visible in the frame): the Jev label is kept"
            res["label_source"] = "jev"
            return
        res["jev_label"], res["jev_confidence"] = res.get("label"), res.get("confidence")
        final = merge_label(res.get("label"), p["label"]) if coarse else p["label"]
        res.update(label=final, ml_label=p["label"], confidence=p["confidence"], probabilities=p["probabilities"],
                   label_source="ml" if final == p["label"] else "jev")
        if final == "chart":
            res["note"] = "chart type unknown: the model says chart, Jev named no chart type"

    for res in out["widgets"] + out["parts"]:
        relabel(res)
    kept = []
    for w in out["widgets"]:
        if w.get("label_source") == "ml" and w["label"] == "other":      # a leaf Jev emitted that the model rejects
            w["role"], w["needs_review"] = "part", True
            out["parts"].append(w)
            roles[w["id"]] = "part"
        else:
            w["needs_review"] = bool(w.get("note")) or not w.get("label") or w["confidence"] < CONFIDENCE_THRESHOLD
            kept.append(w)
    out["widgets"] = kept
    final_label = {w["id"]: w["label"] for w in out["widgets"] + out["parts"]}
    for e in out["skeleton"]:
        if e.get("id") in preds:
            e["jev_label"], e["label"] = e.get("label"), final_label.get(e["id"], preds[e["id"]]["label"])
            e["role"] = roles[e["id"]]
    _reconsider_containers(out, cpreds, coarse)
    return out


def _reconsider_containers(out: dict, cpreds: dict, coarse: bool) -> None:
    """Jev committed a container because at least MIN_WIDGET_CHILDREN of its children were widgets.  After the model
    has relabelled them that may no longer hold (Jev cut a table into rows and the model says each row is "other"):
    the container is then one widget again, as in Jev's own look-ahead, labelled by the model, and the pieces below it
    are dropped instead of becoming parts the generator would draw as image placeholders.  Deepest containers first,
    so the change travels upwards.  A container the model could not measure is left as Jev decided."""
    skeleton = out["skeleton"]
    kids: Dict[Optional[str], List[dict]] = {}
    for e in skeleton:
        if e.get("role") != "root":
            kids.setdefault(e.get("parent_id"), []).append(e)
    gone: set = set()

    def below(cid: str) -> List[str]:
        ids: List[str] = []
        for k in kids.get(cid, []):
            ids.append(k["id"])
            ids.extend(below(k["id"]))
        return ids

    for c in sorted((e for e in skeleton if e.get("role") == "container"), key=lambda e: -(e.get("depth") or 0)):
        direct = kids.get(c["id"], [])
        widget_like = [k for k in direct if k.get("role") in ("widget", "container")]
        p = cpreds.get(c["id"])
        if len(widget_like) >= MIN_WIDGET_CHILDREN or p is None:
            continue
        final = merge_label(c.get("jev_label"), p["label"]) if coarse else p["label"]
        gone.update(below(c["id"]))
        res = {"id": c["id"], "name": c.get("name"), "label": final, "ml_label": p["label"],
               "jev_label": c.get("jev_label"), "jev_confidence": c.get("jev_confidence"), "confidence": p["confidence"],
               "probabilities": p["probabilities"], "structure": c.get("structure") or "layout_container",
               "structure_confidence": None, "depth": c.get("depth"), "parent_id": c.get("parent_id"),
               "label_source": "ml" if final == p["label"] else "jev",
               "lookahead_rejected": "after the model's labels only %d of %d children are widgets" % (len(widget_like), len(direct))}
        if final == "chart":
            res["note"] = "chart type unknown: the model says chart, Jev named no chart type"
        for key in ("commit", "children", "non_candidate_children", "jev_top3"):
            c.pop(key, None)
        c["label"] = final
        c["lookahead_rejected"] = True
        if final == "other":
            res.update(role="part", needs_review=True)
            c["role"] = "part"
            out["parts"].append(res)
        else:
            res.update(role="widget", needs_review=bool(res.get("note")) or p["confidence"] < CONFIDENCE_THRESHOLD)
            c["role"] = "widget"
            out["widgets"].append(res)
    if gone:
        out["widgets"] = [w for w in out["widgets"] if w["id"] not in gone]
        out["parts"] = [w for w in out["parts"] if w["id"] not in gone]
        out["skeleton"] = [e for e in skeleton if e["id"] not in gone]

