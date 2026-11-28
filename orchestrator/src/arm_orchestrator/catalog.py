"""Resolve what the user said to a real catalog item. Done in code, never by the LLM."""

import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

CONFIDENT = 85  # minimum score to accept a match without asking
MARGIN = 8  # the best match must beat the runner-up by this much
MINIMUM = 60  # below this a candidate is not worth showing
CANDIDATE_WINDOW = 15  # candidates must be this close to the best score
MAX_CANDIDATES = 3


@dataclass(frozen=True)
class CatalogItem:
    item_id: str
    item_name: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Resolution:
    status: str  # "resolved" | "ambiguous" | "not_found"
    candidates: tuple[CatalogItem, ...] = ()

    @property
    def item(self) -> CatalogItem:
        return self.candidates[0]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def resolve_item(query: str, items: list[CatalogItem]) -> Resolution:
    normalized = _normalize(query)
    if not normalized:
        return Resolution("not_found")

    scored: list[tuple[float, CatalogItem]] = []
    for item in items:
        labels = {_normalize(text) for text in (item.item_name, item.item_id, *item.aliases)}
        if normalized in labels:
            return Resolution("resolved", (item,))
        scored.append((max(fuzz.WRatio(normalized, label) for label in labels), item))

    scored.sort(key=lambda entry: -entry[0])
    if not scored or scored[0][0] < MINIMUM:
        return Resolution("not_found")

    best = scored[0][0]
    runner_up = scored[1][0] if len(scored) > 1 else 0
    if best >= CONFIDENT and best - runner_up >= MARGIN:
        return Resolution("resolved", (scored[0][1],))

    floor = max(MINIMUM, best - CANDIDATE_WINDOW)
    candidates = tuple(item for score, item in scored if score >= floor)[:MAX_CANDIDATES]
    return Resolution("ambiguous", candidates)
