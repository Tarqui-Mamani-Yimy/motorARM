"""ASGI entry point:  uvicorn arm_orchestrator.server:app"""

from .api import create_app
from .bootstrap import build_orchestrator

app = create_app(build_orchestrator)
