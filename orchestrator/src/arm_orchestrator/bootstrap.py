"""Build the orchestrator from environment variables.

ARM_LLM_PROVIDER   bedrock (default) | ollama      (see llm.py for the model/host variables)
ARM_ENGINE_URL     base URL of the engine service; if unset, the engine library runs in-process
ARM_ENGINE_API_KEY sent as X-API-Key when set
"""

import os

from .engine_client import HttpEngineClient, InProcessEngine
from .erp import FixtureERP
from .flow import Orchestrator
from .llm import make_llm


def build_orchestrator() -> Orchestrator:
    url = os.environ.get("ARM_ENGINE_URL")
    engine = HttpEngineClient(url, api_key=os.environ.get("ARM_ENGINE_API_KEY")) if url else InProcessEngine()
    # FixtureERP until the ERPNext client exists.
    return Orchestrator(llm=make_llm(), erp=FixtureERP(), engine=engine)
