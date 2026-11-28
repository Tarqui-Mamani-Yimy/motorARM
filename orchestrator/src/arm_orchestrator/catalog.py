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
SHORT_LABEL = 8  # labels this short are codes ("pe 100"); see _score

_UNITS = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9}
_TEENS = {
    "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16,
    "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiuno": 21, "veintidos": 22,
    "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26, "veintisiete": 27,
    "veintiocho": 28, "veintinueve": 29,
}
_TENS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}
_HUNDREDS = {
    "cien": 100, "ciento": 100, "doscientos": 200, "trescientos": 300, "cuatrocientos": 400,
    "quinientos": 500, "seiscientos": 600, "setecientos": 700, "ochocientos": 800, "novecientos": 900,
}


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


def _parse_spoken_number(tokens: list[str], start: int) -> tuple[int, int] | None:
    """Parse 'doscientos', 'cuarenta y ocho', 'ciento cinco'... Bare units ('dos') are left alone."""
    total, index, hundreds = 0, start, False
    if tokens[index] in _HUNDREDS:
        total, index, hundreds = _HUNDREDS[tokens[index]], index + 1, True
    if index < len(tokens) and tokens[index] in _TEENS:
        return total + _TEENS[tokens[index]], index + 1
    if index < len(tokens) and tokens[index] in _TENS:
        total += _TENS[tokens[index]]
        index += 1
        if index + 1 < len(tokens) and tokens[index] == "y" and tokens[index + 1] in _UNITS:
            total += _UNITS[tokens[index + 1]]
            index += 2
        return total, index
    if hundreds and index < len(tokens) and tokens[index] in _UNITS:
        return total + _UNITS[tokens[index]], index + 1
    return (total, index) if hundreds else None


def _spoken_numbers_to_digits(tokens: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(tokens):
        parsed = _parse_spoken_number(tokens, index)
        if parsed:
            value, index = parsed
            out.append(str(value))
        else:
            out.append(tokens[index])
            index += 1
    return out


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    tokens = re.sub(r"[^a-z0-9]+", " ", text).split()
    return " ".join(_spoken_numbers_to_digits(tokens))


def _score(query: str, label: str) -> float:
    if len(label) <= SHORT_LABEL:
        # A code such as "pe 100" must appear as whole words. Partial matching would let it
        # match inside any text that merely contains "100", for example "100 cajas de carton".
        if f" {label} " in f" {query} ":
            return 100.0
        return float(fuzz.ratio(query, label))
    return float(fuzz.WRatio(query, label))


def resolve_item(query: str, items: list[CatalogItem]) -> Resolution:
    normalized = _normalize(query)
    if not normalized:
        return Resolution("not_found")

    labels_by_item = {
        item.item_id: {_normalize(text) for text in (item.item_name, item.item_id, *item.aliases)}
        for item in items
    }

    # A number in the query ("P-100", "doscientos") is a strong hint: keep only the items that
    # contain it, when any does. Thresholds below still apply, so this cannot force a bad match.
    numbers = {token for token in normalized.split() if token.isdigit()}
    if numbers:
        narrowed = [
            item
            for item in items
            if numbers <= {tok for label in labels_by_item[item.item_id] for tok in label.split()}
        ]
        items = narrowed or items

    scored: list[tuple[float, CatalogItem]] = []
    for item in items:
        labels = labels_by_item[item.item_id]
        if normalized in labels:
            return Resolution("resolved", (item,))
        scored.append((max(_score(normalized, label) for label in labels), item))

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
