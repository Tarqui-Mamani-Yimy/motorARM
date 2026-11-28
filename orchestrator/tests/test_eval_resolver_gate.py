"""Regression gate on the offline item-matching evaluation (see eval/phrases.jsonl)."""

from arm_orchestrator.erp import FixtureERP
from arm_orchestrator.evaluation import evaluate_resolver, load_phrases, summarize

RESULTS = evaluate_resolver(load_phrases(), FixtureERP().list_items())
SUMMARY = summarize(RESULTS)


def test_overall_matching_accuracy_stays_high():
    correct, total = SUMMARY["ALL"]
    assert correct / total >= 0.95


def test_the_resolver_never_invents_an_item_for_unknown_or_ambiguous_phrases():
    for category in ("not_found", "ambiguous"):
        correct, total = SUMMARY[category]
        assert correct == total, [r.entry["text"] for r in RESULTS if r.entry["category"] == category and not r.correct]
