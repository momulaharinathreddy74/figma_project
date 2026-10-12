"""Comparing a REST import with a plugin-saved copy of the same frame."""
from __future__ import annotations

import json
from collections import Counter
from typing import Any, Dict


def _same(a: Any, b: Any, tol: float = 0.01) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y, tol) for x, y in zip(a, b))
    return a == b


def diff_designs(plugin: dict, rest: dict, examples: int = 3) -> dict:
    """Node by node (matched on id): which keys only one side has, and which values differ.  Numbers within 0.01 are equal.
    {nodes_plugin, nodes_rest, only_in_plugin, only_in_rest, key_only_plugin, key_only_rest, value_diffs, examples}"""
    def index(n: dict, out: Dict[str, dict]) -> Dict[str, dict]:
        out[n.get("id")] = n
        for c in n.get("children") or []:
            index(c, out)
        return out
    a, b = index(plugin, {}), index(rest, {})
    res = {"nodes_plugin": len(a), "nodes_rest": len(b), "only_in_plugin": sorted(set(a) - set(b)),
           "only_in_rest": sorted(set(b) - set(a)), "key_only_plugin": Counter(), "key_only_rest": Counter(),
           "value_diffs": Counter(), "examples": {}}
    for nid in set(a) & set(b):
        x, y = a[nid], b[nid]
        for k in set(x) | set(y):
            if k == "children":
                continue
            if k not in y:
                res["key_only_plugin"][k] += 1
            elif k not in x:
                res["key_only_rest"][k] += 1
            elif not _same(x[k], y[k]):
                res["value_diffs"][k] += 1
                ex = res["examples"].setdefault(k, [])
                if len(ex) < examples:
                    ex.append({"id": nid, "plugin": x[k], "rest": y[k]})
    return res


def format_diff(d: dict) -> str:
    lines = ["nodes: plugin %d, REST %d (only in plugin %d, only in REST %d)" % (
        d["nodes_plugin"], d["nodes_rest"], len(d["only_in_plugin"]), len(d["only_in_rest"]))]
    for title, key in (("keys only the plugin has", "key_only_plugin"), ("keys only REST has", "key_only_rest"),
                       ("values that differ", "value_diffs")):
        if d[key]:
            lines.append("%s: %s" % (title, ", ".join("%s (%d)" % kv for kv in d[key].most_common())))
    for k, ex in d["examples"].items():
        for e in ex[:2]:
            lines.append("  %s on %s: plugin %s | REST %s" % (k, e["id"], json.dumps(e["plugin"])[:70], json.dumps(e["rest"])[:70]))
    if not (d["only_in_plugin"] or d["only_in_rest"] or d["key_only_plugin"] or d["key_only_rest"] or d["value_diffs"]):
        lines.append("identical")
    return "\n".join(lines)
