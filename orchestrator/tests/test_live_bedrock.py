"""Real Bedrock calls. Skipped unless RUN_LIVE_BEDROCK=1 (costs a few tokens, needs AWS credentials)."""

import os
from datetime import date

import pytest

from arm_orchestrator.erp import FixtureERP
from arm_orchestrator.flow import Orchestrator
from arm_orchestrator.llm import BedrockLLM
from fakes import EXAMPLE_RESPONSE, FakeEngine

pytestmark = pytest.mark.skipif(
    not os.environ.get("RUN_LIVE_BEDROCK"), reason="set RUN_LIVE_BEDROCK=1 to call Bedrock"
)


def test_bedrock_answers():
    reply = BedrockLLM().converse(system="Answer with one word.", user="Say ok", max_tokens=20)
    assert "ok" in reply.text.lower()


def test_real_model_extracts_the_item_from_a_spanish_question():
    engine = FakeEngine(200, EXAMPLE_RESPONSE)
    orchestrator = Orchestrator(
        llm=BedrockLLM(), erp=FixtureERP(), engine=engine, today=lambda: date(2026, 11, 28)
    )
    reply = orchestrator.handle("¿Qué debería hacer con el polietileno PE-200? Creo que se está acabando.")
    assert reply.kind == "recommendation"
    assert engine.requests[0]["item"]["item_id"] == "PE-200"
