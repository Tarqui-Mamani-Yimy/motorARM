import json

import httpx
import pytest

from arm_orchestrator.llm import BedrockLLM, OllamaLLM, ToolCall, make_llm

TOOL = {
    "toolSpec": {
        "name": "pick",
        "description": "Pick an item.",
        "inputSchema": {"json": {"type": "object", "properties": {"q": {"type": "string"}}}},
    }
}


def client_returning(payload, status=200, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handler), base_url="http://ollama.test")


def test_text_response_is_parsed_and_trimmed():
    llm = OllamaLLM(client=client_returning({"message": {"role": "assistant", "content": "  hola  "}}))
    response = llm.converse(system="s", user="u")
    assert response.text == "hola"
    assert response.tool_calls == ()


def test_reasoning_blocks_are_removed_from_the_text():
    payload = {"message": {"content": "<think>pienso...</think>Respuesta final."}}
    assert OllamaLLM(client=client_returning(payload)).converse(system="s", user="u").text == "Respuesta final."


def test_tool_call_with_object_arguments_is_parsed():
    payload = {"message": {"content": "", "tool_calls": [{"function": {"name": "pick", "arguments": {"q": "pe-200"}}}]}}
    response = OllamaLLM(client=client_returning(payload)).converse(system="s", user="u", tools=[TOOL])
    assert response.tool_calls == (ToolCall("pick", {"q": "pe-200"}),)


def test_tool_call_with_json_string_arguments_is_parsed():
    payload = {"message": {"tool_calls": [{"function": {"name": "pick", "arguments": '{"q": "x"}'}}]}}
    response = OllamaLLM(client=client_returning(payload)).converse(system="s", user="u", tools=[TOOL])
    assert response.tool_calls == (ToolCall("pick", {"q": "x"}),)


def test_a_tool_call_with_unreadable_arguments_becomes_empty_arguments():
    payload = {"message": {"tool_calls": [{"function": {"name": "pick", "arguments": "not json"}}]}}
    response = OllamaLLM(client=client_returning(payload)).converse(system="s", user="u", tools=[TOOL])
    assert response.tool_calls == (ToolCall("pick", {}),)


def test_request_shape_has_messages_options_and_converted_tools():
    seen = []
    llm = OllamaLLM(model="qwen3:4b-instruct", client=client_returning({"message": {"content": "ok"}}, seen=seen))
    llm.converse(system="sys", user="usr", tools=[TOOL], max_tokens=77)
    request = seen[0]
    body = json.loads(request.content)
    assert request.url.path == "/api/chat"
    assert body["model"] == "qwen3:4b-instruct"
    assert body["stream"] is False
    assert body["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]
    assert body["options"]["num_predict"] == 77
    assert body["options"]["temperature"] == 0
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "pick",
                "description": "Pick an item.",
                "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
            },
        }
    ]


def test_without_tools_none_are_sent():
    seen = []
    OllamaLLM(client=client_returning({"message": {"content": "ok"}}, seen=seen)).converse(system="s", user="u")
    assert "tools" not in json.loads(seen[0].content)


def test_http_errors_are_raised_so_the_orchestrator_can_fall_back():
    llm = OllamaLLM(client=client_returning({"error": "model not found"}, status=404))
    with pytest.raises(httpx.HTTPStatusError):
        llm.converse(system="s", user="u")


def test_model_and_host_come_from_environment(monkeypatch):
    monkeypatch.setenv("ARM_LLM_MODEL_ID", "qwen3:8b")
    monkeypatch.setenv("OLLAMA_HOST", "http://gpu-box:11434")
    llm = OllamaLLM()
    assert llm.model == "qwen3:8b"
    assert str(llm._client.base_url).rstrip("/") == "http://gpu-box:11434"


def test_defaults_are_the_local_model_and_the_local_server(monkeypatch):
    monkeypatch.delenv("ARM_LLM_MODEL_ID", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    llm = OllamaLLM()
    assert llm.model == "qwen3:4b-instruct"
    assert str(llm._client.base_url).rstrip("/") == "http://localhost:11434"


def test_factory_defaults_to_bedrock_and_can_select_ollama(monkeypatch):
    monkeypatch.delenv("ARM_LLM_PROVIDER", raising=False)
    assert isinstance(make_llm(bedrock_client=object()), BedrockLLM)
    monkeypatch.setenv("ARM_LLM_PROVIDER", "ollama")
    assert isinstance(make_llm(), OllamaLLM)


def test_factory_rejects_an_unknown_provider(monkeypatch):
    monkeypatch.setenv("ARM_LLM_PROVIDER", "carrier-pigeon")
    with pytest.raises(ValueError, match="ARM_LLM_PROVIDER"):
        make_llm()
