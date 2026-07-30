from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVALS2_ROOT = Path(__file__).resolve().parent
_ROOT = EVALS2_ROOT.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(EVALS2_ROOT) not in sys.path:
    sys.path.insert(0, str(EVALS2_ROOT))

from agent_auquan.cli import run_pipeline
from agent_auquan.config import RunConfig
from agent_auquan.document_store import LocalTxtDocumentStore
from agent_auquan.schema import MemoReport

import scoring
from judges_runner import JudgeRegistry, run_ai_native_judge, run_completeness_content_judge, run_groundedness_judge
from report_schema import AggregateReport, CaseReport

CASES_ROOT = EVALS2_ROOT / "cases"
REPORTS_ROOT = EVALS2_ROOT / "reports"
BASELINE_REPORT = REPORTS_ROOT / "baseline.json"
TOKEN_REGRESSION_THRESHOLD = 0.20
CALIBRATION_FILE = EVALS2_ROOT / "calibration" / "calibration_results.json"


def list_cases() -> list[str]:
    if not CASES_ROOT.is_dir():
        return []
    return sorted(
        p.name
        for p in CASES_ROOT.iterdir()
        if p.is_dir() and (p / "case_config.json").is_file()
    )


def load_case(name: str) -> dict[str, Any]:
    case_dir = CASES_ROOT / name
    with (case_dir / "case_config.json").open(encoding="utf-8") as f:
        config = json.load(f)
    with (case_dir / "expected.json").open(encoding="utf-8") as f:
        expected = json.load(f)
    docs_dir = case_dir / config.get("docs_dir", "docs")
    return {
        "name": name,
        "case_dir": case_dir,
        "company": config["company"],
        "docs_dir": docs_dir,
        "expected": expected,
    }


def load_docs(docs_dir: Path) -> dict[str, str]:
    docs: dict[str, str] = {}
    for path in sorted(docs_dir.glob("*.txt")):
        docs[path.name] = path.read_text(encoding="utf-8")
    return docs


def _judges_calibrated() -> bool:
    if not CALIBRATION_FILE.is_file():
        return False
    with CALIBRATION_FILE.open(encoding="utf-8") as f:
        data = json.load(f)
    return bool(data.get("calibration_run_at"))


def run_case(
    name: str,
    *,
    out_root: Path,
    skip_judges: bool,
    verbose: bool,
) -> CaseReport:
    case = load_case(name)
    expected = case["expected"]
    docs_dir = case["docs_dir"]
    company = case["company"]
    docs = load_docs(docs_dir)
    out_dir = out_root / name
    out_dir.mkdir(parents=True, exist_ok=True)

    os.environ.pop("MEMO_AGENT_MOCK_LLM", None)

    start = time.perf_counter()
    config = RunConfig(
        company_name=company,
        docs_dir=docs_dir,
        out_dir=out_dir,
        verbose=verbose,
    )
    ctx = run_pipeline(config)
    elapsed_ms = int((time.perf_counter() - start) * 1000)

    if ctx.report is None:
        raise RuntimeError("pipeline produced no report")

    memo_text = (out_dir / "memo.txt").read_text(encoding="utf-8")
    run_meta_path = out_dir / "run_meta.json"
    run_meta = json.loads(run_meta_path.read_text(encoding="utf-8"))

    threshold = float(expected.get("schema_completeness_threshold", 0.85))
    correctness = scoring.score_correctness(ctx.report, expected, memo_text=memo_text)
    schema = scoring.score_completeness_schema(ctx.report, threshold=threshold)
    recall = scoring.score_completeness_recall(ctx.report, expected, memo_text=memo_text)
    conflicts = scoring.score_conflict_recall(ctx.report, expected)
    gaps = scoring.score_gap_honesty(ctx.report, expected, memo_text=memo_text)
    citations = scoring.score_citations_traceable(ctx.report, docs, memo_text=memo_text)
    tokens = scoring.score_token_usage(run_meta)

    calibrated = _judges_calibrated()
    groundedness = content = ai_native = None
    if not skip_judges:
        groundedness = run_groundedness_judge(
            ctx.report, docs, company=company, calibrated=calibrated
        )
        content = run_completeness_content_judge(
            ctx.report, docs, company=company, calibrated=calibrated
        )
        ai_native = run_ai_native_judge(
            ctx.report, docs, expected, company=company, calibrated=calibrated
        )

    hard_gates: list[str] = []
    if gaps.hard_gate_failed:
        hard_gates.append("gap_honesty: fabricated value for expected gap field")
    if not schema.passed:
        hard_gates.append(
            f"schema_completeness: {schema.rate:.0%} below threshold {schema.threshold:.0%}"
        )
    if expected.get("company") and ctx.report.company != expected["company"]:
        hard_gates.append(
            f"company_mismatch: output '{ctx.report.company}' != expected '{expected['company']}'"
        )

    passed = (
        not hard_gates
        and correctness.passed
        and recall.passed
        and conflicts.passed
        and gaps.passed
    )

    return CaseReport(
        case=name,
        company=company,
        passed=passed,
        hard_gate_failures=hard_gates,
        correctness=correctness,
        schema_completeness=schema,
        completeness_recall=recall,
        conflict_recall=conflicts,
        gap_honesty=gaps,
        citations=citations,
        token_usage=tokens,
        groundedness=groundedness,
        content_quality=content,
        ai_native=ai_native,
        out_dir=str(out_dir),
        elapsed_ms=elapsed_ms,
    )


def _compare_reports(current: AggregateReport, baseline_path: Path) -> dict[str, Any]:
    with baseline_path.open(encoding="utf-8") as f:
        baseline = json.load(f)
    deltas: dict[str, Any] = {}
    baseline_cases = {c["case"]: c for c in baseline.get("cases", [])}
    for case in current.cases:
        base = baseline_cases.get(case.case, {})
        deltas[case.case] = {
            "correctness_rate": case.correctness.rate - base.get("correctness", {}).get("rate", 0),
            "schema_completeness_rate": case.schema_completeness.rate
            - base.get("schema_completeness", {}).get("rate", 0),
            "token_total_delta": case.token_usage.total_tokens
            - base.get("token_usage", {}).get("total_tokens", 0),
        }
    return deltas


def _token_regression(current: AggregateReport, baseline_path: Path, prompt_version: str) -> bool:
    if not baseline_path.is_file():
        return False
    with baseline_path.open(encoding="utf-8") as f:
        baseline = json.load(f)
    if baseline.get("prompt_bundle_version") != prompt_version:
        return False
    baseline_cases = {c["case"]: c for c in baseline.get("cases", [])}
    for case in current.cases:
        base_tokens = baseline_cases.get(case.case, {}).get("token_usage", {}).get("total_tokens", 0)
        if base_tokens <= 0:
            continue
        increase = (case.token_usage.total_tokens - base_tokens) / base_tokens
        if increase > TOKEN_REGRESSION_THRESHOLD:
            return True
    return False


def print_summary_table(report: AggregateReport) -> None:
    header = f"{'Case':<24} {'Correct':>8} {'Schema':>8} {'Recall':>8} {'Ground':>8} {'Fabric':>7} {'Tokens':>8} {'Pass':>6}"
    print(header)
    print("-" * len(header))
    for case in report.cases:
        ground = (
            f"{case.groundedness.groundedness_rate:.0%}"
            if case.groundedness
            else "skip"
        )
        fabric = (
            str(sum(1 for c in case.groundedness.claims if c.score == "unsupported"))
            if case.groundedness
            else "-"
        )
        status = "PASS" if case.passed else "FAIL"
        print(
            f"{case.case:<24} "
            f"{case.correctness.rate:>7.0%} "
            f"{case.schema_completeness.rate:>7.0%} "
            f"{case.completeness_recall.recall:>7.0%} "
            f"{ground:>8} "
            f"{fabric:>7} "
            f"{case.token_usage.total_tokens:>8} "
            f"{status:>6}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AGENT_AUQUAN quality eval harness (evals-2)")
    parser.add_argument("--case", help="Run a single case by name")
    parser.add_argument("--skip-judges", action="store_true", help="Run deterministic scorers only")
    parser.add_argument("--compare-to", type=Path, help="Baseline report path for metric deltas")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    case_names = [args.case] if args.case else list_cases()
    if not case_names:
        print("No cases found.", file=sys.stderr)
        return 1

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_out = REPORTS_ROOT / timestamp
    run_out.mkdir(parents=True, exist_ok=True)

    registry = JudgeRegistry()
    cases: list[CaseReport] = []
    for name in case_names:
        if not args.quiet:
            print(f"Running case '{name}'…", flush=True)
        try:
            cases.append(
                run_case(name, out_root=run_out, skip_judges=args.skip_judges, verbose=not args.quiet)
            )
        except Exception as exc:
            print(f"  ERROR {name}: {exc}", file=sys.stderr)
            return 1

    prompt_version = ""
    first_out = Path(cases[0].out_dir) if cases else None
    if first_out and (first_out / "run_meta.json").is_file():
        prompt_version = json.loads((first_out / "run_meta.json").read_text()).get(
            "prompt_bundle_version", ""
        )

    hard_gates = [f"{c.case}: {g}" for c in cases for g in c.hard_gate_failures]
    report = AggregateReport(
        generated_at=AggregateReport.now_iso(),
        prompt_bundle_version=prompt_version,
        judge_bundle_version=registry.bundle_version(),
        judges_calibrated=_judges_calibrated(),
        cases=cases,
        passed=all(c.passed for c in cases) and not hard_gates,
        hard_gate_failures=hard_gates,
    )

    compare_path = args.compare_to or BASELINE_REPORT
    if compare_path.is_file():
        report.compare_to = str(compare_path)
        report.metric_deltas = _compare_reports(report, compare_path)
        report.token_regression_failed = _token_regression(report, compare_path, prompt_version)
        if report.token_regression_failed:
            report.passed = False
            hard_gates.append("token_regression: >20% increase vs baseline without prompt bump")

    report_path = run_out / "report.json"
    with report_path.open("w", encoding="utf-8") as f:
        f.write(report.model_dump_json(indent=2))

    print_summary_table(report)
    if report.metric_deltas:
        print(f"\nDeltas vs {compare_path}:")
        for case_name, delta in report.metric_deltas.items():
            print(f"  {case_name}: {delta}")

    if not report.judges_calibrated and not args.skip_judges:
        print(
            "\nWARNING: Judges not calibrated. Run calibration/calibrate_judge.py before trusting judge scores.",
            file=sys.stderr,
        )

    print(f"\nReport: {report_path}")
    print(f"{'PASS' if report.passed else 'FAIL'} — {sum(1 for c in cases if c.passed)}/{len(cases)} cases")

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
