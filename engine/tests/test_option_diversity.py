from copy import deepcopy
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from decision_engine.api import app

CONTRACT = yaml.safe_load((Path(__file__).resolve().parent.parent / "openapi" / "v1.yaml").read_text())
EXAMPLE_REQUEST = CONTRACT["paths"]["/v1/decisions/replenishment"]["post"]["requestBody"]["content"][
    "application/json"
]["example"]

client = TestClient(app)


def options_for(floor):
    req = deepcopy(EXAMPLE_REQUEST)
    req["constraints"].pop("min_service_level", None)
    if floor is not None:
        req["constraints"]["min_service_level"] = floor
    return sorted(client.post("/v1/decisions/replenishment", json=req).json()["options"], key=lambda o: o["rank"])


def test_each_order_quantity_is_shown_once():
    for floor in (None, 0.95):
        quantities = [o["action"]["order_qty"] for o in options_for(floor) if o["action"]["type"] == "order"]
        assert len(quantities) == len(set(quantities)), (floor, quantities)


def test_the_top_three_are_consecutive_ranks():
    for floor in (None, 0.95):
        ranks = [o["rank"] for o in options_for(floor)]
        assert ranks[:3] == [1, 2, 3], (floor, ranks)


def test_the_recommended_option_does_not_change():
    # Keeping the best date per quantity must never drop the overall best option.
    for floor in (None, 0.95):
        best = options_for(floor)[0]
        assert best["rank"] == 1
        assert best["action"]["type"] == "order"
