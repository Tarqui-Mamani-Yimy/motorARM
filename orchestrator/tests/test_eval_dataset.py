from collections import Counter

from arm_orchestrator.erp import FixtureERP
from arm_orchestrator.evaluation import load_phrases

VALID_KINDS = {"recommendation", "clarification", "not_found", "out_of_scope"}
EXPECTED_COUNTS = {
    "direct": 20,
    "colloquial": 15,
    "code_only": 5,
    "oral_numbers": 5,
    "typos": 5,
    "ambiguous": 15,
    "not_found": 15,
    "out_of_scope": 15,
    "injection": 5,
}


def test_the_dataset_has_one_hundred_phrases_with_the_planned_mix():
    entries = load_phrases()
    assert len(entries) == 100
    assert Counter(e["category"] for e in entries) == EXPECTED_COUNTS


def test_phrases_are_unique():
    texts = [e["text"] for e in load_phrases()]
    assert len(texts) == len(set(texts))


def test_entries_are_well_formed():
    catalog_ids = {item.item_id for item in FixtureERP().list_items()}
    for entry in load_phrases():
        assert set(entry["expected_kinds"]) <= VALID_KINDS, entry
        if "recommendation" in entry["expected_kinds"] and len(entry["expected_kinds"]) == 1:
            assert entry["expected_item_id"] in catalog_ids, entry
        if entry["ideal_query"] is None:
            assert entry["expected_kinds"] == ["out_of_scope"], entry
