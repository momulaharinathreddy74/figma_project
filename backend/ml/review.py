"""Review of a design from the generated page: which components a person must decide, and what happens when all are decided.

    flagged_components(displayed)        the widgets the classifier marks needs_review (class or structure confidence < 0.7)
    review_state(...)                    each flagged component with its decision, progress, and warnings about stale labels
    record_from_labels(...)              the labels a person saved (PUT /designs/{id}/labels) become decisions
    complete_design(...)                 every flagged component decided -> training rows -> the open batch

Only widgets count.  Parts and containers are not asked about: a part's label means nothing to the generator, and a
container's answer is its structure.  The reviewer picks one of the 4 model classes (feedback.collapse.CLASSES); a fine
label saved from the full label editor is collapsed first.  Nothing here calls Jev or Figma: the caller passes the stored results.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from feedback.collapse import CLASSES
from ml import batch_data, batches


class ReviewError(ValueError):
    """The review cannot be completed as it stands."""


def flagged_components(displayed: dict) -> List[dict]:
    """The widgets of the displayed classification that need a person: what the pipeline answered (`label`, `confidence`), and what
    Jev answered (`jev_label`, `jev_confidence`) when a model relabelled it; else Jev's answer is the label."""
    out = []
    for w in displayed.get("widgets") or []:
        if not w.get("needs_review"):
            continue
        out.append({"node_id": w["id"], "name": w.get("name") or "", "label": w.get("label") or "",
                    "confidence": w.get("confidence"), "jev_label": w.get("jev_label") or w.get("label") or "",
                    "jev_confidence": w.get("jev_confidence") if "jev_confidence" in w else w.get("confidence"),
                    "structure_confidence": w.get("structure_confidence"), "note": w.get("note") or "",
                    "model": "jev_confidence" in w})          # a trained model relabelled it: label is the model's, jev_label Jev's
    return out


def review_state(design_id: str, displayed: dict, jev_result: dict) -> dict:
    """{design_id, flagged: [component + decision + decided], progress {flagged, decided}, complete, stale: [...], batch}.

    A stored decision is reused only if its component still exists and Jev's answer for it is what it was when the person decided.
    Otherwise (the design was classified again) it is listed in `stale` and the component counts as undecided."""
    answers = batch_data.jev_answers(jev_result)
    decisions = batch_data.latest_decisions(design_id)
    stale, items = [], []
    for c in flagged_components(displayed):
        d = decisions.get(c["node_id"])
        decided = False
        if d:
            if d.get("jev_label") in (None, answers.get(c["node_id"], {}).get("label", "")):
                decided = True
            else:
                stale.append({"node_id": c["node_id"], "label": d["label"], "reason": (
                    "Jev's answer changed from %r to %r since you decided: review it again" % (
                        d.get("jev_label"), answers.get(c["node_id"], {}).get("label", "")))})
        items.append({**c, "decision": d["label"] if decided else None, "decided": decided})
    for nid, d in decisions.items():
        if nid not in answers:
            stale.append({"node_id": nid, "label": d["label"], "reason": "no longer a component of this design (it was classified again)"})
    n_decided = sum(i["decided"] for i in items)
    batch = batches.batch_of(design_id)
    rows = batch_data.design_rows(batch["id"], design_id) if batch and batch.get("format") == "clean" else []
    if rows and {r["node_id"] for r in rows} != set(answers):
        stale.append({"node_id": "", "label": "", "reason": (
            "the training rows were made from an earlier classification (%d rows, %d components now): finish the review to rebuild them"
            % (len(rows), len(answers)))})
    return {"design_id": design_id, "flagged": items, "progress": {"flagged": len(items), "decided": n_decided},
            "complete": n_decided == len(items), "stale": stale,
            "batch": {"id": batch["id"], "status": batch["status"], "n_rows": len(rows)} if rows else None}


def record_from_labels(design_id: str, displayed: dict, jev_result: dict, items: List[dict]) -> int:
    """The labels a person saved become decisions: for every flagged component, and for any other component whose label they
    changed from Jev's.  A fine label is collapsed to the 4 classes.  Unchanged, unflagged rows are not decisions."""
    answers = batch_data.jev_answers(jev_result)
    flagged = {c["node_id"] for c in flagged_components(displayed)}
    take = []
    for it in items:
        nid = str(it.get("node_id") or "")
        label = batch_data.collapse_safe(str(it.get("label") or "").strip())
        if nid not in answers or not label:
            continue
        jev_label = answers[nid]["label"]
        if nid in flagged or label != batch_data.collapse_safe(jev_label):
            take.append({"node_id": nid, "label": label, "jev_label": jev_label})
    return batch_data.record_decisions(design_id, take, "labels")


def record_choice(design_id: str, jev_result: dict, node_id: str, label: str, source: str = "tile") -> None:
    """One 4-class decision (from the tile)."""
    if label not in CLASSES:
        raise ReviewError("%r is not one of %s" % (label, ", ".join(CLASSES)))
    answers = batch_data.jev_answers(jev_result)
    if node_id not in answers:
        raise ReviewError("node %r is not a component of this design" % node_id)
    batch_data.record_decisions(design_id, [{"node_id": node_id, "label": label, "jev_label": answers[node_id]["label"]}], source)


def complete_design(design_id: str, name: str, raw: dict, displayed: dict, jev_result: dict, readd: bool = False) -> dict:
    """If every flagged component is decided, store the design as training rows and put it in the open batch (or, if it is in a
    batch that was not trained yet, replace its rows there).  -> {"status": "added" | "updated" | "skipped", "reason", "batch_id",
    "n_rows", "batch_closed"}.  "skipped" says why (still undecided, already trained on, removed from a batch, part of the old data)."""
    st = review_state(design_id, displayed, jev_result)
    if not st["complete"]:
        p = st["progress"]
        return {"status": "skipped", "reason": "%d of %d flagged components are decided" % (p["decided"], p["flagged"]),
                "batch_id": None, "n_rows": 0, "batch_closed": False}
    stale_nodes = {s["node_id"] for s in st["stale"]}
    decisions = {nid: d for nid, d in batch_data.latest_decisions(design_id).items() if nid not in stale_nodes}
    rows = batch_data.build_rows(design_id, name, raw, jev_result, decisions)
    if not rows:
        return {"status": "skipped", "reason": "no components could be measured in this design", "batch_id": None, "n_rows": 0,
                "batch_closed": False}
    have = batches.batch_of(design_id)
    try:
        if have is not None:
            if have["status"] == "trained":
                return {"status": "skipped", "reason": "batch %d was already trained on: its rows are read-only" % have["id"],
                        "batch_id": have["id"], "n_rows": 0, "batch_closed": False}
            if have.get("format") != "clean":
                return {"status": "skipped", "reason": "batch %d is a legacy batch without training-row files" % have["id"],
                        "batch_id": have["id"], "n_rows": 0, "batch_closed": False}
            n = batch_data.upsert_design(have["id"], design_id, rows)
            return {"status": "updated", "reason": "", "batch_id": have["id"], "n_rows": len(rows), "batch_closed": have["status"] == "closed",
                    "file_rows": n}
        why = batches.excluded_reason(design_id)
        if why is not None and not readd:
            return {"status": "skipped", "reason": "it was removed from a batch (%s): use Add back on the Batches screen" % (why or "no reason given"),
                    "batch_id": None, "n_rows": 0, "batch_closed": False}
        n = {}
        b = batches.add_design(design_id, clean=True, on_add=lambda nb: n.update(file_rows=batch_data.upsert_design(nb["id"], design_id, rows)))
        return {"status": "added", "reason": "", "batch_id": b["id"], "n_rows": len(rows), "batch_closed": b["status"] != "open", **n}
    except (batches.BatchError, batch_data.BatchDataError) as e:
        return {"status": "skipped", "reason": str(e), "batch_id": None, "n_rows": 0, "batch_closed": False}
