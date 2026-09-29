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
    response.choices = {"component_type": ans}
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
    response.choices = {"component_type": ans}
    mock_client.system_one.return_value = response

    comp = {"id": "2", "name": "Chart"}
    res = classify_component(comp, mock_client)
    
    assert res["id"] == "2"
    assert res["label"] == "line_chart"
    assert res["needs_review"] is False

@patch("classifier.build_jev_state")
@patch("classifier._get_client")
def test_classify_components_order_and_failure(mock_get_client, mock_build):
    # 3 components. The 2nd one fails both attempts.
    state = [
        {"id": "A", "name": "A_name"},
        {"id": "B", "name": "B_name"},
        {"id": "C", "name": "C_name"},
    ]
    mock_build.return_value = state
    
    client = MagicMock()
    mock_get_client.return_value = client
    
    def side_effect(state, questions, model):
        # We check exactly one call per component.
        assert len(questions) == 1
        assert "component_type" in questions
        
        c_id = state["id"]
        if c_id == "B":
            raise Exception("API error for B")
            
        resp = MagicMock()
        ans = MagicMock()
        ans.choice = f"{c_id}_label"
        ans.confidence = 0.9
        ans.probabilities = {}
        resp.choices = {"component_type": ans}
        return resp

    client.system_one.side_effect = side_effect
    
    # We pass a dummy normalized tree
    results = classify_components({})
    
    # Exactly one failure not breaking the others
    assert len(results) == 3
    
    # Output order matches input order
    assert results[0]["id"] == "A"
    assert results[0]["label"] == "A_label"
    assert results[0]["needs_review"] is False
    
    assert results[1]["id"] == "B"
    assert results[1]["label"] is None
    assert results[1]["needs_review"] is True
    assert "error" in results[1]
    
    assert results[2]["id"] == "C"
    assert results[2]["label"] == "C_label"
    assert results[2]["needs_review"] is False
    
    # B should have been attempted twice (retry once)
    # The client is created per worker, but we mocked _get_client to return the same client
    # total calls = 1 for A + 2 for B (failed) + 1 for C = 4
    assert client.system_one.call_count == 4
