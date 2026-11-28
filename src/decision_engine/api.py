from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import ENGINE_VERSION
from .errors import EngineError
from .models import ReplenishmentRequest
from .service import evaluate_replenishment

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


@app.post("/v1/decisions/replenishment")
def replenishment(req: ReplenishmentRequest) -> dict:
    return evaluate_replenishment(req)
