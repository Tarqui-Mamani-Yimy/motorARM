from copy import deepcopy
from datetime import date, timedelta

from fastapi.testclient import TestClient

from decision_engine.api import app
from tests.test_service_level import EXAMPLE_REQUEST

client = TestClient(app)


def low_stock_request(floor=0.95):
    """120 units on hand, ~48/week demand, nothing on order: 8 weeks of cover cannot last 12 weeks."""
    req = deepcopy(EXAMPLE_REQUEST)
    req["current_state"] = {"on_hand": 120, "reserved": 0, "on_order": []}
    start = date(2026, 11, 28) - timedelta(weeks=26)
    quantities = [46, 50, 48, 47, 51, 49, 45, 52, 48, 50, 47, 49, 48]
    req["history"]["weekly_demand"] = [
        {"week_start": (start + timedelta(weeks=i)).isoformat(), "qty": quantities[i % len(quantities)]}
        for i in range(26)
    ]
    req["constraints"] = {"min_order_qty": 10, "order_multiple": 10, "min_service_level": floor}
    return req


def test_a_low_stock_item_has_an_option_that_reaches_the_service_floor():
    body = client.post("/v1/decisions/replenishment", json=low_stock_request()).json()
    best = sorted(body["options"], key=lambda o: o["rank"])[0]
    assert "SERVICE_LEVEL_NOT_ACHIEVABLE" not in body["warnings"]
    assert best["metrics"]["probability_no_stockout"] >= 0.95


def test_the_recommended_order_is_large_enough_to_cover_the_horizon():
    body = client.post("/v1/decisions/replenishment", json=low_stock_request()).json()
    best = sorted(body["options"], key=lambda o: o["rank"])[0]
    mean = body["assumptions"]["forecast_weekly_demand_mean"]
    assert 120 + best["action"]["order_qty"] >= 12 * mean
