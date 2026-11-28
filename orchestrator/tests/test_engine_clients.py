import copy

import httpx

from arm_orchestrator.engine_client import HttpEngineClient, InProcessEngine
from fakes import POST_OP

EXAMPLE_REQUEST = POST_OP["requestBody"]["content"]["application/json"]["example"]


def test_http_client_sends_the_api_key_header_when_configured(monkeypatch):
    seen = {}

    def fake_post(url, json, headers, timeout):
        seen.update(url=url, headers=headers)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "post", fake_post)
    HttpEngineClient("http://engine:8000", api_key="k3y").evaluate_replenishment({"a": 1})
    assert seen["url"] == "http://engine:8000/v1/decisions/replenishment"
    assert seen["headers"]["X-API-Key"] == "k3y"


def test_http_client_sends_no_key_header_by_default(monkeypatch):
    seen = {}

    def fake_post(url, json, headers, timeout):
        seen.update(headers=headers)
        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx, "post", fake_post)
    HttpEngineClient().evaluate_replenishment({})
    assert "X-API-Key" not in seen["headers"]


def test_in_process_engine_answers_a_valid_request():
    status, body = InProcessEngine().evaluate_replenishment(EXAMPLE_REQUEST)
    assert status == 200
    assert body["recommended_option_id"] == "opt-1"


def test_in_process_engine_maps_engine_errors_like_the_http_service():
    request = copy.deepcopy(EXAMPLE_REQUEST)
    request["history"]["weekly_demand"] = request["history"]["weekly_demand"][:4]
    status, body = InProcessEngine().evaluate_replenishment(request)
    assert status == 422
    assert body["error"]["code"] == "INSUFFICIENT_HISTORY"


def test_in_process_engine_maps_invalid_requests_to_422():
    status, body = InProcessEngine().evaluate_replenishment({"nonsense": True})
    assert status == 422
    assert body["error"]["code"] == "INVALID_REQUEST"
