from typing import Protocol

import httpx


class EngineClient(Protocol):
    def evaluate_replenishment(self, request: dict) -> tuple[int, dict]:
        """Return (http status, JSON body)."""
        ...


class HttpEngineClient:
    def __init__(self, base_url: str = "http://localhost:8000", timeout: float = 30.0, api_key: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.api_key = api_key

    def evaluate_replenishment(self, request: dict) -> tuple[int, dict]:
        headers = {"X-API-Key": self.api_key} if self.api_key else {}
        response = httpx.post(
            f"{self.base_url}/v1/decisions/replenishment",
            json=request,
            headers=headers,
            timeout=self.timeout,
        )
        return response.status_code, response.json()


class InProcessEngine:
    """Calls the engine library directly, with the same status/body mapping as its HTTP service.

    For local development only: production talks to the engine service over HTTP.
    """

    def evaluate_replenishment(self, request: dict) -> tuple[int, dict]:
        from decision_engine.errors import EngineError
        from decision_engine.models import ReplenishmentRequest
        from decision_engine.service import evaluate_replenishment
        from pydantic import ValidationError

        try:
            parsed = ReplenishmentRequest.model_validate(request)
        except ValidationError as exc:
            errors = [{"loc": [str(part) for part in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
            body = {
                "error": {
                    "code": "INVALID_REQUEST",
                    "message": "The request body does not match the contract.",
                    "details": {"errors": errors},
                }
            }
            return 422, body
        try:
            return 200, evaluate_replenishment(parsed)
        except EngineError as exc:
            return exc.status_code, exc.to_body()
