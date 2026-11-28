from arm_orchestrator.llm import BedrockLLM, ToolCall


class StubClient:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def converse(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def text_response(text):
    return {"output": {"message": {"content": [{"text": text}]}}}


def test_text_response_is_parsed_and_trimmed():
    llm = BedrockLLM(client=StubClient(text_response("  hola  ")))
    response = llm.converse(system="s", user="u")
    assert response.text == "hola"
    assert response.tool_calls == ()


def test_tool_use_is_parsed():
    content = [{"toolUse": {"toolUseId": "t1", "name": "x", "input": {"a": 1}}}]
    llm = BedrockLLM(client=StubClient({"output": {"message": {"content": content}}}))
    assert llm.converse(system="s", user="u").tool_calls == (ToolCall("x", {"a": 1}),)


def test_the_model_can_be_overridden_by_environment(monkeypatch):
    monkeypatch.setenv("ARM_LLM_MODEL_ID", "us.anthropic.claude-haiku-5-5")
    assert BedrockLLM(client=StubClient(text_response("ok"))).model_id == "us.anthropic.claude-haiku-5-5"
    assert BedrockLLM(model_id="explicit", client=StubClient(text_response("ok"))).model_id == "explicit"


def test_request_shape_uses_the_inference_profile_and_an_explicit_max_tokens(monkeypatch):
    monkeypatch.delenv("ARM_LLM_MODEL_ID", raising=False)
    stub = StubClient(text_response("ok"))
    BedrockLLM(client=stub).converse(system="s", user="u", max_tokens=123)
    assert stub.kwargs["modelId"] == "us.anthropic.claude-sonnet-5-5"
    assert stub.kwargs["system"] == [{"text": "s"}]
    assert stub.kwargs["messages"] == [{"role": "user", "content": [{"text": "u"}]}]
    assert stub.kwargs["inferenceConfig"]["maxTokens"] == 123
    assert "toolConfig" not in stub.kwargs


def test_tools_are_forwarded():
    stub = StubClient(text_response("ok"))
    tools = [{"toolSpec": {"name": "x"}}]
    BedrockLLM(client=stub).converse(system="s", user="u", tools=tools)
    assert stub.kwargs["toolConfig"] == {"tools": tools}
