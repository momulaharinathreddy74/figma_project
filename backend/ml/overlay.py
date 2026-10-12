"""Draw the extracted candidates on the design so they can be labelled by eye.

One PNG per depth level: candidates of that depth get a bold box and a tag (c07); shallower ones are
thin grey outlines for orientation.  The base image is the screenshot when one is given (it must show
the same frame as the design's root node), otherwise a schematic drawn from the design JSON itself.
"""
from __future__ import annotations

import os
from typing import List, Optional

from PIL import Image, ImageDraw, ImageFont

from ml.extractor import _box, _fills, _solid_rgb, _visible, page_box, root_of

PALETTE = [(220, 38, 38), (37, 99, 235), (22, 163, 74), (217, 119, 6), (147, 51, 234), (13, 148, 136)]


def _font(size: int):
    try:
        return ImageFont.load_default(size=max(size, 8))
    except TypeError:                      # Pillow < 10.1 has a fixed-size default font
        return ImageFont.load_default()


def _schematic(root: dict, scale: float, size) -> Image.Image:
    img = Image.new("RGB", size, (255, 255, 255))
    d = ImageDraw.Draw(img)
    rx, ry, _, _ = _box(root)

    def walk(n: dict, top: bool):
        if not _visible(n):
            return
        x, y, w, h = _box(n)
        box = [(x - rx) * scale, (y - ry) * scale, (x - rx + w) * scale, (y - ry + h) * scale]
        ty = n.get("type", "")
        if ty == "TEXT":
            sz = int(float(n.get("fontSize") or 12) * scale)
            d.text((box[0], box[1]), n.get("characters") or "", fill=(40, 40, 40), font=_font(sz))
            return
        rgb = _solid_rgb(n) if _fills(n) else None
        fill = tuple(int(c * 255) for c in rgb) if rgb else None
        if ty == "ELLIPSE":
            d.ellipse(box, fill=fill, outline=(150, 150, 150))
        elif ty in ("VECTOR", "BOOLEAN_OPERATION", "LINE", "STAR", "REGULAR_POLYGON"):
            d.rectangle(box, outline=(120, 120, 120)) if fill is None else d.rectangle(box, fill=fill)
        else:
            d.rectangle(box, fill=fill, outline=(225, 225, 225))
        for c in n.get("children") or []:
            walk(c, False)

    walk(root, True)
    return img


def render(raw: dict, rows: List[dict], out_dir: str, design_id: str, screenshot: Optional[str] = None,
           max_width: int = 1800) -> List[str]:
    """Write <out_dir>/<design_id>_d<depth>.png for every depth that has candidates; return the paths."""
    root = root_of(raw)
    rx, ry, rw, rh = page_box(raw)
    if screenshot:
        base = Image.open(screenshot).convert("RGB")
        if abs(base.width / base.height - rw / rh) > 0.02 * rw / rh:
            print("warning: screenshot aspect %.3f differs from the design frame's %.3f; boxes may be off"
                  % (base.width / base.height, rw / rh))
        scale_x, scale_y = base.width / rw, base.height / rh
    else:
        scale = min(1.0, max_width / rw) if rw > max_width else min(2.0, max_width / rw)
        base = _schematic(root, scale, (int(rw * scale), int(rh * scale)))
        scale_x = scale_y = scale
    if base.width > max_width:
        k = max_width / base.width
        base = base.resize((max_width, int(base.height * k)))
        scale_x, scale_y = scale_x * k, scale_y * k

    os.makedirs(out_dir, exist_ok=True)
    paths = []
    tag_font = _font(max(11, int(base.width / 110)))
    for depth in sorted({r["depth"] for r in rows}):
        img = base.copy()
        d = ImageDraw.Draw(img)
        for r in rows:
            if r["depth"] > depth:
                continue
            x0, y0 = (r["x"] - rx) * scale_x, (r["y"] - ry) * scale_y
            x1, y1 = x0 + r["w"] * scale_x, y0 + r["h"] * scale_y
            if r["depth"] < depth:
                d.rectangle([x0, y0, x1, y1], outline=(170, 170, 170), width=1)
                continue
            color = PALETTE[(int(r["idx"][1:]) - 1) % len(PALETTE)]
            d.rectangle([x0, y0, x1, y1], outline=color, width=3)
            tw = d.textlength(r["idx"], font=tag_font)
            d.rectangle([x0, y0, x0 + tw + 8, y0 + tag_font.size + 6 if hasattr(tag_font, "size") else y0 + 20], fill=color)
            d.text((x0 + 4, y0 + 2), r["idx"], fill=(255, 255, 255), font=tag_font)
        path = os.path.join(out_dir, "%s_d%d.png" % (design_id, depth))
        img.save(path)
        paths.append(path)
    return paths
