"""LLM access. `LLMClient` is the seam: tests use a scripted fake, production uses Bedrock."""

import os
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
