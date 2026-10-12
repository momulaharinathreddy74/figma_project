"""Talking to api.figma.com: the token, the requests, and reading a file's pages and frames."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Optional

from .errors import FigmaError

API = "https://api.figma.com/v1"
TIMEOUT_S = 60


def token_from_env() -> Optional[str]:
    return os.getenv("FIGMA_TOKEN") or os.getenv("FIGMA_ACCESS_TOKEN") or None


def _get(path: str, token: str, params: Optional[dict] = None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"X-Figma-Token": token, "Accept": "application/json",
                                               "User-Agent": "figma2code"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8")).get("err") or ""
        except Exception:
            detail = ""
        if e.code == 403:
            raise FigmaError("Figma refused the token: it is invalid or expired, or it has no access to this file."
                             + (" (%s)" % detail if detail else ""), 403)
        if e.code == 404:
            raise FigmaError("Figma could not find that file or node. Check the URL and that the token's account "
                             "can open the file.", 404)
        if e.code == 429:
            raise FigmaError("Figma's rate limit was hit. Try again in %s seconds." % (e.headers.get("Retry-After") or "a few"), 429)
        raise FigmaError("Figma answered %s%s." % (e.code, " (%s)" % detail if detail else ""), 502)
    except urllib.error.URLError as e:
        raise FigmaError("Couldn't reach Figma: %s" % getattr(e, "reason", e), 502)
    except (ValueError, TimeoutError) as e:
        raise FigmaError("Figma's answer could not be read: %s" % e, 502)


def fetch_node(file_key: str, node_id: str, token: str) -> dict:
    """{file_name, last_modified, node}: the REST description of one node (its whole subtree)."""
    data = _get("/files/%s/nodes" % urllib.parse.quote(file_key), token, {"ids": node_id})
    entry = (data.get("nodes") or {}).get(node_id)
    if not entry or not entry.get("document"):
        raise FigmaError("Figma has no node %s in this file." % node_id, 404)
    return {"file_name": data.get("name") or "", "last_modified": data.get("lastModified"), "node": entry["document"]}


FRAME_TYPES = {"FRAME", "COMPONENT", "COMPONENT_SET", "SECTION"}


def fetch_pages(file_key: str, token: str) -> dict:
    """{file_name, pages: [{id, name, children: [{id, name, type, absoluteBoundingBox}]}]}: two levels of the file."""
    data = _get("/files/%s" % urllib.parse.quote(file_key), token, {"depth": 2})
    return {"file_name": data.get("name") or "", "pages": (data.get("document") or {}).get("children") or []}


def page_name_of(pages: List[dict], node_id: str) -> str:
    """The page holding a node, when it is a page or one of a page's top-level nodes (two levels are fetched); else ''."""
    for p in pages:
        if p.get("id") == node_id or any(c.get("id") == node_id for c in p.get("children") or []):
            return p.get("name") or ""
    return ""


def list_frames(pages: List[dict]) -> List[dict]:
    """The top-level frames of every page, as {id, name, type, page, width, height}."""
    out = []
    for p in pages:
        for c in p.get("children") or []:
            if c.get("type") in FRAME_TYPES:
                b = c.get("absoluteBoundingBox") or {}
                out.append({"id": c.get("id"), "name": c.get("name") or "", "type": c.get("type"), "page": p.get("name") or "",
                            "width": round(b.get("width") or 0), "height": round(b.get("height") or 0)})
    return out
