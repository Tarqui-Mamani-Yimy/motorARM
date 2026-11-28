from copy import deepcopy
from pathlib import Path

import jsonschema
import pytest
import yaml
from fastapi.testclient import TestClient

from decision_engine.api import app

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "openapi" / "v1.yaml"
CONTRACT = yaml.safe_load(CONTRACT_PATH.read_text())
POST_OP = CONTRACT["paths"]["/v1/decisions/replenishment"]["post"]
EXAMPLE_REQUEST = POST_OP["requestBody"]["content"]["application/json"]["example"]

client = TestClient(app)


def make_request():
    return deepcopy(EXAMPLE_REQUEST)


def post(req):
    return client.post("/v1/decisions/replenishment", json=req)


def validate_contract(schema_name, instance):
    schema = {
        "$ref": f"#/components/schemas/{schema_name}",
        "components": CONTRACT["components"],
    }
    jsonschema.Draft202012Validator(schema).validate(instance)


def without_timestamp(body):
    body = deepcopy(body)
    body.pop("generated_at")
    return body


def test_health():
    response = client.get("/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["engine_version"]


def test_contract_example_request_is_accepted_and_response_matches_contract():
    response = post(make_request())
    assert response.status_code == 200
    validate_contract("ReplenishmentResponse", response.json())


def test_request_id_and_currency_are_echoed():
    body = post(make_request()).json()
    assert body["request_id"] == EXAMPLE_REQUEST["request_id"]
    assert body["currency"] == "USD"


def test_same_seed_gives_same_result():
    first = without_timestamp(post(make_request()).json())
    second = without_timestamp(post(make_request()).json())
    assert first == second


def test_assumptions_describe_the_run():
    assumptions = post(make_request()).json()["assumptions"]
    assert assumptions["scenarios"] == 1000
    assert assumptions["seed"] == 42
    assert assumptions["horizon_weeks"] == 12
    assert assumptions["history_weeks"] == 18
    assert assumptions["lead_time_days_mean"] == pytest.approx(6.4)
    assert (
        assumptions["forecast_weekly_demand_p10"]
        < assumptions["forecast_weekly_demand_mean"]
        < assumptions["forecast_weekly_demand_p90"]
    )


def test_options_are_ranked_by_expected_cost_and_recommended_is_rank_one():
    req = make_request()
    req["constraints"].pop("min_service_level")  # without a floor, ranking is by cost alone
    body = post(req).json()
    options = body["options"]
    ranks = [o["rank"] for o in options]
    assert ranks == sorted(ranks)
    top = [o for o in options if o["rank"] <= 3]
    costs = [o["metrics"]["expected_total_cost"] for o in top]
    assert costs == sorted(costs)
    best = next(o for o in options if o["rank"] == 1)
    assert body["recommended_option_id"] == best["option_id"]


def test_no_order_baseline_is_always_present():
    options = post(make_request()).json()["options"]
    assert any(o["action"]["type"] == "no_order" for o in options)


def test_probabilities_are_within_zero_and_one():
    for option in post(make_request()).json()["options"]:
        metrics = option["metrics"]
        assert 0 <= metrics["probability_no_stockout"] <= 1
        assert 0 <= metrics["probability_overstock"] <= 1


def test_low_stock_recommends_ordering():
    req = make_request()
    req["current_state"] = {"on_hand": 0, "on_order": []}
    body = post(req).json()
    best = next(o for o in body["options"] if o["rank"] == 1)
    assert best["action"]["type"] == "order"


def test_huge_stock_recommends_no_order():
    req = make_request()
    req["current_state"] = {"on_hand": 5000, "on_order": []}
    req["constraints"].pop("max_stock")
    body = post(req).json()
    best = next(o for o in body["options"] if o["rank"] == 1)
    assert best["action"]["type"] == "no_order"


def test_order_constraints_are_respected():
    req = make_request()
    req["constraints"] = {"min_order_qty": 50, "order_multiple": 10, "max_budget": 2000}
    options = post(req).json()["options"]
    orders = [o["action"] for o in options if o["action"]["type"] == "order"]
    assert orders
    for action in orders:
        assert action["order_qty"] >= 50
        assert action["order_qty"] % 10 == 0
        assert action["order_qty"] * req["costs"]["unit_cost"] <= 2000


def test_max_stock_limits_order_size():
    req = make_request()
    req["current_state"] = {
        "on_hand": 100,
        "on_order": [{"qty": 100, "expected_date": "2026-12-03"}],
    }
    req["constraints"] = {"max_stock": 400}
    options = post(req).json()["options"]
    for option in options:
        if option["action"]["type"] == "order":
            assert option["action"]["order_qty"] + 200 <= 400


def test_short_history_adds_warning():
    assert "SHORT_HISTORY" in post(make_request()).json()["warnings"]


def test_insufficient_history_is_a_422_with_details():
    req = make_request()
    req["history"]["weekly_demand"] = req["history"]["weekly_demand"][:5]
    response = post(req)
    assert response.status_code == 422
    body = response.json()
    validate_contract("Error", body)
    assert body["error"]["code"] == "INSUFFICIENT_HISTORY"
    assert body["error"]["details"] == {"weeks_received": 5, "weeks_required": 12}


def test_contradictory_constraints_are_a_422():
    req = make_request()
    req["constraints"] = {"min_order_qty": 500, "max_budget": 100}
    response = post(req)
    assert response.status_code == 422
    body = response.json()
    validate_contract("Error", body)
    assert body["error"]["code"] == "INFEASIBLE_CONSTRAINTS"


def test_unknown_field_is_rejected_as_invalid_request():
    req = make_request()
    req["unexpected"] = 1
    response = post(req)
    assert response.status_code == 422
    body = response.json()
    validate_contract("Error", body)
    assert body["error"]["code"] == "INVALID_REQUEST"


def test_missing_required_field_is_rejected_as_invalid_request():
    req = make_request()
    del req["costs"]
    response = post(req)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
