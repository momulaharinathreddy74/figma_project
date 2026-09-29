import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from typesafe_sdk import TypeSafeClient, Choice

from normalizer import build_jev_state

CONFIDENCE_THRESHOLD = 0.7
MAX_WORKERS = 4
MODEL = "jev-latest"

CRITERIA = {
    "kpi_card":    {"what": "One metric with a label and usually a trend text", "not_for": "Several metrics, or plotted data such as multiple lines or point markers"},
    "kpi_strip":   {"what": "Several metrics side by side in one card, often separated by dividers", "not_for": "A single metric"},
    "line_chart":  {"what": "A plotted trend or area. Either large vector paths, or several line segments joined by ellipse point markers, often with few texts (a title, maybe axis labels)", "not_for": "Rows of text, parallel bars, or a card with one big number"},
    "bar_chart":   {"what": "Several parallel bars whose length or height encodes the value, with labels and values. The state shows several rectangles in a parallel arrangement", "not_for": "Plotted lines, or rows with no bar shapes"},
    "table":       {"what": "A header row of column labels plus repeated rows with three or more values each", "not_for": "Rows with only a label and one value"},
    "ranked_list": {"what": "Repeated rows, each with only a label and one value (percentage or number), usually no header row, often with an icon or flag", "not_for": "Rows with three or more values, a header row of column labels, or bar shapes whose length encodes the value"},
    "sidebar_nav": {"what": "Tall column of menu labels and icons", "not_for": "Data widgets"},
    "other":       {"what": "Logo, avatar, icon, header or anything that is not a data widget"},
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
    instruction = "What kind of dashboard widget is this component?"
    
    # Check if we should hide name in instruction (used by CLI)
    c_id = component.get("id")
    c_name = component.get("name")
    
    if c_name is None:
        instruction = f"What kind of dashboard widget is the item (id {c_id})?"
    else:
        instruction = f"What kind of dashboard widget is the item (id {c_id}, name {c_name})?"
    
    questions = {
        "component_type": Choice(instructions=instruction, criteria=CRITERIA)
    }
    
    response = client.system_one(state=component, questions=questions, model=MODEL)
    ans = response.choices["component_type"]
    
    return {
        "id": c_id,
        "name": c_name,
        "label": ans.choice,
        "confidence": ans.confidence,
        "probabilities": ans.probabilities,
        "needs_review": ans.confidence < CONFIDENCE_THRESHOLD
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
                    "needs_review": True,
                    "error": str(e)
                }

def classify_components(normalized_tree):
    state = build_jev_state(normalized_tree)
    
    results_array = [None] * len(state)
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_index = {executor.submit(_worker, comp): i for i, comp in enumerate(state)}
        for future in as_completed(future_to_index):
            i = future_to_index[future]
            results_array[i] = future.result()
            
    return results_array