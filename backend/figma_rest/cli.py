"""python -m figma_rest frames|compare <figma url>"""
from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from .client import fetch_pages, list_frames, token_from_env
from .compare import diff_designs, format_diff
from .errors import FigmaError
from .importer import import_from_url
from .url import parse_figma_url


def main(argv: Optional[List[str]] = None) -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".env"))
    import figma_rest
    ap = argparse.ArgumentParser(description=figma_rest.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("frames", help="list the frames of the file a URL points at")
    f.add_argument("url")
    c = sub.add_parser("compare", help="diff a REST import with the plugin-saved copy of the same frame")
    c.add_argument("url")
    c.add_argument("--row", help="the saved design's id (default: the newest row with the same figma_node_id and file name)")
    a = ap.parse_args(argv)
    token = token_from_env()
    if not token:
        print("FIGMA_TOKEN is not set in .env")
        return 2
    try:
        key, node = parse_figma_url(a.url)
        if a.cmd == "frames":
            pages = fetch_pages(key, token)
            for fr in list_frames(pages["pages"]):
                print("%-12s %-9s %5dx%-5d %-24s %s" % (fr["id"], fr["type"], fr["width"], fr["height"], fr["page"][:24], fr["name"]))
            return 0
        got = import_from_url(a.url, token)
    except FigmaError as e:
        print(e)
        return 1
    import main as app                         # the backend's Supabase client
    q = app.supabase.table(app.SUPABASE_TABLE).select("id,name,file_name,figma_node_id,created_at,raw_json")
    rows = q.eq("id", a.row).execute().data if a.row else q.eq("figma_node_id", got["source"]["node_id"]).execute().data
    rows = [r for r in rows if a.row or r.get("file_name") == got["source"]["file_name"]]
    if not rows:
        print("no saved design with figma_node_id %s in file %r: save it with the plugin first" % (got["source"]["node_id"], got["source"]["file_name"]))
        return 1
    row = sorted(rows, key=lambda r: r.get("created_at") or "")[-1]
    print("REST import of %s (%d nodes) against saved design %s (%s)\n" % (got["source"]["node_id"], got["source"]["nodes"], row["id"][:8], row["name"]))
    print(format_diff(diff_designs(row["raw_json"], got["record"]["raw_json"])))
    return 0
