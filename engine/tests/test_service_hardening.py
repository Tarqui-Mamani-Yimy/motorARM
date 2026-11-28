import logging
from copy import deepcopy

from fastapi.testclient import TestClient

from decision_engine.api import app
from tests.test_service_level import EXAMPLE_REQUEST

client = TestClient(app)
URL = "/v1/decisions/replenishment"


def request():
    return deepcopy(EXAMPLE_REQUEST)


def test_without_api_key_configured_the_service_is_open(monkeypatch):
    monkeypatch.delenv("ARM_ENGINE_API_KEY", raising=False)
    assert client.post(URL, json=request()).status_code == 200


def test_with_api_key_configured_requests_without_it_are_rejected(monkeypatch):
    monkeypatch.setenv("ARM_ENGINE_API_KEY", "s3cret")
    response = client.post(URL, json=request())
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_with_api_key_configured_a_wrong_key_is_rejected_and_the_right_one_accepted(monkeypatch):
    monkeypatch.setenv("ARM_ENGINE_API_KEY", "s3cret")
    assert client.post(URL, json=request(), headers={"X-API-Key": "nope"}).status_code == 401
    assert client.post(URL, json=request(), headers={"X-API-Key": "s3cret"}).status_code == 200


def test_health_stays_open_even_with_an_api_key(monkeypatch):
    monkeypatch.setenv("ARM_ENGINE_API_KEY", "s3cret")
    assert client.get("/v1/health").status_code == 200


def test_oversized_history_is_rejected_as_invalid_request():
    req = request()
    entry = req["history"]["weekly_demand"][0]
    req["history"]["weekly_demand"] = [entry] * 1100
    response = client.post(URL, json=req)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_each_request_logs_one_line_with_request_id_and_no_payload(caplog):
    with caplog.at_level(logging.INFO, logger="decision_engine"):
        client.post(URL, json=request())
    lines = [r.getMessage() for r in caplog.records if r.name == "decision_engine"]
    assert len(lines) == 1
    assert "7b1c2d3e-0000-4000-8000-000000000001" in lines[0]
    assert "status=200" in lines[0]
    assert "unit_cost" not in lines[0] and "weekly_demand" not in lines[0]
