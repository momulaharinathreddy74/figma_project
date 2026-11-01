"""Turn a reviewer's decision into training rows.

The features come from running the extractor on the FULL design (never on a component alone) and taking that node's
row.  The label is the reviewer's fine label collapsed to the 4 classes; the structure is the pipeline's own answer
(the reviewer is not asked).  When the reviewer says a frame is a table, everything inside it is a part of that table:
structure widget_part, label other."""
import re
from typing import Callable, Dict, List

from feedback.collapse import collapse
from ml.extractor import EXTRACTOR_VERSION, extract_candidates


class RowError(ValueError):
    """The decision cannot be turned into rows (stale queue item, node gone, unknown label)."""


def norm_name(n: str) -> str:
    return re.sub(r"\s*[–-]\s*Alternate\s*$", "", str(n)).strip()          # near-copies share a group (clean_dataset.py)


def family(n: str) -> str:
    n = str(n)
    return "Dashboard" if n.startswith("Dashboard") else "Health" if n.startswith("Health") else "Design"


def _descendants(rows: List[dict], node_id: str) -> List[dict]:
    kids: Dict[str, List[dict]] = {}
    for r in rows:
        kids.setdefault(str(r["parent_node_id"]), []).append(r)
    out, stack = [], [node_id]
    while stack:
        for k in kids.get(stack.pop(), []):
            out.append(k)
            stack.append(str(k["node_id"]))
    return out


def build_rows(raw: dict, item: dict, fine_label: str, reviewer: str, reviewed_at: str) -> List[dict]:
    """The reviewed component's row, plus (for a table) one row per node inside it."""
    try:
        label = collapse(fine_label)
    except ValueError as e:
        raise RowError(str(e))
    if item.get("extractor_version") != EXTRACTOR_VERSION:
        raise RowError("queued with extractor version %r, the extractor is now %r: queue the design again"
                       % (item.get("extractor_version"), EXTRACTOR_VERSION))
    rows = extract_candidates(raw, item["design_id"], item.get("design_name") or "")
    target = next((r for r in rows if str(r["node_id"]) == str(item["node_id"])), None)
    if target is None:
        raise RowError("node %s is not in the design any more" % item["node_id"])
    common = {"group": norm_name(target["design_name"]), "family": family(target["design_name"]),
              "label_source": "human", "reviewer": reviewer, "reviewed_at": reviewed_at,
              "label_original": item["model_label"], "label_original_conf": item["model_conf"],
              "structure_original": item["structure"], "structure_original_conf": item["structure_conf"],
              "queue_reason": item.get("reason", "")}
    structure = "single_widget" if label == "table" else item["structure"]
    out = [{**target, **common, "label": label, "label_fine": fine_label, "structure": structure, "derived_from": ""}]
    if label == "table":
        out += [{**r, **common, "label": "other", "label_fine": "", "structure": "widget_part",
                 "derived_from": str(item["node_id"])} for r in _descendants(rows, str(item["node_id"]))]
    return out
