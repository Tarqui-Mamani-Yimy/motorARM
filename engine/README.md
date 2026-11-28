# motorARM: replenishment decision engine

Microservice that, for one inventory item, generates candidate replenishment options, evaluates
each one with a Monte Carlo simulation, and returns them ranked with probabilities and costs.

The engine knows nothing about ERPNext (or any ERP): the client sends the data and the engine
returns options. The contract is `openapi/v1.yaml` and is the single source of truth.

## Layout

```
openapi/v1.yaml            API contract (OpenAPI 3.1)
src/decision_engine/
  api.py                   FastAPI app and error handlers
  models.py                request models (mirror the contract, unknown fields rejected)
  forecast.py              baseline demand forecast (replaceable)
  options.py               candidate order generation and constraint handling
  simulate.py              Monte Carlo evaluation (common random numbers)
  service.py               forecast -> options -> simulation -> ranking
tests/                     contract and behavior tests
```

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

## Run

```bash
.venv/bin/uvicorn decision_engine.api:app --reload
```

## Test

```bash
.venv/bin/python -m pytest
```

The tests validate every response against the schemas in `openapi/v1.yaml`.

## Current limitations

- The forecast is a baseline (mean and spread of the last 26 weeks, no seasonality).
- Unmet demand is assumed lost (no backorders).
- One item per request.
- The minimum history (12 weeks) is a provisional value.

## Forecast backtest

`python backtest/run_backtest.py` runs a rolling-origin backtest on synthetic series (flat, trends,
seasonal, random walk) and compares the forecast with the old flat baseline. It validates the
mechanics and calibrates thresholds (`TREND_T_THRESHOLD`, `SEASONAL_*`, `UNCERTAINTY_INFLATION` in
`forecast.py`); it says nothing about real demand. Re-run it on real history before trusting them.
A small version runs in `tests/test_backtest_gate.py`.

## Deployment

See `DEPLOY.md`: container image, environment variables, health check and a post-deploy smoke test (`scripts/smoke_test.py`).
