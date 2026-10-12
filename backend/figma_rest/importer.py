"""A Figma link -> the row the plugin would have saved."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from .client import fetch_node, fetch_pages, page_name_of
from .convert import count_nodes, to_plugin_json
from .errors import FigmaError
from .url import normalize_node_id, parse_figma_url


def build_record(file_name: str, page_name: str, plugin_json: dict, name: Optional[str] = None) -> dict:
    """The row the plugin inserts (ui.html posts exactly these keys): the design tree goes in `raw_json`."""
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {"name": (name or "").strip() or plugin_json.get("name") or "Figma design", "figma_node_id": plugin_json.get("id"),
            "file_name": file_name, "page_name": page_name, "extracted_at": now, "raw_json": plugin_json}


def import_from_url(url: str, token: str, node_id: Optional[str] = None, name: Optional[str] = None) -> dict:
    """Fetch the frame a URL names (or `node_id`), convert it, and return {record, source}; nothing is saved here."""
    key, url_node = parse_figma_url(url)
    node_id = normalize_node_id(node_id) if node_id else url_node
    if not node_id:
        raise FigmaError("This URL names no frame. Pick one from the file's frames, or copy the link of a selected frame "
                         "(it ends in ?node-id=...).", 422)
    got = fetch_node(key, node_id, token)
    if got["node"].get("type") in ("CANVAS", "DOCUMENT"):
        raise FigmaError("That node is a page, not a frame. Pick one of the frames on it.", 422)
    pages = fetch_pages(key, token)
    page = page_name_of(pages["pages"], node_id)
    plugin_json = to_plugin_json(got["node"])
    file_name = got["file_name"] or pages["file_name"]
    return {"record": build_record(file_name, page, plugin_json, name),
            "source": {"file_key": key, "node_id": node_id, "file_name": file_name, "page_name": page,
                       "nodes": count_nodes(plugin_json), "last_modified": got["last_modified"]}}
