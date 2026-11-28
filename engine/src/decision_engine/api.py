import hmac
import logging
import os
import sys
import time

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import ENGINE_VERSION
from .errors import EngineError
from .models import ReplenishmentRequest
from .service import evaluate_replenishment

logger = logging.getLogger("decision_engine")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(os.environ.get("ARM_ENGINE_LOG_LEVEL", "INFO").upper())
    logger.propagate = False


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """If ARM_ENGINE_API_KEY is set, every decision request must send it in X-API-Key."""
    expected = os.environ.get("ARM_ENGINE_API_KEY")
    if not expected:
        return
    if x_api_key is None or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise EngineError("UNAUTHORIZED", "Missing or invalid API key.", status_code=401)


app = FastAPI(title="Decision Engine API", version=ENGINE_VERSION)


@app.exception_handler(EngineError)
async def engine_error_handler(request: Request, exc: EngineError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_body())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{"loc": [str(part) for part in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
    body = {
        "error": {
            "code": "INVALID_REQUEST",
            "message": "The request body does not match the contract.",
            "details": {"errors": errors},
        }
    }
    return JSONResponse(status_code=422, content=body)


@app.get("/v1/health")
def health() -> dict:
    return {"status": "ok", "engine_version": ENGINE_VERSION}


@app.post("/v1/decisions/replenishment", dependencies=[Depends(require_api_key)])
def replenishment(req: ReplenishmentRequest) -> dict:
    started = time.perf_counter()
    status = "200"
    try:
        return evaluate_replenishment(req)
    except EngineError as exc:
        status = f"{exc.status_code} code={exc.code}"
        raise
    except Exception:
        status = "500 code=INTERNAL"
        logger.exception("request_id=%s unexpected failure", req.request_id)
        raise
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "request_id=%s status=%s duration_ms=%.0f scenarios=%d",
            req.request_id,
            status,
            elapsed_ms,
            req.params.scenarios,
        )
