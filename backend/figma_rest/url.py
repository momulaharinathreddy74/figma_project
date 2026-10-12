"""A Figma link -> (file key, node id)."""
from __future__ import annotations

import re
import urllib.parse
from typing import Optional, Tuple

from .errors import FigmaError


_PATH = re.compile(r"^/(?:design|file|proto|board|slides|make)/([A-Za-z0-9]+)(?:/|$)")
_BRANCH = re.compile(r"/branch/([A-Za-z0-9]+)(?:/|$)")


def normalize_node_id(s: str) -> str:
    """Figma URLs write a node id as 1234-5678 (an instance child as I1-2%3B3-4); the API wants 1234:5678."""
    return re.sub(r"(\d)-(\d)", r"\1:\2", urllib.parse.unquote(s).strip())


def parse_figma_url(url: str) -> Tuple[str, Optional[str]]:
    """(file key, node id or None) from a figma.com URL (/design/, /file/, /proto/, /board/ ...; a branch URL gives
    the branch's key).  422 when it is not a Figma file URL."""
    try:
        u = urllib.parse.urlparse((url or "").strip())
    except ValueError:
        raise FigmaError("That is not a URL.", 422)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not (host == "figma.com" or host.endswith(".figma.com")):
        raise FigmaError("That is not a Figma URL (expected https://www.figma.com/design/<file key>/...).", 422)
    m = _PATH.match(u.path)
    if not m:
        raise FigmaError("That Figma URL does not point at a file (expected /design/<file key>/...).", 422)
    key = m.group(1)
    b = _BRANCH.search(u.path)
    if b:
        key = b.group(1)
    node = urllib.parse.parse_qs(u.query).get("node-id", [None])[0]
    return key, normalize_node_id(node) if node else None
