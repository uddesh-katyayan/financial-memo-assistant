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

from judges_runner import JudgeRegistry, _call_judge, judges_calibrated  # noqa: F401
from agent_auquan.llm import make_client

LABELED = EVALS2_ROOT / "calibration" / "labeled_sample.json"
RESULTS = EVALS2_ROOT / "calibration" / "calibration_results.json"
MIN_AGREEMENT_RATE = 0.6


def run_calibration(*, mock: bool = False) -> dict:
    if mock:
        os.environ["MEMO_AGENT_MOCK_LLM"] = "1"
    else:
        os.environ.pop("MEMO_AGENT_MOCK_LLM", None)

    with LABELED.open(encoding="utf-8") as f:
        samples = json.load(f)

    registry = JudgeRegistry()
    client = make_client(model=os.environ.get("EVAL_JUDGE_MODEL"))
    agreements = 0
    total = 0
    details: list[dict] = []

    for sample in samples:
        if sample.get("judge") != "groundedness":
            continue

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
        total += 1
        if match:
            agreements += 1
        status = "OK" if match else "MISS"
        print(f"  {status} {sample['id']}: expected={expected!r} got={got!r}")
        details.append(
            {
                "id": sample["id"],
                "expected": expected,
                "got": got,
                "match": match,
            }
        )

    rate = agreements / total if total else 0.0
    print(f"\nAgreement: {agreements}/{total} ({rate:.0%})")

    results = {
        "calibration_run_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "judge": "groundedness",
        "judge_bundle_version": registry.bundle_version(),
        "agreement_rate": rate,
        "agreements": agreements,
        "total": total,
        "judge_model": client.model,
        "samples": details,
    }
    with RESULTS.open("w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Wrote {RESULTS}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate groundedness judge against labeled samples")
    parser.add_argument("--mock", action="store_true", help="Use mock LLM responses")
    args = parser.parse_args()

    results = run_calibration(mock=args.mock)
    return 0 if results["agreement_rate"] >= MIN_AGREEMENT_RATE else 1


if __name__ == "__main__":
    raise SystemExit(main())
