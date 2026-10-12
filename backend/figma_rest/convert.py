"""A REST node -> the JSON the Figma plugin saves (code.ts extractNode)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

MAX_DEPTH = 50                      # the plugin's limit (code.ts MAX_DEPTH): a deeper node is {id, name, type, _truncated}


# Which Plugin API node types carry which property (the plugin writes a key only when the node has the property).
AUTO_LAYOUT = {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE"}        # "layoutMode" in node
CLIPS = {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE"}              # "clipsContent" in node
GEOMETRY = {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE", "SECTION", "RECTANGLE", "ELLIPSE", "VECTOR", "LINE",
            "STAR", "POLYGON", "BOOLEAN_OPERATION", "TEXT"}               # fills, strokes, strokeWeight
CORNERED = {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE", "RECTANGLE", "ELLIPSE", "VECTOR", "STAR", "POLYGON",
            "BOOLEAN_OPERATION"}                                        # "cornerRadius" in node (not LINE, not TEXT)
NO_BLEND = {"DOCUMENT", "CANVAS", "SLICE"}
PASS_THROUGH = {"FRAME", "GROUP", "COMPONENT", "COMPONENT_SET", "INSTANCE", "BOOLEAN_OPERATION", "SECTION"}
TYPE_NAMES = {"REGULAR_POLYGON": "POLYGON"}                              # REST and the Plugin API name the type differently


def _paint(p: dict) -> dict:
    """A REST paint as the plugin writes it: {type, visible, opacity, color {r,g,b} | gradientStops | scaleMode}.  REST
    colours carry their own alpha; the plugin keeps colour and opacity apart, so the two are multiplied."""
    out: Dict[str, Any] = {"type": p.get("type"), "visible": p.get("visible", True) is not False}
    alpha = 1.0
    c = p.get("color")
    if isinstance(c, dict) and p.get("type") == "SOLID":
        alpha = float(c.get("a", 1.0))
        out["_color"] = {"r": c.get("r", 0), "g": c.get("g", 0), "b": c.get("b", 0)}
    out["opacity"] = _num(float(p.get("opacity", 1.0)) * alpha)
    if "_color" in out:
        out["color"] = out.pop("_color")
    t = p.get("type") or ""
    if t.startswith("GRADIENT"):                                  # the plugin passes the stops through as the Plugin API has them,
        out["gradientStops"] = [{**st, "boundVariables": st.get("boundVariables", {})}    # each with its (empty) boundVariables
                                for st in p.get("gradientStops") or []]
    elif t == "IMAGE":
        out["scaleMode"] = p.get("scaleMode")
    return out


def _effect(e: dict) -> dict:
    """A REST effect as the plugin writes it.  The plugin spells out `visible`, a shadow's `spread` and its (empty)
    `boundVariables`; REST leaves defaults out (seen on a live frame: the REST copy lacked spread 0 and boundVariables {})."""
    out = dict(e)
    out.setdefault("visible", True)
    if e.get("type") in ("DROP_SHADOW", "INNER_SHADOW"):
        out.setdefault("spread", 0)
        out.setdefault("boundVariables", {})
    return out


def _num(x: float):
    """1.0 -> 1, so a whole number reads the way the plugin's JSON does."""
    return int(x) if isinstance(x, float) and x == int(x) else x


_TEXT_FIELDS = ("fontSize", "fontName", "fontWeight", "lineHeight", "letterSpacing", "textDecoration", "textCase")


def _font_style_name(style: dict) -> str:
    if isinstance(style.get("fontStyle"), str) and style["fontStyle"]:      # REST's TypeStyle.fontStyle is the style's own
        return style["fontStyle"]                                           # name, which is what the plugin's fontName.style is
    ps = style.get("fontPostScriptName") or ""
    name = ps.split("-", 1)[1] if "-" in ps else ("Bold" if (style.get("fontWeight") or 400) >= 700 else "Regular")
    if style.get("italic") and "italic" not in name.lower():
        name = "Italic" if name == "Regular" else name + " Italic"
    return name


def _text_values(style: dict) -> Dict[str, Any]:
    """The plugin's typography values for one REST `style` (missing pieces are skipped, as the plugin's try/catch does)."""
    out: Dict[str, Any] = {}
    if "fontSize" in style:
        out["fontSize"] = style["fontSize"]
    if style.get("fontFamily"):
        out["fontName"] = {"family": style["fontFamily"], "style": _font_style_name(style)}
    if "fontWeight" in style:
        out["fontWeight"] = style["fontWeight"]
    unit = style.get("lineHeightUnit")
    if unit == "PIXELS":
        out["lineHeight"] = {"unit": "PIXELS", "value": style.get("lineHeightPx")}
    elif unit == "FONT_SIZE_%":
        out["lineHeight"] = {"unit": "PERCENT", "value": style.get("lineHeightPercentFontSize")}
    else:
        out["lineHeight"] = {"unit": "AUTO"}
    ls = style.get("letterSpacing", 0)                                    # REST gives pixels; the plugin keeps the unit set in
    out["letterSpacing"] = {"unit": "PERCENT", "value": 0} if not ls else {"unit": "PIXELS", "value": ls}   # the file (0 is percent)
    out["textDecoration"] = style.get("textDecoration", "NONE")
    out["textCase"] = style.get("textCase", "ORIGINAL")
    return out


def _text_style(node: dict) -> Dict[str, Any]:
    """Typography keys of a TEXT node, "mixed" where the characters differ (as the Plugin API reports it)."""
    base = node.get("style") or {}
    out = {k: v for k, v in _text_values(base).items()}
    overrides = node.get("characterStyleOverrides") or []
    table = node.get("styleOverrideTable") or {}
    if any(overrides) and table:
        used = {int(o) for o in overrides}
        if len(overrides) < len(node.get("characters") or ""):
            used.add(0)                                          # characters past the list use the base style
        seen: Dict[str, List[Any]] = {k: [] for k in _TEXT_FIELDS}
        for o in used:
            vals = _text_values({**base, **(table.get(str(o)) or {})} if o else base)
            for k in _TEXT_FIELDS:
                if k in vals and vals[k] not in seen[k]:
                    seen[k].append(vals[k])
        for k in _TEXT_FIELDS:
            if len(seen[k]) > 1:
                out[k] = "mixed"
    for src, dst in (("textAlignHorizontal", "textAlignHorizontal"), ("textAlignVertical", "textAlignVertical")):
        if base.get(src):
            out[dst] = base[src]
    return out


def _corner_radius(node: dict) -> Optional[float]:
    """The plugin's cornerRadius, or None when the corners differ (the plugin reports "mixed" and writes no key).  REST
    sets `cornerRadius` only when one radius serves every corner, and gives `rectangleCornerRadii` (top-left, top-right,
    bottom-right, bottom-left) for the rest; both may be present, so cornerRadius wins and the array is read only when it
    is the only one."""
    if "cornerRadius" in node:
        return node["cornerRadius"]
    radii = node.get("rectangleCornerRadii")
    if isinstance(radii, list) and radii:
        return radii[0] if len(set(radii)) == 1 else None
    return 0


def to_plugin_json(node: dict, origin: Tuple[float, float] = (0.0, 0.0), depth: int = 0) -> dict:
    """The plugin's extractNode() output for the node a REST response describes (see the module docstring).

    `origin` is the absolute position of the parent, used only for a node REST gives no absoluteBoundingBox for."""
    ty = TYPE_NAMES.get(node.get("type"), node.get("type"))
    if depth > MAX_DEPTH:
        return {"id": node.get("id"), "name": node.get("name"), "type": ty, "_truncated": True}
    data: Dict[str, Any] = {"id": node.get("id"), "name": node.get("name"), "type": ty}

    box = node.get("absoluteBoundingBox")
    if not box and node.get("size"):
        t = node.get("relativeTransform") or [[1, 0, 0], [0, 1, 0]]
        box = {"x": origin[0] + t[0][2], "y": origin[1] + t[1][2], "width": node["size"].get("x", 0), "height": node["size"].get("y", 0)}
    if box:
        geo = {"x": box.get("x", 0), "y": box.get("y", 0), "width": box.get("width", 0), "height": box.get("height", 0)}
    else:                                                               # REST: absoluteBoundingBox is null for a node with no
        geo = {"x": origin[0], "y": origin[1], "width": 0, "height": 0}  # drawn bounds; the plugin still writes the keys
    data.update(geo)
    data["absoluteBoundingBox"] = dict(geo)
    here = (geo["x"], geo["y"])

    if ty in AUTO_LAYOUT:
        data["layoutMode"] = node.get("layoutMode", "NONE")
        data["primaryAxisAlignItems"] = node.get("primaryAxisAlignItems", "MIN")
        data["counterAxisAlignItems"] = node.get("counterAxisAlignItems", "MIN")
        for k in ("paddingTop", "paddingBottom", "paddingLeft", "paddingRight", "itemSpacing"):
            data[k] = node.get(k, 0)
    if ty not in NO_BLEND:
        data["isMask"] = bool(node.get("isMask", False))
    if ty in CLIPS:
        data["clipsContent"] = bool(node.get("clipsContent", False))

    # styles
    if ty not in NO_BLEND:
        data["opacity"] = node.get("opacity", 1)
        data["blendMode"] = node.get("blendMode") or ("PASS_THROUGH" if ty in PASS_THROUGH else "NORMAL")
    data["visible"] = node.get("visible", True) is not False
    if ty in GEOMETRY:
        data["fills"] = [_paint(p) for p in node.get("fills") or []]
        data["strokes"] = [_paint(p) for p in node.get("strokes") or []]
        w = node.get("individualStrokeWeights")                          # different weight per side: the plugin reports
        if not (isinstance(w, dict) and len({w.get(k) for k in ("top", "right", "bottom", "left")}) > 1):   # "mixed" and skips it
            data["strokeWeight"] = node.get("strokeWeight", 1)
    if ty in CORNERED or "cornerRadius" in node or "rectangleCornerRadii" in node:
        radius = _corner_radius(node)
        if radius is not None:                                          # corners with different radii: the plugin has none
            data["cornerRadius"] = radius
    if ty not in NO_BLEND:
        data["effects"] = [_effect(e) for e in node.get("effects") or []]

    if ty == "TEXT":
        data["characters"] = node.get("characters", "")
        data.update(_text_style(node))

    if "children" in node:
        data["children"] = [to_plugin_json(c, here, depth + 1) for c in node["children"]]
    return data


def count_nodes(n: dict) -> int:
    return 1 + sum(count_nodes(c) for c in n.get("children") or [])
