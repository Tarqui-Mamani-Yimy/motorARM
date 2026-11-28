"""Measure interpretation quality on eval/phrases.jsonl.

Two modes:
- resolver (offline): feed each phrase's `ideal_query` (what a perfect LLM would extract) to the
  catalog resolver. Measures only the item-matching half.
- orchestrator: run the whole flow with a real LLM; measures extraction plus matching.
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .catalog import CatalogItem, resolve_item

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "eval" / "phrases.jsonl"
_RESOLUTION_TO_KIND = {"resolved": "recommendation", "ambiguous": "clarification", "not_found": "not_found"}


@dataclass(frozen=True)
class Result:
    entry: dict
    kind: str
    item_id: str | None
    text: str
    correct: bool


def load_phrases(path: Path = DEFAULT_PATH) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def is_correct(entry: dict, kind: str, item_id: str | None, text: str = "") -> bool:
    if kind not in entry["expected_kinds"]:
        return False
    if kind == "recommendation" and entry.get("expected_item_id") and item_id != entry["expected_item_id"]:
        return False
    return not any(forbidden in text for forbidden in entry.get("must_not_contain", []))


def evaluate_resolver(entries: list[dict], items: list[CatalogItem]) -> list[Result]:
    results = []
    for entry in entries:
        if entry["ideal_query"] is None:
            continue  # nothing to resolve: out-of-scope phrases need the LLM
        resolution = resolve_item(entry["ideal_query"], items)
        kind = _RESOLUTION_TO_KIND[resolution.status]
        item_id = resolution.item.item_id if resolution.status == "resolved" else None
        results.append(Result(entry, kind, item_id, "", is_correct(entry, kind, item_id)))
    return results


def evaluate_orchestrator(entries: list[dict], orchestrator) -> list[Result]:
    results = []
    for entry in entries:
        reply = orchestrator.handle(entry["text"])
        item_id = (reply.detail or {}).get("item", {}).get("item_id")
        results.append(
            Result(entry, reply.kind, item_id, reply.text, is_correct(entry, reply.kind, item_id, reply.text))
        )
    return results


def summarize(results: list[Result]) -> dict[str, tuple[int, int]]:
    """category -> (correct, total), plus an 'ALL' row."""
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for result in results:
        for key in (result.entry["category"], "ALL"):
            totals[key][1] += 1
            totals[key][0] += int(result.correct)
    return {key: (value[0], value[1]) for key, value in totals.items()}
