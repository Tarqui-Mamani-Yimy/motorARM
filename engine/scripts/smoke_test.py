"""Post-deploy check: health, then one real decision. No dependencies beyond the standard library.

    python scripts/smoke_test.py http://localhost:8000            # open deployment
    ARM_ENGINE_API_KEY=... python scripts/smoke_test.py https://engine.example.com

Exit code 0 only if both checks pass.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "replenishment_request.json"


def call(url: str, body: bytes | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("ARM_ENGINE_API_KEY"):
        headers["X-API-Key"] = key
    request = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def main() -> int:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
    status, body = call(f"{base}/v1/health")
    if status != 200 or body.get("status") != "ok":
        print(f"FAIL health: {status} {body}")
        return 1
    print(f"ok   health (engine {body['engine_version']})")

    status, body = call(f"{base}/v1/decisions/replenishment", EXAMPLE.read_bytes())
    if status != 200 or not body.get("options"):
        print(f"FAIL decision: {status} {body}")
        return 1
    best = body["options"][0]
    print(f"ok   decision (recommended {best['action']}, service {best['metrics']['probability_no_stockout']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
