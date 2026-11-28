"""Usage:
  python eval/run_eval.py resolver            # offline, item matching only
  python eval/run_eval.py full                # real Bedrock + real engine (needs working AWS access)
"""

import sys
from datetime import date

from arm_orchestrator.erp import FixtureERP
from arm_orchestrator.evaluation import evaluate_orchestrator, evaluate_resolver, load_phrases, summarize


def build_orchestrator():
    from decision_engine.api import app
    from fastapi.testclient import TestClient

    from arm_orchestrator.flow import Orchestrator
    from arm_orchestrator.llm import BedrockLLM

    client = TestClient(app)

    class InProcessEngine:
        def evaluate_replenishment(self, request):
            response = client.post("/v1/decisions/replenishment", json=request)
            return response.status_code, response.json()

    return Orchestrator(llm=BedrockLLM(), erp=FixtureERP(), engine=InProcessEngine(), today=date.today)


def main(mode: str) -> int:
    entries = load_phrases()
    if mode == "resolver":
        results = evaluate_resolver(entries, FixtureERP().list_items())
    elif mode == "full":
        results = evaluate_orchestrator(entries, build_orchestrator())
    else:
        print(__doc__)
        return 2

    for category, (correct, total) in summarize(results).items():
        print(f"{category:14} {correct:3}/{total:<3} {100 * correct / total:5.1f}%")
    failures = [r for r in results if not r.correct]
    if failures:
        print(f"\n{len(failures)} failures:")
        for r in failures:
            print(f"  [{r.entry['category']}] {r.entry['text']!r} -> {r.kind} {r.item_id or ''} (expected {r.entry['expected_kinds']} {r.entry.get('expected_item_id', '')})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
