from __future__ import annotations

import json
import re
from typing import Any

from agent_auquan.schema import MemoReport

from report_schema import (
    CompletenessItemScore,
    CompletenessScore,
    CorrectnessScore,
    FieldScore,
    TokenUsageScore,
)

PLACEHOLDER_STRINGS = {"", "n/a", "na", "unknown", "not available", "insufficient data", "tbd"}

DEFAULT_TOLERANCE = 0.02
DEFAULT_COMPLETENESS_THRESHOLD = 0.85
DEFAULT_MIN_TOTAL_TOKENS = 0  # total must be strictly greater than this
DEFAULT_MAX_TOTAL_TOKENS = 200_000

REQUIRED_SCHEMA_PATHS = [
    "company",
    "sections.business_model.summary",
    "sections.leverage.commentary",
    "sections.arr_nrr_analysis",
    "sections.valuation.commentary",
    "sections.ai_differentiation.verdict",
    "sections.ai_differentiation.summary",
    "sections.risks",
]


def _get_path(data: dict[str, Any], path: str) -> Any:
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _memo_dict(memo: MemoReport | dict[str, Any]) -> dict[str, Any]:
    if isinstance(memo, MemoReport):
        return memo.model_dump()
    return memo


def _memo_text_blob(memo: dict[str, Any], memo_text: str = "") -> str:
    return (memo_text + "\n" + json.dumps(memo)).lower()


def _is_placeholder(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in PLACEHOLDER_STRINGS
    if isinstance(value, list):
        return len(value) == 0
    return False


def _numeric_close(actual: float, expected: float, tolerance: float) -> bool:
    if expected == 0:
        return abs(actual) <= tolerance
    return abs(actual - expected) / abs(expected) <= tolerance


def _extract_numbers(text: str) -> list[float]:
    nums: list[float] = []
    for match in re.finditer(r"\d+(?:\.\d+)?", text):
        try:
            nums.append(float(match.group()))
        except ValueError:
            continue
    return nums


def _search_memo_for_value(blob: str, expected: float, tolerance: float) -> bool:
    for num in _extract_numbers(blob):
        if _numeric_close(num, expected, tolerance):
            return True
    return False


def score_correctness(
    memo: MemoReport | dict[str, Any],
    expected: dict[str, Any],
    *,
    memo_text: str = "",
) -> CorrectnessScore:
    data = _memo_dict(memo)
    blob = _memo_text_blob(data, memo_text)
    tolerances = expected.get("field_tolerances", {})
    fields_out: list[FieldScore] = []

    if expected.get("company"):
        actual_company = data.get("company")
        fields_out.append(
            FieldScore(
                field="company",
                expected=expected["company"],
                actual=actual_company,
                passed=actual_company == expected["company"],
                detail="exact match",
            )
        )

    for field, exp_value in expected.get("fields", {}).items():
        tol = float(tolerances.get(field, DEFAULT_TOLERANCE))
        actual = _get_path(data, field)
        if actual is None and field in {"gross_margin_pct", "customer_count", "top_customer_concentration_pct"}:
            found = _search_memo_for_value(blob, float(exp_value), tol)
            fields_out.append(
                FieldScore(
                    field=field,
                    expected=exp_value,
                    actual="(text search)" if found else None,
                    passed=found,
                    detail="matched in memo text" if found else "not found in structured fields or text",
                )
            )
            continue

        if actual is None:
            fields_out.append(
                FieldScore(
                    field=field,
                    expected=exp_value,
                    actual=None,
                    passed=False,
                    detail="missing",
                )
            )
            continue

        try:
            actual_num = float(actual)
            exp_num = float(exp_value)
            ok = _numeric_close(actual_num, exp_num, tol)
            fields_out.append(
                FieldScore(
                    field=field,
                    expected=exp_value,
                    actual=actual,
                    passed=ok,
                    detail=f"within {tol*100:.0f}% tolerance" if ok else f"outside {tol*100:.0f}% tolerance",
                )
            )
        except (TypeError, ValueError):
            fields_out.append(
                FieldScore(
                    field=field,
                    expected=exp_value,
                    actual=actual,
                    passed=str(actual).strip().lower() == str(exp_value).strip().lower(),
                    detail="string compare",
                )
            )

    for field, rule in expected.get("string_fields", {}).items():
        actual = _get_path(data, field)
        exp = str(rule.get("expected", ""))
        match_mode = rule.get("match", "exact")
        if match_mode == "contains":
            ok = actual is not None and exp.lower() in str(actual).lower()
        else:
            ok = actual is not None and str(actual).strip().lower() == exp.lower()
        fields_out.append(
            FieldScore(
                field=field,
                expected=exp,
                actual=actual,
                passed=ok,
                detail=f"{match_mode} match",
            )
        )

    verdict_expected = expected.get("ai_native_verdict_expected")
    if verdict_expected:
        actual_verdict = _get_path(data, "sections.ai_differentiation.verdict")
        ok = actual_verdict == verdict_expected or (
            verdict_expected == "marketing_not_substantive" and actual_verdict == "marketing"
        )
        fields_out.append(
            FieldScore(
                field="sections.ai_differentiation.verdict",
                expected=verdict_expected,
                actual=actual_verdict,
                passed=ok,
                detail="verdict check",
            )
        )

    total = len(fields_out)
    passed_count = sum(1 for f in fields_out if f.passed)
    rate = passed_count / total if total else 1.0
    return CorrectnessScore(fields=fields_out, rate=rate, passed=rate >= 0.8)


def score_completeness(
    memo: MemoReport | dict[str, Any],
    expected: dict[str, Any],
    *,
    threshold: float | None = None,
) -> CompletenessScore:
    data = _memo_dict(memo)
    items: list[CompletenessItemScore] = []
    threshold = float(
        threshold if threshold is not None else expected.get("completeness_threshold", DEFAULT_COMPLETENESS_THRESHOLD)
    )

    for path in REQUIRED_SCHEMA_PATHS:
        value = _get_path(data, path)
        ok = not _is_placeholder(value)
        items.append(
            CompletenessItemScore(
                name=f"schema:{path}",
                passed=ok,
                detail="present" if ok else "missing or placeholder",
            )
        )

    total = len(items)
    passed_count = sum(1 for i in items if i.passed)
    rate = passed_count / total if total else 1.0
    return CompletenessScore(
        items=items,
        rate=rate,
        passed=rate >= threshold,
        threshold=threshold,
    )


def score_token_usage(
    run_meta: dict[str, Any],
    expected: dict[str, Any] | None = None,
) -> TokenUsageScore:
    expected = expected or {}
    usage = run_meta.get("llm_usage", {})
    inp = int(usage.get("input_tokens", 0))
    out = int(usage.get("output_tokens", 0))
    total = inp + out
    min_floor = int(expected.get("token_min", DEFAULT_MIN_TOTAL_TOKENS))
    max_limit = int(expected.get("token_max", DEFAULT_MAX_TOTAL_TOKENS))

    above_min = total > min_floor
    below_max = total <= max_limit
    passed = above_min and below_max
    if not above_min:
        detail = f"total_tokens={total} is not > {min_floor}"
    elif not below_max:
        detail = f"total_tokens={total} exceeds max {max_limit}"
    else:
        detail = f"total_tokens={total} within ({min_floor}, {max_limit}]"

    return TokenUsageScore(
        input_tokens=inp,
        output_tokens=out,
        total_tokens=total,
        llm_calls=int(run_meta.get("llm_calls", 0)),
        stage_timings_ms=dict(run_meta.get("stage_timings_ms", {})),
        min_tokens=min_floor,
        max_tokens=max_limit,
        passed=passed,
        detail=detail,
    )
