"""A model of how the Figma REST API describes a node, built from the plugin's JSON, for round-trip tests.

The REST API leaves default values out, writes colours as RGBA, puts the font settings in a `style` object and sends a
corner radius both as `cornerRadius` and as `rectangleCornerRadii`.  to_rest() writes a plugin node that way, so that
figma_rest.to_plugin_json(to_rest(node)) can be compared with the node itself.  It follows the field names and value sets
of Figma's published REST API types (figma/rest-api-spec); it is a model, not a recording of the live API (the live
comparison is `python -m figma_rest compare`)."""


def to_rest(n: dict) -> dict:
    ty = "REGULAR_POLYGON" if n["type"] == "POLYGON" else n["type"]
    r = {"id": n["id"], "name": n["name"], "type": ty}
    if "absoluteBoundingBox" in n:
        r["absoluteBoundingBox"] = dict(n["absoluteBoundingBox"])
    if n.get("visible") is False:
        r["visible"] = False
    if n.get("opacity", 1) != 1:
        r["opacity"] = n["opacity"]
    if n.get("blendMode"):
        r["blendMode"] = n["blendMode"]
    if n.get("layoutMode") not in (None, "NONE"):
        r["layoutMode"] = n["layoutMode"]
    for k in ("primaryAxisAlignItems", "counterAxisAlignItems"):
        if n.get(k) not in (None, "MIN"):
            r[k] = n[k]
    for k in ("paddingTop", "paddingBottom", "paddingLeft", "paddingRight", "itemSpacing"):
        if n.get(k):
            r[k] = n[k]
    if n.get("isMask"):
        r["isMask"] = True
    if "clipsContent" in n:
        r["clipsContent"] = n["clipsContent"]

    def paint(p: dict) -> dict:
        q = {"blendMode": "NORMAL", "type": p["type"]}
        if p.get("visible") is False:
            q["visible"] = False
        if p["type"] == "SOLID":
            q["color"] = {**p["color"], "a": p.get("opacity", 1)}
        else:
            if p.get("opacity", 1) != 1:
                q["opacity"] = p["opacity"]
            if "gradientStops" in p:                                 # REST leaves each stop's empty boundVariables out
                q["gradientStops"] = [{k: v for k, v in st.items() if not (k == "boundVariables" and not v)} for st in p["gradientStops"]]
            if "scaleMode" in p:
                q["scaleMode"] = p["scaleMode"]
        return q

    if n.get("fills"):
        r["fills"] = [paint(p) for p in n["fills"]]
    if n.get("strokes"):
        r["strokes"] = [paint(p) for p in n["strokes"]]
        if "strokeWeight" in n:
            r["strokeWeight"] = n["strokeWeight"]
        else:                                                    # per-side weights: the plugin has none, REST sends them apart
            r["strokeWeight"] = 2
            r["individualStrokeWeights"] = {"top": 1, "right": 0, "bottom": 2, "left": 0}
    if n.get("cornerRadius"):
        r["cornerRadius"] = n["cornerRadius"]
        r["rectangleCornerRadii"] = [n["cornerRadius"]] * 4
    elif "cornerRadius" not in n and n["type"] in ("RECTANGLE", "FRAME", "INSTANCE", "COMPONENT"):
        r["rectangleCornerRadii"] = [4, 0, 4, 0]                 # corners that differ
    if n.get("effects"):
        r["effects"] = [{k: v for k, v in e.items() if not (k == "boundVariables" and not v) and not (k == "spread" and v == 0)}
                        for e in n["effects"]]                              # REST leaves a shadow's default spread, empty variables out
    if n["type"] == "TEXT":
        r["characters"] = n.get("characters", "")
        fn = n.get("fontName") if isinstance(n.get("fontName"), dict) else {}
        s = {}
        if isinstance(n.get("fontSize"), (int, float)):
            s["fontSize"] = n["fontSize"]
        if fn:
            s["fontFamily"] = fn.get("family")
            s["fontStyle"] = fn.get("style", "Regular")
            s["fontPostScriptName"] = "%s-%s" % (fn.get("family", "").replace(" ", ""), fn.get("style", "Regular").replace(" ", ""))
        if isinstance(n.get("fontWeight"), (int, float)):
            s["fontWeight"] = n["fontWeight"]
        for k in ("textAlignHorizontal", "textAlignVertical"):
            if n.get(k):
                s[k] = n[k]
        lh = n.get("lineHeight")
        if isinstance(lh, dict):
            if lh["unit"] == "PIXELS":
                s["lineHeightUnit"], s["lineHeightPx"] = "PIXELS", lh["value"]
            elif lh["unit"] == "PERCENT":
                s["lineHeightUnit"], s["lineHeightPercentFontSize"] = "FONT_SIZE_%", lh["value"]
            else:
                s["lineHeightUnit"] = "INTRINSIC_%"
        ls = n.get("letterSpacing")
        if isinstance(ls, dict) and ls.get("value"):
            s["letterSpacing"] = ls["value"]
        if n.get("textDecoration") not in (None, "NONE"):
            s["textDecoration"] = n["textDecoration"]
        if n.get("textCase") not in (None, "ORIGINAL"):
            s["textCase"] = n["textCase"]
        r["style"] = s
    if "children" in n:
        r["children"] = [to_rest(c) for c in n["children"]]
    return r
