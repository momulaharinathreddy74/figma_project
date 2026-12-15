"""One model call per design: every widget together, so the page shares one domain (PROJECT.md section 22).

The model only DESCRIBES the data (schema.py); it never produces the numbers.  OpenAI SDK, structured JSON, temperature 0.2,
validated with pydantic and retried once.  Provider: OPENAI_API_KEY (model DATA_AI_MODEL, default gpt-4o-mini), otherwise
GROQ_API_KEY through Groq's OpenAI-compatible endpoint (model GROQ_MODEL, default openai/gpt-oss-120b); neither -> MissingKey.
Answers are cached in backend/.cache/mapping/<design id>.json, keyed by the design hash and the classifier version.
The API key is never logged or returned.
"""
import json
import os
import re

from pydantic import ValidationError

from .schema import PageMapping

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".cache", "mapping")
TEMPERATURE = 0.2
LOW_TEXT_CONFIDENCE = 0.55        # a widget with (almost) no text: the model is guessing
MAX_TEXTS, MAX_TEXT_CHARS = 40, 120
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

SYSTEM = """You describe realistic SAMPLE data for the widgets of one dashboard page. You never write the numbers
themselves: a program generates them from your description.

First decide the page's domain (for example "healthcare provider network", "coffee shop sales") from all texts together,
and keep every widget consistent with it. Then, for each DATA widget, give one spec:
- kind "kpi": one headline number (metric_name, unit, value_min, value_max, change_pct_range [low, high] in percent).
- kind "series" with chart "bar" or "line": categories (the labels on the axis, as shown in the texts) OR time_axis
  {granularity, count} for a time series; value_min, value_max for one data point; trend up|down|flat|seasonal.
- kind "donut": segments (the slice names) and unit; shares are made to add up to 100.
- kind "table": columns [{name, type text|number|percent|currency|date, unit}] and row_count.
Leave out decorative widgets (headers, navigation, images, maps, plain text, buttons). Use the visible texts for names,
units, categories and plausible ranges. Widgets that show the same quantity share one metric_id (snake_case); a KPI that is
the total of a chart uses the chart's metric_id. confidence is 0..1: below 0.6 when the widget has little or no text.
assumptions: one short sentence on what you guessed. Use only the widget_ids you are given."""


class MissingKey(RuntimeError):
    """Neither OPENAI_API_KEY nor GROQ_API_KEY is set."""


class InferenceError(ValueError):
    """The model answered invalid JSON twice."""


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------

def provider():
    """-> "openai" | "groq" | None, from which key is set (OpenAI wins)."""
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return None


def model_name(which=None):
    which = which or provider()
    if which == "groq":
        return os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
    return os.getenv("DATA_AI_MODEL") or "gpt-4o-mini"


def _client(which):
    from openai import OpenAI
    if which == "openai":
        return OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    return OpenAI(api_key=os.getenv("GROQ_API_KEY"), base_url=GROQ_BASE_URL)


def _redact(text):
    """Error text without any configured key in it."""
    text = str(text)
    for var in ("OPENAI_API_KEY", "GROQ_API_KEY"):
        key = os.getenv(var)
        if key:
            text = text.replace(key, "***")
    return re.sub(r"(sk|gsk)[-_][A-Za-z0-9_\-*]{8,}", "***", text)


# ---------------------------------------------------------------------------
# Prompt and call
# ---------------------------------------------------------------------------

def mappable(context):
    """The widgets the model is asked about: those with a widget of their own."""
    return [w for w in context["widgets"] if w.get("widget_id")]


def _prompt(context):
    return {
        "design_name": context.get("design_name"), "page_title": context.get("page_title"),
        "widgets": [{"widget_id": w["widget_id"], "label": w["label"], "widget_type": w["widget_type"], "box": w["box"],
                     "texts": [t[:MAX_TEXT_CHARS] for t in w["texts"][:MAX_TEXTS]]} for w in mappable(context)],
    }


def _call(client, which, context, error=None):
    user = json.dumps(_prompt(context), ensure_ascii=False)
    if error:
        user += f"\n\nYour previous answer was invalid: {error}\nAnswer again with corrected JSON."
    schema = PageMapping.model_json_schema()
    system = SYSTEM
    if which == "openai":
        fmt = {"type": "json_schema", "json_schema": {"name": "page_mapping", "schema": schema, "strict": False}}
    else:                      # Groq: json_object works on every model; the schema goes in the prompt
        fmt = {"type": "json_object"}
        system += "\n\nAnswer with one JSON object that matches this JSON schema:\n" + json.dumps(schema)
    resp = client.chat.completions.create(
        model=model_name(which), temperature=TEMPERATURE, response_format=fmt,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return resp.choices[0].message.content or ""


def _letters(texts):
    return [t for t in texts if re.search(r"[^\W\d_]{2,}", t)]


def _check(result: PageMapping, context):
    """Unknown widget ids are an error (the model is asked again); confidence is capped for widgets with little text."""
    by_id = {w["widget_id"]: w for w in mappable(context)}
    unknown = [w.widget_id for w in result.widgets if w.widget_id not in by_id]
    if unknown:
        raise ValueError(f"unknown widget_id(s): {unknown[:5]}")
    for w in result.widgets:
        if len(_letters(by_id[w.widget_id]["texts"])) < 2:
            w.spec.confidence = min(w.spec.confidence, LOW_TEXT_CONFIDENCE)
    return result


def infer_mapping(context, client=None, which=None) -> PageMapping:
    """context (context.build_context) -> PageMapping.  One retry when the answer is not valid."""
    which = which or provider()
    if which is None:
        raise MissingKey("Set OPENAI_API_KEY (or GROQ_API_KEY) in backend/.env to map designs.")
    client = client or _client(which)
    error = None
    for _ in range(2):
        text = _call(client, which, context, error)
        try:
            return _check(PageMapping.model_validate_json(text), context)
        except (ValidationError, ValueError) as e:
            error = _redact(e)[:800]
    raise InferenceError(f"The model answered invalid JSON twice: {error}")


# ---------------------------------------------------------------------------
# Cache: backend/.cache/mapping/<design id>.json
# ---------------------------------------------------------------------------

def _path(design_id):
    return os.path.join(CACHE_DIR, re.sub(r"[^0-9A-Za-z_-]", "_", str(design_id)) + ".json")


def cache_key(design_hash, classifier_version):
    return f"{design_hash}:{classifier_version}"


def load_cached(design_id, key):
    """-> PageMapping or None (no file, unreadable, or written for another design hash / classifier version)."""
    try:
        with open(_path(design_id), encoding="utf-8") as f:
            entry = json.load(f)
        if entry.get("key") != key:
            return None
        return PageMapping.model_validate(entry["result"])
    except (OSError, ValueError, KeyError, ValidationError):
        return None


def store_cached(design_id, key, result: PageMapping, which=None):
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = _path(design_id)
    entry = {"design_id": str(design_id), "key": key, "provider": which or provider(), "model": model_name(which),
             "result": result.model_dump(mode="json")}
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def mapping_for(design_id, context, key, refresh=False, client=None):
    """-> (PageMapping, "cached" | "fresh").  refresh=True ignores the cache (the new answer replaces it)."""
    if not refresh:
        hit = load_cached(design_id, key)
        if hit is not None:
            return hit, "cached"
    which = provider()
    result = infer_mapping(context, client=client, which=which)
    store_cached(design_id, key, result, which)
    return result, "fresh"


def load_cached_any(design_id):
    """The cached answer whatever its key (for showing the domain); None when there is none."""
    try:
        with open(_path(design_id), encoding="utf-8") as f:
            return PageMapping.model_validate(json.load(f)["result"])
    except (OSError, ValueError, KeyError, ValidationError):
        return None
