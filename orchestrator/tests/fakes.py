"""Test doubles. The engine contract is read from the sibling engine/ folder (single source of truth)."""

from pathlib import Path

import yaml

from arm_orchestrator.llm import LLMResponse, ToolCall

ENGINE_CONTRACT_PATH = Path(__file__).resolve().parents[2] / "engine" / "openapi" / "v1.yaml"
CONTRACT = yaml.safe_load(ENGINE_CONTRACT_PATH.read_text())
POST_OP = CONTRACT["paths"]["/v1/decisions/replenishment"]["post"]
EXAMPLE_RESPONSE = POST_OP["responses"]["200"]["content"]["application/json"]["example"]
EXAMPLE_ERROR = POST_OP["responses"]["422"]["content"]["application/json"]["example"]


class FakeLLM:
    """Scripted LLM. Each script step is an LLMResponse or a callable(system, user, tools)."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []

    def converse(self, *, system, user, tools=None, max_tokens=600):
        self.calls.append({"system": system, "user": user, "tools": tools, "max_tokens": max_tokens})
        step = self.script.pop(0)
        return step(system, user, tools) if callable(step) else step


def tool_call(item_query, name="request_replenishment_advice"):
    return LLMResponse(tool_calls=(ToolCall(name, {"item_query": item_query}),))


class FakeEngine:
    def __init__(self, status=200, body=None, error=None):
        self.status = status
        self.body = body
        self.error = error
        self.requests = []

    def evaluate_replenishment(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.status, self.body
