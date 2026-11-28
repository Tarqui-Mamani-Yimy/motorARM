# ARM orchestrator

Text circuit: user message -> LLM picks the item -> code resolves it against the catalog -> ERP
data -> decision engine -> Spanish recommendation.

```
interpret (LLM, tool call)  ->  resolve_item (fuzzy, in code)  ->  ERP state  ->  engine
                                                                                    |
reply  <-  number guard  <-  narrate (LLM)  <-----------------------------------------
                |
                +-- invented numbers twice, or LLM down -> deterministic template
```

Design rules:
- The LLM never chooses an item id: it extracts what the user said and `catalog.resolve_item`
  matches it. Ambiguous or unknown items produce a clarification, not a guess.
- Every number in the reply must come from the engine response (`guard.py`). The LLM may format
  (92% for 0.92) but not invent. After two bad narrations, or if the LLM is down, a deterministic
  Spanish template answers with the engine's numbers.
- Item data comes from an `ERPClient`. `FixtureERP` is a stand-in until the ERPNext client exists.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]' -e ../engine
```

## Test

```bash
.venv/bin/python -m pytest                      # offline: fakes, plus the real engine in-process
RUN_LIVE_BEDROCK=1 .venv/bin/python -m pytest tests/test_live_bedrock.py   # real Bedrock calls
```

## Evaluation

`eval/phrases.jsonl` holds 100 Spanish phrases (direct, colloquial, spoken numbers, typos,
ambiguous, unknown items, out of scope, prompt-injection attempts) with the expected outcome.

```bash
.venv/bin/python eval/run_eval.py resolver   # offline: item matching only, from each phrase's ideal query
.venv/bin/python eval/run_eval.py full       # real Bedrock + real engine: extraction and matching
```

The set was written alongside the code, so a high `resolver` score is not an independent
measurement. Add phrases from real users when available. Tests gate the offline score
(>= 95%) and require that unknown or ambiguous items are never resolved to a guess.

## Bedrock notes

- Models are invoked through inference profiles: `us.anthropic.claude-sonnet-5-5` (default).
  The bare model id fails with "on-demand throughput isn't supported".
- Override the model with `ARM_LLM_MODEL_ID` (for example `us.anthropic.claude-haiku-5-5`).
- `AccessDeniedException ... INVALID_PAYMENT_INSTRUMENT` is an account billing problem on the AWS
  side (Marketplace subscription), not a code problem.

## Not done yet

- No voice (speech-to-text / text-to-speech).
- No ERPNext client: only `FixtureERP`.
- No draft creation in the ERP and no audit log.
- A `full` evaluation run with a real LLM (blocked by the AWS billing issue below).
