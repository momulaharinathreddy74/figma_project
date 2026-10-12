"""The converter on the repository's design fixtures: described the way REST describes a node and converted back, a design
gives the same normalizer output and the same extractor rows as the original, and the converter's own output survives
the trip exactly."""
import json
import os

import pytest

from figma_rest import diff_designs, to_plugin_json
from figma_rest.tests.rest_model import to_rest

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fixtures")
DESIGNS = ["design_synthetic.json", "synthetic_dashboard_samples.json", "synthetic_sales_funnel.json"]


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("name", DESIGNS)
def test_the_pipeline_cannot_tell_a_converted_design_from_the_plugin_original(name):
    import regroup
    from ml.extractor import extract_candidates
    from normalizer import normalize_figma_document
    plugin = load(name)
    converted = to_plugin_json(to_rest(plugin))
    assert normalize_figma_document(regroup.prepare(plugin)[0], max_depth=8) == \
        normalize_figma_document(regroup.prepare(converted)[0], max_depth=8)
    assert extract_candidates(plugin, "t") == extract_candidates(converted, "t")


@pytest.mark.parametrize("name", DESIGNS)
def test_converted_output_round_trips_exactly(name):
    converted = to_plugin_json(to_rest(load(name)))
    again = to_plugin_json(to_rest(converted))
    assert again == converted
    d = diff_designs(converted, again)
    assert not (d["only_in_plugin"] or d["only_in_rest"] or d["key_only_plugin"] or d["key_only_rest"] or d["value_diffs"])


@pytest.mark.parametrize("name", DESIGNS)
def test_every_node_and_the_plugins_keys_survive(name):
    plugin = load(name)
    d = diff_designs(plugin, to_plugin_json(to_rest(plugin)))
    assert not d["only_in_plugin"] and not d["only_in_rest"]               # no node lost or invented
    assert not d["key_only_plugin"]                                         # nothing the plugin wrote is dropped
    assert not d["value_diffs"]
