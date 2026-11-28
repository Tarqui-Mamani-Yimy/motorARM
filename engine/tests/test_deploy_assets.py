import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = yaml.safe_load((ROOT / "openapi" / "v1.yaml").read_text())
EXAMPLE = CONTRACT["paths"]["/v1/decisions/replenishment"]["post"]["requestBody"]["content"][
    "application/json"
]["example"]


def test_shipped_example_request_matches_the_contract_example():
    assert json.loads((ROOT / "examples" / "replenishment_request.json").read_text()) == EXAMPLE
