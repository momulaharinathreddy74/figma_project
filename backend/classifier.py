import os

from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv

from typesafe_sdk import TypeSafeClient, Choice



from normalizer import build_jev_state, is_candidate, node_to_jev_state



# Part of the classify-cache key (see classify_cache.py).  Bump it whenever the splitter, the
# normalizer or the Jev prompt/model changes, so cached results are not reused for new behaviour.
CLASSIFIER_VERSION = "1"

CONFIDENCE_THRESHOLD = 0.7

MAX_WORKERS = 4

MAX_DESCENT = 6          # hard cap on how many levels we recurse into containers

MODEL = "jev-latest"
SEND_NAMES = False       # False: Jev never sees layer names, only structure and content



CRITERIA = {

    "kpi_card":         {"what": "One headline metric with a label and usually a trend text. May carry a small breakdown under the number, a segmented bar of rectangles with a short legend", "not_for": "Several headline metrics, plotted data such as multiple lines or point markers, or a circular chart (a ring or gauge drawn as ellipses or large vector arcs, with more round shapes than legend entries)"},

    "kpi_strip":        {"what": "Several metrics side by side in one card, often separated by dividers", "not_for": "A single metric"},

    "line_chart":       {"what": "A plotted trend or area, drawn as large vector paths or as line segments joined by ellipse point markers, usually with a row of axis labels such as weekdays or months and sometimes a tooltip value or a legend", "not_for": "Rows of text, parallel bars, a card with one big number, or a card with a title, little text, buttons or dots and no axis labels"},

    "bar_chart":        {"what": "Several bars whose height or length encodes the value, drawn as many rectangles in a parallel or grid arrangement, usually with numeric axis labels (0, 20, 40...) and category labels", "not_for": "Plotted lines, or rows with no bar shapes"},

    "table":            {"what": "A header row of column labels plus repeated rows with three or more values each", "not_for": "Rows with only a label and one value"},

    "ranked_list":      {"what": "Repeated rows, each with only a label and one value (percentage or number), usually no header row, often with an icon or flag", "not_for": "Rows with three or more values, a header row of column labels, timestamped event rows, or bar shapes whose length encodes the value, or a ring or pie with labelled percentages"},

    "sidebar_nav":      {"what": "Tall column of menu labels and icons", "not_for": "Data widgets"},

    "donut_chart":      {"what": "A circular chart: a ring, pie or semicircular gauge or arc, drawn as several ellipses (more than one per legend entry) or as large vector segments, showing parts of a whole or one value, with a centre number and/or labelled segments (names with percentages)", "not_for": "Straight bars, a plotted line over weekday or month axis labels, a metric card whose only round shapes are small legend dots, or a promo card whose round shapes are buttons and carousel dots"},
    "header":           {"what": "The top bar of a page: page title or breadcrumb, often with a search box, notification, profile or action buttons, spanning the full width above the content", "not_for": "A sidebar, a card, or the title row inside a card"},
    "progress_widget":  {"what": "One or more progress or goal indicators: horizontal progress bars, a completion percentage or a target-versus-actual bar, each with a label", "not_for": "Bars that compare many categories on a chart axis, or a plain list with numbers"},
    "activity_feed":    {"what": "A vertical list of recent events or notifications, each row with an icon or avatar, a short title or message and a timestamp such as '2 hours ago'", "not_for": "Rows of ranked values, or a table with column headers"},
    "task_list":        {"what": "A to-do list, checklist or board of tasks, each with a title and a status, checkbox, tag, assignee or due date", "not_for": "Event logs with timestamps only, or tables of records"},
    "calendar":         {"what": "A month, week or day grid of dates, or a schedule of events laid out by time", "not_for": "A single date label, a date-range picker, a chart whose axis labels happen to be weekdays or months, or a chart with numeric axis ticks and bars"},
    "map":              {"what": "A geographic map, a world or region map with markers, regions or heat shading", "not_for": "A list of countries or cities without a map shape"},
    "profile_card":     {"what": "A card about one person or account: avatar or photo, name, role or email, and sometimes contact details, stats or action buttons", "not_for": "A table of users, or a small avatar inside a header"},
    "quick_actions":    {"what": "A group of shortcut buttons or action tiles, each with an icon and a short verb label such as Add User or Approve", "not_for": "Navigation menus, or a single button in a header"},
    "promo_card":       {"what": "A banner, report or call-to-action card: a headline, little or no data, and buttons, arrows or carousel dots (several small ellipses), often on a dark or strong background", "not_for": "Cards showing metrics, axis labels or plotted data"},
    "other":            {"what": "Logo, avatar, icon, button group, or anything that is not a data widget or a page header"},

}



STRUCTURE_CRITERIA = {

    "single_widget": {"what": "One self-contained dashboard widget, whatever its type", "not_for": "A wrapper holding several separate widgets, or a fragment of a widget"},

    "layout_container": {"what": "A wrapper or page section holding two or more separate widgets, each with its own surface, text and shapes, arranged in rows or columns", "not_for": "A single widget, or several metrics inside one card"},

    "widget_part": {"what": "A fragment of a widget, such as a card's own title row, legend, filter bar, axis labels, tab bar or a divider group", "not_for": "A complete widget"},

}



def _get_client():

    load_dotenv()

    jev_key = os.getenv("JEV_API_KEY")

    if not jev_key:

        raise ValueError("JEV_API_KEY is not set in environment.")

    

    # Typesafe SDK uses TYPESAFE_API_KEY implicitly, but we also pass it directly

    os.environ["TYPESAFE_API_KEY"] = jev_key

    return TypeSafeClient(api_key=jev_key)



def classify_component(component, client):
    # Keep the real name for the output, but do not show it to Jev unless asked to.
    c_id = component.get("id")
    c_name = component.get("name")
    if not SEND_NAMES:
        component = {k: v for k, v in component.items() if k != "name"}

    if not SEND_NAMES or c_name is None:
        instruction = f"What kind of dashboard widget is the item (id {c_id})?"
    else:
        instruction = f"What kind of dashboard widget is the item (id {c_id}, name {c_name})?"

    questions = {

        "component_type": Choice(instructions=instruction, criteria=CRITERIA),

        "structure": Choice(instructions="Is this item one widget, a wrapper of several widgets, or only a fragment of a widget?", criteria=STRUCTURE_CRITERIA)

    }

    

    response = client.system_one(state=component, questions=questions, model=MODEL)

    ans_type = response.choices["component_type"]

    ans_struct = response.choices["structure"]

    

    return {

        "id": c_id,

        "name": c_name,

        "label": ans_type.choice,

        "confidence": ans_type.confidence,

        "probabilities": ans_type.probabilities,

        "structure": ans_struct.choice,

        "structure_confidence": ans_struct.confidence,

        "structure_probabilities": ans_struct.probabilities,

        "needs_review": ans_type.confidence < CONFIDENCE_THRESHOLD or ans_struct.confidence < CONFIDENCE_THRESHOLD

    }



def _worker(component):

    client = _get_client()

    for attempt in range(2):

        try:

            return classify_component(component, client)

        except Exception as e:

            if attempt == 1:

                return {

                    "id": component.get("id"),

                    "name": component.get("name"),

                    "label": None,

                    "confidence": 0.0,

                    "structure": None,

                    "structure_confidence": 0.0,

                    "needs_review": True,

                    "error": str(e)

                }



def _classify_frontier(frontier_states):

    """Classify a list of jev-state dicts in parallel.  Returns results in the

    same order as *frontier_states*."""

    results_array = [None] * len(frontier_states)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

        future_to_index = {

            executor.submit(_worker, comp): i

            for i, comp in enumerate(frontier_states)

        }

        for future in as_completed(future_to_index):

            i = future_to_index[future]

            results_array[i] = future.result()

    return results_array





# ---------------------------------------------------------------------------
# Traversal: classify -> look ahead at children -> commit or stop
# ---------------------------------------------------------------------------

# Primitive shapes can never be a dashboard widget on their own, so they do not
# count as "evidence of several widgets" when we look ahead at a container.
_PRIMITIVE_TYPES = {"RECTANGLE", "LINE", "ELLIPSE", "VECTOR", "STAR", "POLYGON", "BOOLEAN_OPERATION"}
MIN_WIDGET_CHILDREN = 2   # a container is only committed if >= this many kids are widget-like
SURFACE_GUARD = True      # set False to compare against pure-Jev behaviour
# When Jev is unsure (structure confidence below UNSURE_BELOW) but still gives
# layout_container at least HINT_MIN, look at the children anyway.  Needed for a
# page-sized frame whose name is hidden (design 36).  Safe only because the
# surface guard and the >=2 widget-kids look-ahead still have to agree.
HINT_MIN = 0.35
UNSURE_BELOW = 0.5
# Page chrome is one component by definition: when Jev itself labels a node as
# one of these with at least ATOMIC_MIN_CONF, its children are its own content
# and are not looked at (design 43: top_navbar was split into search box, icons
# and background).  The decision is Jev's label, not a rule about the design.
ATOMIC_LABELS = {"header", "sidebar_nav"}
ATOMIC_MIN_CONF = 0.5


def _owns_surface(node: dict) -> bool:
    """True if the node is drawn as a card (has its own surface), or is a bare
    wrapper that holds at least two such cards.  Reads only the normaliser's
    has_visual_surface flag; makes no Jev call."""
    if node.get("figma_type") in _PRIMITIVE_TYPES:
        return False          # a bare circle, bar or path is content, not a card
    if node.get("has_visual_surface"):
        return True
    return sum(1 for k in _candidates(node) if _owns_surface(k)) >= MIN_WIDGET_CHILDREN


def _is_error(result: dict) -> bool:
    return result is None or result.get("label") is None or result.get("structure") is None


def _looks_like_container(result: dict, kids: list, depth: int = -1) -> bool:
    """Jev's top answer is layout_container.  This is only a hypothesis -- it
    triggers a look-ahead at the children, it never descends by itself.

    Only the argmax counts.  An earlier version also fired when
    layout_container was merely in the top-2 of a low-confidence answer, which
    overrode Jev's own single_widget answer (Frame 59, Frame 124) and sent the
    loop into KPI cards and announcement rows."""
    if len(kids) < MIN_WIDGET_CHILDREN or _is_error(result):
        return False
    if depth == 0:
        # Entry point: always look at the children of the first-level nodes.  A
        # page-sized frame is read as one widget on a bad draw (design 36:
        # single_widget 0.67 / layout_container 0.33, then 0.60 / 0.40), so the
        # argmax cannot be trusted there.  This only buys evidence: the surface
        # guard and the look-ahead on the children still decide.
        return True
    if result.get("structure") == "layout_container":
        return True
    probs = result.get("structure_probabilities") or {}
    return (float(result.get("structure_confidence") or 1.0) < UNSURE_BELOW
            and float(probs.get("layout_container") or 0.0) >= HINT_MIN)


def _is_widget_like(kid_node: dict, kid_result: dict) -> bool:
    """Would this child become (or contain) a config entry of its own?"""
    if _is_error(kid_result):
        return False
    if kid_node.get("figma_type") in _PRIMITIVE_TYPES:
        return False
    if kid_result.get("label") == "other":
        # Jev says it is not a data widget (logo, avatar, photo, button group...),
        # so it is not evidence that the parent holds several widgets.
        return False
    return kid_result.get("structure") in ("single_widget", "layout_container")


def _candidates(node: dict) -> list:
    return [c for c in node.get("children", []) if is_candidate(c)]


def _is_empty(node: dict) -> bool:
    """No text, no shapes and nothing inside: a spacer, an invisible wrapper or
    a leftover frame.  It has no content a config entry could describe.  Reads
    only the normaliser's metrics; makes no Jev call."""
    m = node.get("metrics") or {}
    shapes = m.get("shape_counts") or {}
    return (not m.get("text_node_count")
            and not any(shapes.values())
            and not node.get("content_preview")
            and not _candidates(node))


def _not_a_component(node: dict) -> bool:
    """A bare shape (background rectangle, line, circle) or an empty node can
    never be a dashboard widget on its own, whatever Jev labels it.  It is kept
    as a part (for reassembly) instead of being emitted as a widget."""
    return node.get("figma_type") in _PRIMITIVE_TYPES or _is_empty(node)


def classify_design(normalized_tree, raw_document=None, classify_fn=None):
    """Top-down split of a normalised dashboard into widgets.

    For every node Jev answers two questions (component_type, structure).
    A node is then handled as follows:

      single_widget            -> EMIT as a widget, stop.
      widget_part              -> record as a part of its parent, stop.
      layout_container         -> LOOK AHEAD: classify its candidate children.
                                  If >= MIN_WIDGET_CHILDREN of them are
                                  single_widget / layout_container, COMMIT:
                                  the node becomes a container and we recurse
                                  into those children.
                                  Otherwise the container hypothesis was wrong
                                  (the "children" are parts of one card), so
                                  EMIT the node itself as the widget.
      no candidate children    -> EMIT.
      depth cap reached        -> EMIT the node itself, needs_review (never the
                                  children).

    Returns {"widgets": [...], "skeleton": [...]}.
      widgets  -- one entry per config component (Jev label + confidence).
      skeleton -- every visited node with its role and (if raw_document is
                  given) layout data, joined to widgets by id.  This is what
                  lets the config be reassembled in the original arrangement.
    """
    classify = classify_fn or _classify_frontier
    cache = {}          # node id -> Jev result (each node is classified at most once)
    widgets, skeleton, parts = [], [], []

    def classify_nodes(nodes, depth, parent_id):
        todo = [n for n in nodes if n["id"] not in cache]
        if todo:
            results = classify([node_to_jev_state(n) for n in todo])
            for n, r in zip(todo, results):
                r["depth"] = depth
                r["parent_id"] = parent_id
                cache[n["id"]] = r

    def record(node, role, depth, parent_id, index, extra=None):
        r = cache.get(node["id"]) or {}
        entry = {
            "id": node["id"], "name": node.get("name"), "parent_id": parent_id,
            "depth": depth, "child_index": index, "role": role,
            "label": None if role == "container" else r.get("label"),   # a committed container is not a widget: its label is noise
            "structure": r.get("structure"),
        }
        if role == "container":
            # Diagnostic only, never used for a decision: what Jev thinks the
            # committed container itself is.  Lets us check, from real runs,
            # whether "a list-type label on a container" is a trustworthy
            # signal that its children are rows and not separate widgets.
            probs = r.get("probabilities") or {}
            entry["jev_label"] = r.get("label")
            entry["jev_confidence"] = r.get("confidence")
            entry["jev_top3"] = [[k, round(v, 2)] for k, v in
                                 sorted(probs.items(), key=lambda kv: -kv[1])[:3]]
        if extra:
            entry.update(extra)
        skeleton.append(entry)

    # Root: the page frame itself is a container by definition.
    root_kids = _candidates(normalized_tree)
    record(normalized_tree, "root", -1, None, 0,
           {"candidate_children": [k["id"] for k in root_kids]})
    classify_nodes(root_kids, 0, normalized_tree.get("id"))

    # level entries: (node, depth, parent_id, child_index)
    level = [(k, 0, normalized_tree.get("id"), i) for i, k in enumerate(root_kids)]

    while level:
        # --- pass A: batch the look-ahead for every container hypothesis in this level
        lookahead = {}
        guarded = set()
        atomic = set()
        for node, depth, _, _ in level:
            res = cache[node["id"]]
            kids = _candidates(node)
            if _looks_like_container(res, kids, depth) and depth + 1 < MAX_DESCENT:
                if (res.get("label") in ATOMIC_LABELS
                        and float(res.get("confidence") or 0.0) >= ATOMIC_MIN_CONF):
                    atomic.add(node["id"])
                    continue
                if (SURFACE_GUARD and node.get("has_visual_surface")
                        and sum(1 for k in kids if _owns_surface(k)) < MIN_WIDGET_CHILDREN):
                    guarded.add(node["id"])      # a card: its children are its own content
                    continue
                lookahead[node["id"]] = kids
        # one parallel batch across the whole level
        pending = []
        for node, depth, _, _ in level:
            for kid in lookahead.get(node["id"], []):
                if kid["id"] not in cache:
                    pending.append((kid, depth + 1, node["id"]))
        if pending:
            results = classify([node_to_jev_state(k) for k, _, _ in pending])
            for (k, d, pid), r in zip(pending, results):
                r["depth"] = d
                r["parent_id"] = pid
                cache[k["id"]] = r

        # --- pass B: resolve each node in the level
        next_level = []
        for node, depth, parent_id, index in level:
            nid = node["id"]
            res = cache[nid]
            kids = _candidates(node)
            structure = res.get("structure")

            if structure == "widget_part" and not _is_error(res):
                # A fragment that sits directly inside a committed container
                # (e.g. a page header strip).  Not dropped: returned in "parts"
                # so a human or a later step can decide what it is.
                res["role"] = "part"
                res["needs_review"] = True
                parts.append(res)
                record(node, "part", depth, parent_id, index)
                continue

            if _not_a_component(node) and not _is_error(res):
                # A bare shape or an empty frame that ended up among the children
                # of a committed container (design 44: a background rectangle and
                # an empty frame came out as "header" widgets).
                res["role"] = "part"
                res["needs_review"] = True
                res["note"] = "bare shape or empty node: not a component on its own"
                parts.append(res)
                record(node, "part", depth, parent_id, index)
                continue

            if nid in atomic:
                res["role"] = "widget"
                res["atomic_label"] = (f"Jev labelled it {res.get('label')} ({res.get('confidence')}): "
                                       "page chrome, treated as one component")
                widgets.append(res)
                record(node, "widget", depth, parent_id, index, {"atomic_label": True})
                continue

            if (res.get("label") == "other" and structure == "single_widget"
                    and not _is_error(res)):
                # Jev: not a data widget (logo, avatar, photo, background shape).
                res["role"] = "part"
                res["needs_review"] = True
                parts.append(res)
                record(node, "part", depth, parent_id, index)
                continue

            if nid in guarded:
                res["role"] = "widget"
                res["surface_guard"] = ("node has its own surface and fewer than "
                                        f"{MIN_WIDGET_CHILDREN} children have one: treated as one card")
                widgets.append(res)
                record(node, "widget", depth, parent_id, index, {"surface_guard": True})
                continue

            if nid in lookahead:
                kid_results = [cache[k["id"]] for k in kids]
                widget_kids = [k for k, kr in zip(kids, kid_results) if _is_widget_like(k, kr)]
                if len(widget_kids) >= MIN_WIDGET_CHILDREN:
                    # COMMIT: this is a container, recurse.
                    res["role"] = "container"
                    res["commit"] = f"{len(widget_kids)}/{len(kids)} children are widgets"
                    record(node, "container", depth, parent_id, index, {
                        "commit": res["commit"],
                        "children": [k["id"] for k in kids],
                        "non_candidate_children": [
                            c.get("id") for c in node.get("children", []) if not is_candidate(c)],
                    })
                    for i, (k, kr) in enumerate(zip(kids, kid_results)):
                        next_level.append((k, depth + 1, nid, i))
                    continue
                # Look-ahead failed: the "children" are parts of one widget.
                res["role"] = "widget"
                res["lookahead_rejected"] = (
                    f"Jev said container but only {len(widget_kids)}/{len(kids)} children are widgets")
                res["lookahead_children"] = [
                    {"id": k["id"], "name": k.get("name"), "structure": kr.get("structure"),
                     "label": kr.get("label"), "structure_confidence": kr.get("structure_confidence"),
                     "counted": k in widget_kids}
                    for k, kr in zip(kids, kid_results)]
                widgets.append(res)
                record(node, "widget", depth, parent_id, index, {"lookahead_rejected": True})
                continue

            # single_widget, leaf, error, or container hypothesis blocked by the depth cap
            if _looks_like_container(res, kids, depth) and depth + 1 >= MAX_DESCENT:
                res["needs_review"] = True
                res["note"] = "depth cap reached; emitted as one widget"
            res["role"] = "widget"
            widgets.append(res)
            record(node, "widget", depth, parent_id, index)

        level = next_level

    # A node that was emitted as one widget has already been decided, so Jev's
    # structure confidence no longer matters for it: only the LABEL confidence
    # decides whether a human should look.  (Otherwise most correct widgets get
    # flagged because "single_widget vs layout_container" was a close call.)
    for w in widgets:
        if _is_error(w) or w.get("note"):
            w["needs_review"] = True
        else:
            w["needs_review"] = float(w.get("confidence") or 0.0) < CONFIDENCE_THRESHOLD

    if raw_document is not None:
        attach_layout(skeleton, raw_document)
    return {"widgets": widgets, "parts": parts, "skeleton": skeleton}


def classify_components(normalized_tree, raw_document=None, classify_fn=None):
    """Backward-compatible entry point: returns just the widget list."""
    return classify_design(normalized_tree, raw_document, classify_fn)["widgets"]


# ---------------------------------------------------------------------------
# Layout capture (for reassembly).  Pure lookup by node id, no decisions.
# ---------------------------------------------------------------------------

def _index_raw(node, out, parent=None):
    out[node.get("id")] = (node, parent)
    for c in node.get("children", []) or []:
        _index_raw(c, out, node)
    return out


def attach_layout(skeleton, raw_document):
    root = raw_document.get("document", raw_document)
    idx = _index_raw(root, {})
    for entry in skeleton:
        hit = idx.get(entry["id"])
        if not hit:
            continue
        node, parent = hit
        box = node.get("absoluteBoundingBox") or {}
        pbox = (parent or {}).get("absoluteBoundingBox") or {}
        entry["layout"] = {
            "layout_mode": node.get("layoutMode"),
            "item_spacing": node.get("itemSpacing"),
            "padding": [node.get(k) for k in ("paddingLeft", "paddingRight", "paddingTop", "paddingBottom")],
            "primary_align": node.get("primaryAxisAlignItems"),
            "counter_align": node.get("counterAxisAlignItems"),
            "sizing": [node.get("layoutSizingHorizontal"), node.get("layoutSizingVertical")],
            "size": [box.get("width"), box.get("height")],
            "offset_in_parent": (
                [round(box["x"] - pbox["x"], 1), round(box["y"] - pbox["y"], 1)]
                if box and pbox else None),
        }
