from typing import Protocol

import httpx


class EngineClient(Protocol):
    def evaluate_replenishment(self, request: dict) -> tuple[int, dict]:
        """Return (http status, JSON body)."""
        ...


class HttpEngineClient:
    def __init__(self, base_url: str = "http://localhost:8000", timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def evaluate_replenishment(self, request: dict) -> tuple[int, dict]:
        response = httpx.post(
            f"{self.base_url}/v1/decisions/replenishment", json=request, timeout=self.timeout
        )
        return response.status_code, response.json()
