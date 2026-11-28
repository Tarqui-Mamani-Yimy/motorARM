from copy import deepcopy
from pathlib import Path

import jsonschema
import yaml
from fastapi.testclient import TestClient

from decision_engine.api import app

CONTRACT = yaml.safe_load((Path(__file__).resolve().parent.parent / "openapi" / "v1.yaml").read_text())
POST_OP = CONTRACT["paths"]["/v1/decisions/replenishment"]["post"]
EXAMPLE_REQUEST = POST_OP["requestBody"]["content"]["application/json"]["example"]

client = TestClient(app)
FLOOR = 0.95


def make_request(floor=None):
    req = deepcopy(EXAMPLE_REQUEST)
    req["constraints"].pop("min_service_level", None)
    if floor is not None:
        req["constraints"]["min_service_level"] = floor
    return req


def post(req):
    return client.post("/v1/decisions/replenishment", json=req)


def by_rank(body):
    return sorted(body["options"], key=lambda o: o["rank"])


def service(option):
    return option["metrics"]["probability_no_stockout"]


def cost(option):
    return option["metrics"]["expected_total_cost"]


def validate_contract(schema_name, instance):
    schema = {"$ref": f"#/components/schemas/{schema_name}", "components": CONTRACT["components"]}
    jsonschema.Draft202012Validator(schema).validate(instance)


def test_contract_declares_min_service_level():
    props = CONTRACT["components"]["schemas"]["ReplenishmentRequest"]["properties"]
    constraints = props["constraints"]["properties"]
    assert constraints["min_service_level"]["minimum"] == 0
    assert constraints["min_service_level"]["maximum"] == 1


def test_floor_changes_a_low_service_recommendation_into_one_that_meets_it():
    without_floor = by_rank(post(make_request()).json())[0]
    with_floor = by_rank(post(make_request(FLOOR)).json())[0]
    assert service(without_floor) < FLOOR
    assert service(with_floor) >= FLOOR


def test_no_warning_when_the_floor_is_met():
    warnings = post(make_request(FLOOR)).json()["warnings"]
    assert "SERVICE_LEVEL_NOT_ACHIEVABLE" not in warnings


def test_options_meeting_the_floor_rank_before_those_that_do_not():
    options = by_rank(post(make_request(FLOOR)).json())
    flags = [service(o) >= FLOOR for o in options]
    assert flags[0] is True
    assert flags == sorted(flags, reverse=True)


def test_options_meeting_the_floor_are_ordered_by_cost():
    options = by_rank(post(make_request(FLOOR)).json())
    costs = [cost(o) for o in options if service(o) >= FLOOR]
    assert costs == sorted(costs)


def test_unachievable_floor_still_answers_with_a_warning():
    req = make_request(1.0)
    req["current_state"] = {"on_hand": 0, "on_order": []}
    req["history"]["lead_time_days_samples"] = [20, 25]
    response = post(req)
    assert response.status_code == 200
    body = response.json()
    validate_contract("ReplenishmentResponse", body)
    assert "SERVICE_LEVEL_NOT_ACHIEVABLE" in body["warnings"]
    best = by_rank(body)[0]
    assert service(best) == max(service(o) for o in body["options"])


def test_floor_of_zero_changes_nothing():
    baseline = post(make_request()).json()
    with_zero = post(make_request(0.0)).json()
    baseline.pop("generated_at")
    with_zero.pop("generated_at")
    assert baseline == with_zero


def test_floor_outside_zero_to_one_is_invalid():
    for bad in (1.2, -0.1):
        response = post(make_request(bad))
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_REQUEST"
