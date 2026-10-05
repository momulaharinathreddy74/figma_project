from unittest.mock import MagicMock, patch
import pytest
from classifier import classify_component, classify_components

@pytest.fixture
def mock_client():
    client = MagicMock()
    return client

def test_classify_component_needs_review(mock_client):
    # Confidence 0.6 < 0.7 -> needs_review = True
    response = MagicMock()
    ans = MagicMock()
    ans.choice = "kpi_card"
    ans.confidence = 0.6
    ans.probabilities = {"kpi_card": 0.6, "other": 0.4}
    ans_struct = MagicMock()
    ans_struct.choice = "single_widget"
    ans_struct.confidence = 0.9
    ans_struct.probabilities = {"single_widget": 0.9, "other": 0.1}
    response.choices = {"component_type": ans, "structure": ans_struct}
    mock_client.system_one.return_value = response

    comp = {"id": "1", "name": "KPI"}
    res = classify_component(comp, mock_client)
    
    assert res["id"] == "1"
    assert res["label"] == "kpi_card"
    assert res["needs_review"] is True
    assert res["confidence"] == 0.6

def test_classify_component_no_review(mock_client):
    # Confidence 0.8 >= 0.7 -> needs_review = False
    response = MagicMock()
    ans = MagicMock()
    ans.choice = "line_chart"
    ans.confidence = 0.8
    ans.probabilities = {"line_chart": 0.8, "other": 0.2}
    ans_struct = MagicMock()
    ans_struct.choice = "single_widget"
    ans_struct.confidence = 0.9
    ans_struct.probabilities = {"single_widget": 0.9, "other": 0.1}
    response.choices = {"component_type": ans, "structure": ans_struct}
    mock_client.system_one.return_value = response

    comp = {"id": "2", "name": "Chart"}
    res = classify_component(comp, mock_client)
    
    assert res["id"] == "2"
    assert res["label"] == "line_chart"
    assert res["needs_review"] is False

@patch("classifier.is_candidate")
@patch("classifier.node_to_jev_state")
@patch("classifier._get_client")
def test_classify_components_order_and_failure(mock_get_client, mock_node_to_jev, mock_is_candidate):
    # 3 components. The 2nd one fails both attempts.
    # Build a fake normalised tree with 3 children.
    fake_children = [
        {"id": "A", "name": "A_name", "_fake": True, "content_preview": ["text"]},
        {"id": "B", "name": "B_name", "_fake": True, "content_preview": ["text"]},
        {"id": "C", "name": "C_name", "_fake": True, "content_preview": ["text"]},
    ]
    fake_tree = {"id": "root", "children": fake_children}

    # is_candidate accepts all three children
    mock_is_candidate.return_value = True

    # node_to_jev_state passes through id and name
    mock_node_to_jev.side_effect = lambda c: {"id": c["id"], "name": c["name"]}

    client = MagicMock()
    mock_get_client.return_value = client

    def side_effect(state, questions, model):
        # We check exactly one call per component.
        assert len(questions) == 2
        assert "component_type" in questions
        assert "structure" in questions

        c_id = state["id"]
        if c_id == "B":
            raise Exception("API error for B")

        resp = MagicMock()
        ans = MagicMock()
        ans.choice = f"{c_id}_label"
        ans.confidence = 0.9
        ans.probabilities = {}
        ans_struct = MagicMock()
        ans_struct.choice = "single_widget"
        ans_struct.confidence = 0.9
        ans_struct.probabilities = {}
        resp.choices = {"component_type": ans, "structure": ans_struct}
        return resp

    client.system_one.side_effect = side_effect

    results = classify_components(fake_tree)

    # Exactly one failure not breaking the others
    assert len(results) == 3

    # Collect by id (frontier order preserved but as_completed is async)
    by_id = {r["id"]: r for r in results}

    assert by_id["A"]["label"] == "A_label"
    assert by_id["A"]["needs_review"] is False

    assert by_id["B"]["label"] is None
    assert by_id["B"]["needs_review"] is True
    assert "error" in by_id["B"]

    assert by_id["C"]["label"] == "C_label"
    assert by_id["C"]["needs_review"] is False

    # B should have been attempted twice (retry once)
    # The client is created per worker, but we mocked _get_client to return the same client
    # total calls = 1 for A + 2 for B (failed) + 1 for C = 4
    assert client.system_one.call_count == 4
