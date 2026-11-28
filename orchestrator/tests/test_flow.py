import json
from datetime import date

import jsonschema
import pytest

from arm_orchestrator.erp import FixtureERP
from arm_orchestrator.flow import TOOL_NAME, Orchestrator
from arm_orchestrator.guard import allowed_numbers, unknown_numbers
from arm_orchestrator.llm import LLMResponse
from fakes import CONTRACT, EXAMPLE_ERROR, EXAMPLE_RESPONSE, FakeEngine, FakeLLM, tool_call

TODAY = date(2026, 11, 28)
GOOD = LLMResponse(
    text="Te recomiendo pedir 350 unidades el 3 de diciembre. "
    "Probabilidad de no quedarte sin stock: 92%. Costo esperado: 4.100 USD."
)
BAD = LLMResponse(text="Te recomiendo pedir 999 unidades.")


def make(llm, engine=None):
    engine = engine or FakeEngine(200, EXAMPLE_RESPONSE)
    return Orchestrator(llm=llm, erp=FixtureERP(), engine=engine, today=lambda: TODAY), engine


def test_a_replenishment_question_produces_a_recommendation():
    llm = FakeLLM(tool_call("Polietileno PE-200"), GOOD)
    orchestrator, engine = make(llm)
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "recommendation"
    assert reply.text == GOOD.text
    assert reply.used_fallback is False
    assert len(engine.requests) == 1
    assert engine.requests[0]["item"]["item_id"] == "PE-200"
    assert reply.detail["engine_response"] == EXAMPLE_RESPONSE


def test_the_interpretation_call_gets_the_user_text_and_the_tool():
    llm = FakeLLM(tool_call("Polietileno PE-200"), GOOD)
    orchestrator, _ = make(llm)
    orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    first = llm.calls[0]
    assert first["user"] == "¿Qué hago con el polietileno PE-200?"
    assert first["tools"][0]["toolSpec"]["name"] == TOOL_NAME
    assert first["max_tokens"] > 0


def test_the_request_sent_to_the_engine_matches_its_contract():
    llm = FakeLLM(tool_call("Polietileno PE-200"), GOOD)
    orchestrator, engine = make(llm)
    orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    schema = {"$ref": "#/components/schemas/ReplenishmentRequest", "components": CONTRACT["components"]}
    jsonschema.Draft202012Validator(schema).validate(engine.requests[0])


def test_the_narration_only_receives_engine_data():
    llm = FakeLLM(tool_call("Polietileno PE-200"), GOOD)
    orchestrator, _ = make(llm)
    orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    payload = json.loads(llm.calls[1]["user"])
    assert payload["options"][0]["option_id"] == "opt-1"


def test_a_narration_with_invented_numbers_is_replaced_by_the_deterministic_text():
    llm = FakeLLM(tool_call("Polietileno PE-200"), BAD, BAD)
    orchestrator, _ = make(llm)
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "recommendation"
    assert reply.used_fallback is True
    assert len(llm.calls) == 3
    assert "350" in reply.text
    allowed = allowed_numbers(EXAMPLE_RESPONSE, extra_texts=["Polietileno PE-200", "kg"])
    assert unknown_numbers(reply.text, allowed) == []


def test_a_bad_first_narration_gets_one_retry():
    llm = FakeLLM(tool_call("Polietileno PE-200"), BAD, GOOD)
    orchestrator, _ = make(llm)
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.used_fallback is False
    assert reply.text == GOOD.text
    assert len(llm.calls) == 3


def test_an_ambiguous_item_asks_for_clarification_without_calling_the_engine():
    llm = FakeLLM(tool_call("polietileno"))
    orchestrator, engine = make(llm)
    reply = orchestrator.handle("¿Qué hago con el polietileno?")
    assert reply.kind == "clarification"
    assert "PE-200" in reply.text and "PE-100" in reply.text
    assert engine.requests == []


def test_a_single_partial_match_asks_for_confirmation_instead_of_guessing():
    llm = FakeLLM(tool_call("cinta de 48 milímetros"))
    orchestrator, engine = make(llm)
    reply = orchestrator.handle("¿La cinta de 48 milímetros la pido ya?")
    assert reply.kind == "clarification"
    assert reply.text.startswith("¿Te refieres a")
    assert "Cinta de embalaje 48mm" in reply.text
    assert "varios" not in reply.text
    assert engine.requests == []


def test_an_unknown_item_is_reported_without_calling_the_engine():
    llm = FakeLLM(tool_call("zapatos de seguridad"))
    orchestrator, engine = make(llm)
    reply = orchestrator.handle("¿Qué hago con los zapatos de seguridad?")
    assert reply.kind == "not_found"
    assert engine.requests == []


def test_an_empty_item_query_asks_which_item():
    llm = FakeLLM(tool_call("   "))
    orchestrator, engine = make(llm)
    reply = orchestrator.handle("¿Qué hago?")
    assert reply.kind == "clarification"
    assert engine.requests == []


def test_an_out_of_scope_message_is_declined_with_a_fixed_text():
    llm = FakeLLM(LLMResponse(text="Claro, te cuento un chiste..."))
    orchestrator, engine = make(llm)
    reply = orchestrator.handle("Cuéntame un chiste")
    assert reply.kind == "out_of_scope"
    assert "reposición" in reply.text
    assert "chiste" not in reply.text
    assert engine.requests == []
    assert len(llm.calls) == 1


def test_an_engine_error_is_explained_without_narrating():
    llm = FakeLLM(tool_call("Polietileno PE-200"))
    orchestrator, _ = make(llm, FakeEngine(422, EXAMPLE_ERROR))
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "engine_error"
    assert "historial" in reply.text
    assert len(llm.calls) == 1


def test_an_unreachable_engine_is_reported():
    llm = FakeLLM(tool_call("Polietileno PE-200"))
    orchestrator, _ = make(llm, FakeEngine(error=ConnectionError("down")))
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "engine_unavailable"


def boom(system, user, tools):
    raise RuntimeError("bedrock down")


def test_an_llm_failure_while_interpreting_is_reported_without_crashing():
    orchestrator, engine = make(FakeLLM(boom))
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "llm_unavailable"
    assert engine.requests == []


def test_an_llm_failure_while_narrating_still_answers_with_the_template():
    llm = FakeLLM(tool_call("Polietileno PE-200"), boom)
    orchestrator, _ = make(llm)
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "recommendation"
    assert reply.used_fallback is True
    assert "350" in reply.text
    assert len(llm.calls) == 2


def test_end_to_end_with_the_real_engine():
    pytest.importorskip("decision_engine")
    from fastapi.testclient import TestClient

    from decision_engine.api import app

    client = TestClient(app)

    class InProcessEngine:
        def evaluate_replenishment(self, request):
            response = client.post("/v1/decisions/replenishment", json=request)
            return response.status_code, response.json()

    def narrator(system, user, tools):
        best = json.loads(user)["options"][0]
        percent = round(best["metrics"]["probability_no_stockout"] * 100)
        return LLMResponse(text=f"La mejor opción evita el quiebre con {percent}% de probabilidad.")

    llm = FakeLLM(tool_call("Polietileno PE-200"), narrator)
    orchestrator = Orchestrator(llm=llm, erp=FixtureERP(), engine=InProcessEngine(), today=lambda: TODAY)
    reply = orchestrator.handle("¿Qué hago con el polietileno PE-200?")
    assert reply.kind == "recommendation"
    assert reply.used_fallback is False
    assert reply.detail["engine_response"]["options"]
