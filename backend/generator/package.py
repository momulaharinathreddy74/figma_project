"""Write a generated page.json where the company's Vista static API expects it.

    python -m generator.package 36 --slide-id EC001 --subject-area sales --topic ecommerce \\
        --slide-name revenue-summary [--title "E-commerce Revenue Summary"] [--out DIR] [--include-chrome]

Writes {out}/src/data/page/dashboard/{subject_area}/{topic}/{slide_name}/page.json (default out:
backend/samples/out/vista-static-api, git-ignored).  The design is read from backend/samples/ with its
cached classification (no Jev calls), like generator.compare.  The slide id becomes contentId and slideId
and the staticData labels follow it.  The same options are available on POST /designs/{id}/generate.
"""
import argparse
import json
import os
import re
import sys

from .compare import DEFAULT_SAMPLES, _design_files
from .service import generate

DEFAULT_OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "samples", "out", "vista-static-api")
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LOWER = re.compile(r"^[a-z0-9]+([-_][a-z0-9]+)*$")
SLIDE_ID = re.compile(r"^[A-Za-z0-9]{5}$")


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


def write_page(page, out, subject_area, topic, slide_name):
    """Write page.json under out; returns the full path."""
    path = os.path.join(os.path.abspath(out), *relative_target(subject_area, topic, slide_name).split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(page, f, indent=2, ensure_ascii=False)
    return path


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
