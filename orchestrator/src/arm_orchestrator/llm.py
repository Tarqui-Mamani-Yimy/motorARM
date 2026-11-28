"""LLM access. `LLMClient` is the seam: tests use a scripted fake, production uses Bedrock."""

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

DEFAULT_MODEL_ID = "us.anthropic.claude-sonnet-5-5"  # inference profile; the bare model id is not invokable
DEFAULT_REGION = "us-east-1"


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()


class LLMClient(Protocol):
    def converse(
        self,
        *,
        system: str,
        user: str,
        tools: list[dict] | None = None,
        max_tokens: int = 600,
    ) -> LLMResponse: ...


class BedrockLLM:
    def __init__(self, model_id: str | None = None, region: str = DEFAULT_REGION, client=None):
        # ARM_LLM_MODEL_ID lets a deployment switch model without a code change.
        self.model_id = model_id or os.environ.get("ARM_LLM_MODEL_ID") or DEFAULT_MODEL_ID
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=region,
                config=Config(retries={"max_attempts": 5, "mode": "adaptive"}),
            )
        self._client = client

    def converse(
        self,
        *,
        system: str,
        user: str,
        tools: list[dict] | None = None,
        max_tokens: int = 600,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "modelId": self.model_id,
            "system": [{"text": system}],
            "messages": [{"role": "user", "content": [{"text": user}]}],
            "inferenceConfig": {"maxTokens": max_tokens},
        }
        if tools:
            kwargs["toolConfig"] = {"tools": tools}
        output = self._client.converse(**kwargs)
        blocks = output["output"]["message"]["content"]
        text = "".join(block["text"] for block in blocks if "text" in block).strip()
        calls = tuple(
            ToolCall(block["toolUse"]["name"], block["toolUse"]["input"])
            for block in blocks
            if "toolUse" in block
        )
        return LLMResponse(text=text, tool_calls=calls)


DEFAULT_OLLAMA_MODEL = "qwen3:4b-instruct"
DEFAULT_OLLAMA_HOST = "http://localhost:11434"
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _to_ollama_tool(tool: dict) -> dict:
    spec = tool["toolSpec"]
    return {
        "type": "function",
        "function": {
            "name": spec["name"],
            "description": spec.get("description", ""),
            "parameters": spec.get("inputSchema", {}).get("json", {"type": "object", "properties": {}}),
        },
    }


def _tool_arguments(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


class OllamaLLM:
    """Local model served by Ollama. Same `LLMClient` seam as Bedrock, for offline development."""

    def __init__(self, model: str | None = None, host: str | None = None, client=None, timeout: float = 120.0):
        self.model = model or os.environ.get("ARM_LLM_MODEL_ID") or DEFAULT_OLLAMA_MODEL
        if client is None:
            import httpx

            base = host or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST
            client = httpx.Client(base_url=base, timeout=timeout)
        self._client = client

    def converse(
        self,
        *,
        system: str,
        user: str,
        tools: list[dict] | None = None,
        max_tokens: int = 600,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "options": {"num_predict": max_tokens, "temperature": 0},
        }
        if tools:
            payload["tools"] = [_to_ollama_tool(tool) for tool in tools]
        response = self._client.post("/api/chat", json=payload)
        response.raise_for_status()
        message = response.json().get("message", {})
        text = _THINK_BLOCK.sub("", message.get("content") or "").strip()
        calls = tuple(
            ToolCall(call["function"]["name"], _tool_arguments(call["function"].get("arguments")))
            for call in message.get("tool_calls") or []
        )
        return LLMResponse(text=text, tool_calls=calls)


def make_llm(bedrock_client=None) -> LLMClient:
    """Pick the LLM from ARM_LLM_PROVIDER: `bedrock` (default) or `ollama`."""
    provider = os.environ.get("ARM_LLM_PROVIDER", "bedrock").lower()
    if provider == "bedrock":
        return BedrockLLM(client=bedrock_client)
    if provider == "ollama":
        return OllamaLLM()
    raise ValueError(f"ARM_LLM_PROVIDER must be 'bedrock' or 'ollama', got {provider!r}")
