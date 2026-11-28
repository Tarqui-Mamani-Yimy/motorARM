import pytest

from arm_orchestrator.guard import allowed_numbers, parse_number, unknown_numbers
from fakes import EXAMPLE_RESPONSE


@pytest.mark.parametrize(
    "token,expected",
    [
        ("92", 92),
        ("0,92", 0.92),
        ("98,7", 98.7),
        ("4.100", 4100),
        ("11.800", 11800),
        ("1.530,75", 1530.75),
        ("1,530.75", 1530.75),
        ("0.92", 0.92),
        ("2026", 2026),
    ],
)
def test_parse_number_handles_spanish_and_english_formats(token, expected):
    assert parse_number(token) == pytest.approx(expected)


def test_numbers_present_in_the_response_are_allowed():
    allowed = allowed_numbers(EXAMPLE_RESPONSE)
    text = "Pedir 350 unidades. Probabilidad 92% y costo 4.100,00 USD."
    assert unknown_numbers(text, allowed) == []


def test_percentage_is_derived_from_the_probability():
    allowed = allowed_numbers(EXAMPLE_RESPONSE)
    assert unknown_numbers("Hay un 92 % de probabilidad.", allowed) == []
    assert unknown_numbers("Hay un 41% de probabilidad.", allowed) == []


def test_an_invented_number_is_flagged():
    allowed = allowed_numbers(EXAMPLE_RESPONSE)
    assert unknown_numbers("Pedir 360 unidades.", allowed) == ["360"]
    assert unknown_numbers("Probabilidad de 95%.", allowed) == ["95"]


def test_date_components_are_allowed():
    allowed = allowed_numbers(EXAMPLE_RESPONSE)
    assert unknown_numbers("El 3 de diciembre de 2026, o 03/12/2026.", allowed) == []


def test_numbers_inside_item_labels_are_allowed_only_when_provided():
    allowed = allowed_numbers(EXAMPLE_RESPONSE)
    assert unknown_numbers("Perno PX-777", allowed) == ["777"]
    allowed = allowed_numbers(EXAMPLE_RESPONSE, extra_texts=["Perno PX-777"])
    assert unknown_numbers("Perno PX-777", allowed) == []
