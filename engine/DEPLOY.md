# Deploying the decision engine

A stateless HTTP service. No database, no outbound network calls, no cloud credentials, no GPU.
It receives data in the request, computes, and answers. Nothing is stored.

## Run

```bash
docker build -t arm-decision-engine engine/
docker run -p 8000:8000 -e ARM_ENGINE_API_KEY=<long random value> arm-decision-engine
python engine/scripts/smoke_test.py http://localhost:8000     # health + one real decision
```

`engine/docker-compose.yml` is a reference for flags (read-only filesystem, dropped capabilities).

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `ARM_ENGINE_API_KEY` | empty | If set, `POST /v1/decisions/...` needs header `X-API-Key: <value>` (401 otherwise). `/v1/health` stays open. Empty = no auth, local use only. Store it in a secrets manager, not in the image. |
| `ARM_ENGINE_LOG_LEVEL` | `INFO` | Python log level. |
| `WEB_CONCURRENCY` | 1 | Uvicorn workers. The simulation is CPU-bound: about one worker per vCPU. |

Port: 8000 inside the container. The image runs as non-root (uid 10001) and needs no writable path.

## Endpoints

- `GET /v1/health` -> `{"status":"ok","engine_version":"..."}`. Use it for liveness/readiness (the image already has a `HEALTHCHECK`).
- `POST /v1/decisions/replenishment` -> contract in `engine/openapi/v1.yaml` (the source of truth for fields and errors).

## Sizing

Measured locally: a default request (1000 scenarios) answers in a few milliseconds to tens of
milliseconds of CPU. Start with 0.5 vCPU / 512 MB per replica and scale horizontally; requests are
independent, so any load balancer works with no sticky sessions. Maximum request size is bounded by
the contract (at most 1040 weeks of history, 10000 scenarios).

## Security notes for whoever puts it online

- Do NOT expose it to the internet directly: the only consumer is the orchestrator. Keep it in a
  private network / security group that allows the orchestrator only.
- Terminate TLS in front of it (load balancer / ingress). The service itself speaks plain HTTP.
- Requests contain business data (stock, costs). The service logs one line per request with
  `request_id`, status, duration and scenario count, and never the payload. Keep it that way.

## Observability

Logs go to stdout, one line per decision, for example:
`request_id=... status=200 duration_ms=7 scenarios=1000`. Errors from the contract show as
`status=422 code=INSUFFICIENT_HISTORY` (client data problem, not a failure of the service).
Alert on HTTP 5xx and on `/v1/health` failing.

## Versioning

`engine_version` comes back in every response. `/v1` only gets additive changes; a breaking change
ships under `/v2`.

## Not included (decided on purpose)

Persistence, authentication beyond the shared API key, rate limiting, TLS, autoscaling and
dashboards belong to the platform around it.
