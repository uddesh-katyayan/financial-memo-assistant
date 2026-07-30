from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

EVALS2_ROOT = Path(__file__).resolve().parent.parent
_ROOT = EVALS2_ROOT.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(EVALS2_ROOT) not in sys.path:
    sys.path.insert(0, str(EVALS2_ROOT))

from judges_runner import JudgeRegistry, _call_judge
from agent_auquan.llm import make_client

LABELED = EVALS2_ROOT / "calibration" / "labeled_sample.json"
RESULTS = EVALS2_ROOT / "calibration" / "calibration_results.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate eval judges against labeled samples")
    parser.add_argument("--mock", action="store_true", help="Use mock LLM responses")
    args = parser.parse_args()

    if args.mock:
        os.environ["MEMO_AGENT_MOCK_LLM"] = "1"
    else:
        os.environ.pop("MEMO_AGENT_MOCK_LLM", None)

    with LABELED.open(encoding="utf-8") as f:
        samples = json.load(f)

    registry = JudgeRegistry()
    client = make_client(model=os.environ.get("EVAL_JUDGE_MODEL"))
    agreements = 0
    total = 0

    for sample in samples:
        judge = sample["judge"]
        if judge == "groundedness":
            prompt = registry.render(
                "groundedness",
                company=sample["company"],
                claim=sample["claim"],
                source_file=sample["source_file"],
                source_text=sample["source_text"],
            )
            result = _call_judge(client, prompt)
            expected = sample["expected_score"]
            got = str(result.get("score", ""))
            match = got == expected
        elif judge == "completeness_content":
            prompt = registry.render(
                "completeness_content",
                company=sample["company"],
                field_name=sample["field_name"],
                field_content=sample["field_content"],
                source_bundle=sample["source_bundle"],
            )
            result = _call_judge(client, prompt)
            expected = int(sample["expected_score"])
            got = int(result.get("score", 0))
            match = abs(got - expected) <= 1
        elif judge == "ai_native_verdict":
            prompt = registry.render(
                "ai_native_verdict",
                company=sample["company"],
                verdict=sample["verdict"],
                summary=sample["summary"],
                evidence_for=sample["evidence_for"],
                evidence_against=sample["evidence_against"],
                expected_verdict=sample["expected_verdict"],
                source_bundle=sample["source_bundle"],
            )
            result = _call_judge(client, prompt)
            match = bool(result.get("verdict_correct")) == bool(sample.get("verdict_correct"))
            got = result.get("score")
            expected = sample.get("expected_score")
        else:
            continue

        total += 1
        if match:
            agreements += 1
        status = "OK" if match else "MISS"
        print(f"  {status} {sample['id']}: expected={expected!r} got={got!r}")

    rate = agreements / total if total else 0.0
    print(f"\nAgreement: {agreements}/{total} ({rate:.0%})")

    results = {
        "calibration_run_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "agreement_rate": rate,
        "agreements": agreements,
        "total": total,
        "judge_model": client.model,
    }
    with RESULTS.open("w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Wrote {RESULTS}")

    return 0 if rate >= 0.6 else 1


if __name__ == "__main__":
    raise SystemExit(main())
