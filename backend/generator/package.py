"""Write a generated page.json where the company's Vista static API expects it.

    python -m generator.package 36 --slide-id EC001 --subject-area sales --topic ecommerce \\
        --slide-name revenue-summary [--title "E-commerce Revenue Summary"] [--out DIR] [--include-chrome]

Writes {out}/src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json (default out:
backend/samples/out/vista-static-api, git-ignored).  The design is read from backend/samples/ with its
cached classification (no Jev calls), like generator.compare.  The slide id becomes contentId and slideId
and the staticData labels follow it.  The same options are available on POST /designs/{id}/generate.

For several designs at once (dashboard: Generate selected, Download zip) plan_entries() resolves the targets and
finds duplicates, and build_zip() packs the pages and a summary.json; see POST /package/plan and /package/zip.
"""
import argparse
import io
import json
import os
import re
import sys
import unicodedata
import zipfile

from .compare import DEFAULT_SAMPLES, _design_files
from .service import default_slide_id, generate

DEFAULT_OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "samples", "out", "vista-static-api")
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LOWER = re.compile(r"^[a-z0-9]+([-_][a-z0-9]+)*$")
SLIDE_ID = re.compile(r"^[A-Za-z0-9]{5}$")
SUMMARY_NAME = "summary.json"


def validate_target(slide_id=None, subject_area=None, topic=None, slide_name=None):
    """Errors (empty list = valid).  slide_id: exactly 5 letters/digits; slide_name: kebab-case; subject_area and
    topic: lowercase.  subject_area, topic and slide_name must be given together (they form the path)."""
    errors = []
    if slide_id is not None and not SLIDE_ID.match(slide_id):
        errors.append(f"slide_id must be exactly 5 letters or digits, got {slide_id!r}")
    path_parts = {"subject_area": subject_area, "topic": topic, "slide_name": slide_name}
    given = [k for k, v in path_parts.items() if v]
    if given and len(given) != 3:
        errors.append("subject_area, topic and slide_name must be given together "
                      f"(missing: {', '.join(k for k in path_parts if k not in given)})")
    if subject_area and not LOWER.match(subject_area):
        errors.append(f"subject_area must be lowercase (letters, digits, - or _), got {subject_area!r}")
    if topic and not LOWER.match(topic):
        errors.append(f"topic must be lowercase (letters, digits, - or _), got {topic!r}")
    if slide_name and not KEBAB.match(slide_name):
        errors.append(f"slide_name must be kebab-case (lowercase words joined by -), got {slide_name!r}")
    return errors


def relative_target(subject_area, topic, slide_name):
    return "/".join(["src", "data", "page", "dashboard", subject_area, topic, slide_name, "page.json"])


def page_json(page):
    return json.dumps(page, indent=2, ensure_ascii=False)


def write_page(page, out, subject_area, topic, slide_name):
    """Write page.json under out; returns the full path."""
    path = os.path.join(os.path.abspath(out), *relative_target(subject_area, topic, slide_name).split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page_json(page))
    return path


# ---------------------------------------------------------------------------
# Several designs at once: targets, duplicate check, zip
# ---------------------------------------------------------------------------

def kebab_case(text, fallback=""):
    """'Sales Overview (v2)' -> 'sales-overview-v2'; accents are dropped; the fallback when nothing is left."""
    ascii_text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or fallback


def default_target(design_id, name):
    """subject_area, topic and slide_name default to the design name, kebab-cased
    (design-<start of the id> when the name has no letters or digits)."""
    k = kebab_case(name) or kebab_case(f"design {str(design_id)[:8]}")
    return {"subject_area": k, "topic": k, "slide_name": k}


def _base36(n):
    digits = ""
    while n:
        n, r = divmod(n, 36)
        digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"[r] + digits
    return digits or "0"


def _unique_slide_id(base, taken):
    """base when no one has it, else base with its tail replaced by a counter (G7K2M -> G7K21, G7K22, ...)."""
    n, candidate = 0, base
    while candidate.casefold() in taken:
        n += 1
        tail = _base36(n)
        candidate = base[:5 - len(tail)] + tail
    return candidate


def _label(p):
    """How a design is named in a message: "name" (start of the id), or the start of the id alone."""
    return f'"{p["name"]}" ({p["design_id"][:8]})' if p["name"] else p["design_id"][:8]


def _shared(shared):
    return {k: str((shared or {}).get(k) or "").strip() for k in ("subject_area", "topic")}


def validate_shared(shared=None):
    """Errors in the batch-wide subject area and topic (empty = not set), by the rules validate_target applies."""
    s = _shared(shared)
    return validate_target(None, s["subject_area"] or "ok", s["topic"] or "ok", "ok")      # "ok" stands for a part not set


def plan_entries(entries, shared=None):
    """Resolve where each design of a batch goes, in order.

    entries: dicts with design_id, name and, where typed, slide_id / subject_area / topic / slide_name (empty = not
    typed).  shared: {subject_area, topic} for the whole batch.  A typed value is kept as it is; a missing subject area
    or topic comes from shared, and when that is empty too from the design name (kebab-cased, as the slide name does);
    the slide id comes from the design id (changed only as far as needed to be unique in the batch; typed ids are
    never changed).
    -> one dict per entry: design_id, name, slide_id, subject_area, topic, slide_name, path, errors (validate_target;
    what validate_shared already reports is not repeated for a design that uses the shared value) and duplicates
    (the same path or slide id as another design of the batch, in words)."""
    clean = lambda e, k: str(e.get(k) or "").strip()
    shared, shared_errors = _shared(shared), validate_shared(shared)
    taken = {clean(e, "slide_id").casefold() for e in entries} - {""}
    planned = []
    for e in entries:
        design_id, name = str(e["design_id"]), e.get("name")
        parts = default_target(design_id, name)
        uses_shared = any(shared[k] and not clean(e, k) for k in shared)
        parts = {k: clean(e, k) or shared.get(k) or parts[k] for k in parts}
        slide_id = clean(e, "slide_id")
        if not slide_id:
            slide_id = _unique_slide_id(default_slide_id(design_id), taken)
            taken.add(slide_id.casefold())
        planned.append({"design_id": design_id, "name": name, "slide_id": slide_id, **parts,
                        "path": relative_target(parts["subject_area"], parts["topic"], parts["slide_name"]),
                        "errors": [x for x in validate_target(slide_id, **parts) if not (uses_shared and x in shared_errors)],
                        "duplicates": []})
    for key, what in (("path", "same path as {}"), ("slide_id", "slide id {id} is also used by {}")):
        groups = {}
        for p in planned:
            groups.setdefault(p[key].casefold(), []).append(p)
        for p in planned:
            others = [q for q in groups[p[key].casefold()] if q is not p]
            if others:
                p["duplicates"].append(what.format(", ".join(_label(q) for q in others), id=p["slide_id"]))
    return planned


def plan_problems(planned, shared=None):
    """Every error and duplicate of a plan as 'design: text' lines, the shared fields' errors first (empty = the batch
    can be packaged)."""
    return [f"shared subject area / topic: {text}" for text in validate_shared(shared)] + [
        f"{_label(p)}: {text}" for p in planned for text in p["errors"] + p["duplicates"]]


def summary_row(design_id, out=None, path=None, error=None):
    """One design in summary.json: id, title, path, widget count, attention and info items, error.  out is
    generate()'s result; without it (or with an error) only the id and the error are known."""
    if out is None or error:
        return {"design_id": design_id, "title": None, "path": None, "widgets": None,
                "attention_items": None, "info_items": None, "error": error or "not generated"}
    counts = out["flags"]["counts"]
    return {"design_id": design_id, "title": out["page"].get("title"), "path": path, "widgets": len(out["page"]["widgets"]),
            "attention_items": counts["attention_items"], "info_items": counts["info_items"], "error": None}


def build_zip(pages, summary):
    """Zip bytes holding each page at its Vista path plus summary.json next to src/.
    pages: [(relative_target(...), page)]; summary: [summary_row(...)] (every design of the batch, failed ones too)."""
    paths = [p for p, _ in pages]
    if len(set(paths)) != len(paths):
        raise ValueError("two pages would be written to the same path")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, page in pages:
            zf.writestr(path, page_json(page).encode("utf-8"))
        zf.writestr(SUMMARY_NAME, json.dumps({"designs": summary}, indent=2, ensure_ascii=False).encode("utf-8"))
    return buf.getvalue()


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(prog="python -m generator.package", description=__doc__.split("\n")[0])
    ap.add_argument("design", help="saved design id (backend/samples/designs_{id}_*.json + cached classification)")
    ap.add_argument("--slide-id", required=True, help="exactly 5 characters; becomes contentId and slideId")
    ap.add_argument("--subject-area", required=True)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--slide-name", required=True, help="kebab-case page slug")
    ap.add_argument("--title", default=None)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--include-chrome", action="store_true")
    ap.add_argument("--samples", default=DEFAULT_SAMPLES)
    args = ap.parse_args(argv)

    errors = validate_target(args.slide_id, args.subject_area, args.topic, args.slide_name)
    if errors:
        for e in errors:
            out(f"error: {e}")
        return 2
    files = _design_files(args.samples)
    cls = os.path.join(args.samples, "classify", f"designs_{args.design}_classify.json")
    if args.design not in files or not os.path.exists(cls):
        out(f"error: design {args.design} needs a saved design and a cached classification in {args.samples}")
        return 2
    with open(files[args.design], encoding="utf-8") as f:
        envelope = json.load(f)["data"]
    with open(cls, encoding="utf-8") as f:
        c = json.load(f)
    if not c.get("classifications"):
        out(f"error: design {args.design} has no classified components, nothing to package")
        return 2
    result = generate(envelope["design_json"], {"widgets": c["classifications"], "parts": c.get("parts", []), "skeleton": []},
                      design_id=args.design, name=envelope.get("name"), include_chrome=args.include_chrome,
                      slide_id=args.slide_id, title=args.title)
    if not result["page"]["widgets"]:
        out("error: the generator produced 0 widgets, nothing written")
        return 2
    path = write_page(result["page"], args.out, args.subject_area, args.topic, args.slide_name)
    rep = result["report"]
    out(f"wrote {path}")
    out(f"{len(result['page']['widgets'])} widgets, {len(result['page']['tiles'])} tiles, "
        f"{len(rep['validation_errors'])} validation errors, {result['flags']['counts']['attention_tiles']} tiles need attention")
    return 1 if rep["validation_errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
