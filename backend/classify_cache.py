"""On-disk cache of classifier results, one file per design: .cache/classify/{id}.json (git-ignored).

An entry is valid only if the design id, a hash of the design JSON and CLASSIFIER_VERSION all match;
anything else is a miss, so a changed design or a new classifier version calls Jev again.
"""
import hashlib
import json
import os
import re

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "classify")


def design_hash(raw_json) -> str:
    text = json.dumps(raw_json, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _path(design_id) -> str:
    return os.path.join(CACHE_DIR, re.sub(r"[^0-9A-Za-z_-]", "_", str(design_id)) + ".json")


def load(design_id, raw_hash, version):
    """-> (result, status).  status: "hit" | "miss" (no usable file) | "outdated" (hash/version differ)."""
    try:
        with open(_path(design_id), encoding="utf-8") as f:
            entry = json.load(f)
    except (OSError, ValueError):
        return None, "miss"
    if (entry.get("design_id") != str(design_id) or entry.get("design_hash") != raw_hash
            or entry.get("version") != version or not isinstance(entry.get("result"), dict)):
        return None, "outdated"
    return entry["result"], "hit"


def store(design_id, raw_hash, version, result) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = _path(design_id)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"design_id": str(design_id), "design_hash": raw_hash, "version": version, "result": result},
                  f, default=str)
    os.replace(tmp, path)
