"""On-disk cache of classifier results, one file per design: .cache/classify/{id}.json (git-ignored).

An entry is valid only if the design id, a hash of the design JSON, CLASSIFIER_VERSION and (when the caller passes one)
the hash of the label definitions all match; anything else is a miss, so a changed design, a new classifier version or
edited definitions call Jev again.  An entry written before definitions were hashed has no hash: it is stamped with the
current one (migrate / load), without any Jev call.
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


def load(design_id, raw_hash, version, criteria_hash=None):
    """-> (result, status).  status: "hit" | "miss" (no usable file) | "outdated" (hash/version/definitions differ).
    criteria_hash None = do not check the definitions.  An entry with no stored definitions hash is stamped with
    criteria_hash and used."""
    try:
        with open(_path(design_id), encoding="utf-8") as f:
            entry = json.load(f)
    except (OSError, ValueError):
        return None, "miss"
    if (entry.get("design_id") != str(design_id) or entry.get("design_hash") != raw_hash
            or entry.get("version") != version or not isinstance(entry.get("result"), dict)):
        return None, "outdated"
    if criteria_hash is not None:
        stored = entry.get("criteria_hash")
        if stored is None:
            _stamp(design_id, entry, criteria_hash)
        elif stored != criteria_hash:
            return None, "outdated"
    return entry["result"], "hit"


def _write(design_id, entry) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = _path(design_id)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entry, f, default=str)
    os.replace(tmp, path)


def _stamp(design_id, entry, criteria_hash) -> None:
    # keep version near the start of the file (has_current reads only the head): version, criteria_hash, then the rest
    _write(design_id, {"design_id": entry.get("design_id"), "design_hash": entry.get("design_hash"),
                       "version": entry.get("version"), "criteria_hash": criteria_hash,
                       "result": entry.get("result")})


def store(design_id, raw_hash, version, result, criteria_hash=None) -> None:
    _write(design_id, {"design_id": str(design_id), "design_hash": raw_hash, "version": version,
                       "criteria_hash": criteria_hash, "result": result})


def migrate(criteria_hash) -> int:
    """Stamp every entry that has no definitions hash with `criteria_hash`; -> how many were stamped.  No Jev calls."""
    n = 0
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(CACHE_DIR, name), encoding="utf-8") as f:
                entry = json.load(f)
            if isinstance(entry, dict) and entry.get("criteria_hash") is None and isinstance(entry.get("result"), dict):
                _stamp(entry.get("design_id", name[:-5]), entry, criteria_hash)
                n += 1
        except (OSError, ValueError):
            continue
    return n


def has_current(design_id, version, criteria_hash=None) -> bool:
    """True when a cache file exists for this design and was stored with `version`.  Reads only the start of the file
    (the version is written before the result), so a list of designs can ask without parsing every result."""
    try:
        with open(_path(design_id), encoding="utf-8") as f:
            head = f.read(512)
    except OSError:
        return False
    m = re.search(r'"version": "([^"]*)"', head)
    if not m or m.group(1) != str(version):
        return False
    h = re.search(r'"criteria_hash": (null|"([^"]*)")', head)
    return criteria_hash is None or h is None or h.group(2) in (None, criteria_hash)


def remove(design_id) -> bool:
    """Delete the cached result of one design; -> True when a file was there."""
    try:
        os.remove(_path(design_id))
        return True
    except OSError:
        return False
