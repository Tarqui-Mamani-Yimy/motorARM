# motorARM

Decision agents for inventory and purchasing on top of an ERP (ERPNext). Two Python projects live here:

| Folder | What it is |
| :--- | :--- |
| `engine/` | Decision engine: forecast, option generation, Monte Carlo evaluation. Exposes a versioned HTTP API (`engine/openapi/v1.yaml`) and knows nothing about the ERP. |
| `orchestrator/` | Interprets a user request, resolves the item, reads the ERP, calls the engine and writes the recommendation in Spanish. LLM through Amazon Bedrock. |

The engine contract (`engine/openapi/v1.yaml`) is the only thing the two share: the orchestrator's
tests read it to validate the requests it builds.

Each project has its own virtualenv and README. Work happens on the `YIMY` branch.

To deploy the engine, see `engine/DEPLOY.md` (Docker image, environment variables, health check, smoke test).
