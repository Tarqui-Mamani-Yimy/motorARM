from arm_orchestrator.catalog import CatalogItem, resolve_item

ITEMS = [
    CatalogItem("PE-200", "Polietileno PE-200"),
    CatalogItem("PE-100", "Polietileno PE-100"),
    CatalogItem("CT-48", "Cinta de embalaje 48mm"),
    CatalogItem("PP-300", "Polipropileno PP-300"),
]


def test_exact_name_resolves():
    result = resolve_item("Polietileno PE-200", ITEMS)
    assert result.status == "resolved"
    assert result.item.item_id == "PE-200"


def test_exact_code_resolves():
    result = resolve_item("pe-200", ITEMS)
    assert result.status == "resolved"
    assert result.item.item_id == "PE-200"


def test_case_and_accents_are_ignored():
    result = resolve_item("CINTA DE EMBALAJE 48MM", ITEMS)
    assert result.status == "resolved"
    assert result.item.item_id == "CT-48"


def test_partial_but_unique_name_resolves():
    result = resolve_item("cinta de embalaje", ITEMS)
    assert result.status == "resolved"
    assert result.item.item_id == "CT-48"


def test_similar_names_are_not_confused():
    result = resolve_item("polipropileno", ITEMS)
    assert result.status == "resolved"
    assert result.item.item_id == "PP-300"


def test_family_name_is_ambiguous_and_lists_the_candidates():
    result = resolve_item("polietileno", ITEMS)
    assert result.status == "ambiguous"
    assert {c.item_id for c in result.candidates} == {"PE-200", "PE-100"}


def test_unknown_item_is_not_found():
    result = resolve_item("zapatos de seguridad", ITEMS)
    assert result.status == "not_found"
    assert result.candidates == ()
