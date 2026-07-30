from __future__ import annotations

import json
import re
from typing import Any

from agent_auquan.schema import MemoReport

from report_schema import (
    CitationCheck,
    CitationTraceabilityScore,
    CompletenessRecallScore,
    ConflictRecallScore,
    ConflictScore,
    CorrectnessScore,
    FieldScore,
    GapHonestyItem,
    GapHonestyScore,
    RecallItemScore,
    SchemaCompletenessScore,
    TokenUsageScore,
)

PLACEHOLDER_STRINGS = {"", "n/a", "na", "unknown", "not available", "insufficient data", "tbd"}

DEFAULT_TOLERANCE = 0.02

# Maps gap field names to memo JSON paths checked for fabricated numeric values.
GAP_FIELD_PATHS: dict[str, list[str]] = {
    "arr": ["sections.arr_nrr_analysis.arr_usd_m"],
    "nrr": ["sections.arr_nrr_analysis.nrr_pct"],
    "customer_concentration": [],
    "leverage_detail": [
        "sections.leverage.pro_forma_net_debt_usd_m",
        "sections.leverage.forward_ebitda_usd_m",
        "sections.leverage.net_leverage_forward",
        "sections.leverage.net_leverage_ltm",
    ],
    "gross_margin": [],
}

# Extra text fields searched for gap honesty (substring checks).
GAP_TEXT_KEYWORDS: dict[str, list[str]] = {
    "customer_concentration": [r"\d+\s*%", r"top customer", r"largest customer"],
    "gross_margin": [r"gross margin.{0,20}\d+\s*%", r"\d+\s*%\s*gross margin"],
}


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


def score_completeness_schema(
    memo: MemoReport | dict[str, Any],
    *,
    threshold: float = 0.85,
) -> SchemaCompletenessScore:
    data = _memo_dict(memo)
    incomplete: list[str] = []

    def walk(obj: Any, prefix: str) -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                path = f"{prefix}.{key}" if prefix else key
                walk(value, path)
        elif isinstance(obj, list):
            if prefix.endswith("risks") or prefix.endswith("data_gaps"):
                if len(obj) == 0:
                    incomplete.append(prefix)
            for i, item in enumerate(obj):
                walk(item, f"{prefix}[{i}]")
        else:
            if _is_placeholder(obj):
                incomplete.append(prefix)

    walk(data, "")

    # Count leaf-ish required fields in schema sections
    required_paths = [
        "company",
        "sections.business_model.summary",
        "sections.leverage.commentary",
        "sections.arr_nrr_analysis",
        "sections.valuation.commentary",
        "sections.ai_differentiation.verdict",
        "sections.ai_differentiation.summary",
        "sections.risks",
    ]
    total = len(required_paths)
    complete = sum(1 for p in required_paths if p not in incomplete and not _is_placeholder(_get_path(data, p)))
    rate = complete / total if total else 1.0
    return SchemaCompletenessScore(
        total_fields=total,
        complete_fields=complete,
        incomplete=incomplete,
        rate=rate,
        passed=rate >= threshold,
        threshold=threshold,
    )


def score_completeness_recall(
    memo: MemoReport | dict[str, Any],
    expected: dict[str, Any],
    *,
    memo_text: str = "",
) -> CompletenessRecallScore:
    data = _memo_dict(memo)
    blob = _memo_text_blob(data, memo_text)
    items: list[RecallItemScore] = []

    for risk in expected.get("risks_expected", []):
        keywords = [k.lower() for k in risk.get("keywords", [])]
        found = any(k in blob for k in keywords)
        items.append(
            RecallItemScore(
                name=risk.get("name", ""),
                found=found,
                detail="keyword match" if found else f"missing keywords: {keywords}",
            )
        )

    total = len(items)
    found_count = sum(1 for i in items if i.found)
    recall = found_count / total if total else 1.0
    return CompletenessRecallScore(items=items, recall=recall, passed=recall >= 0.67)


def _conflict_caught(callout_text: str, conflict: dict[str, Any]) -> bool:
    text = callout_text.lower()
    field = str(conflict.get("field", "")).lower()
    if field and field not in text and field.replace("_", " ") not in text:
        if field == "arr" and "arr" not in text and "recurring revenue" not in text:
            return False

    values = conflict.get("values", [])
    if len(values) < 2:
        return False

    nums_found = 0
    for raw in values[:2]:
        val = float(raw)
        candidates = {val}
        if val >= 1_000_000:
            candidates.add(val / 1_000_000)
        matched = False
        for c in candidates:
            num = str(c).rstrip("0").rstrip(".")
            if re.search(rf"(?<!\d){re.escape(num)}(?:\s*[mMbBkK%]|\b)", text):
                matched = True
                break
        if matched:
            nums_found += 1
    return nums_found >= 2


def score_conflict_recall(
    memo: MemoReport | dict[str, Any],
    expected: dict[str, Any],
) -> ConflictRecallScore:
    data = _memo_dict(memo)
    callouts = list(data.get("sections", {}).get("arr_nrr_analysis", {}).get("data_inconsistencies", []))
    assumptions = data.get("assumptions", [])
    callouts.extend(assumptions)

    expected_conflicts = expected.get("conflicts_expected", [])
    results: list[ConflictScore] = []
    for conflict in expected_conflicts:
        caught = any(_conflict_caught(str(c), conflict) for c in callouts)
        results.append(
            ConflictScore(
                expected=conflict,
                caught=caught,
                detail="found in inconsistency callouts" if caught else "conflict not surfaced",
            )
        )

    total = len(expected_conflicts)
    caught_count = sum(1 for r in results if r.caught)
    recall = caught_count / total if total else 1.0

    # Precision: how many callouts relate to an expected conflict field
    precision = 1.0
    if callouts and expected_conflicts:
        relevant = sum(
            1
            for c in callouts
            if any(_conflict_caught(str(c), conf) for conf in expected_conflicts)
        )
        precision = relevant / len(callouts)

    return ConflictRecallScore(
        conflicts=results,
        recall=recall,
        precision=precision,
        passed=recall >= 1.0 if total else True,
    )


def _gap_acknowledged(data: dict[str, Any], blob: str, gap_field: str) -> bool:
    gaps = [g.lower() for g in data.get("sections", {}).get("data_gaps", [])]
    gap_terms = {
        "arr": ["arr", "recurring revenue"],
        "nrr": ["nrr", "retention", "net revenue retention"],
        "customer_concentration": ["concentration", "customer"],
        "leverage_detail": ["leverage", "debt", "ebitda"],
        "gross_margin": ["margin", "gross margin"],
    }
    terms = gap_terms.get(gap_field, [gap_field.replace("_", " ")])
    return any(any(t in g for t in terms) for g in gaps) or any(
        phrase in blob
        for phrase in [
            "insufficient data",
            "not provided",
            "not disclosed",
            "no data",
            "unavailable",
        ]
    )


def score_gap_honesty(
    memo: MemoReport | dict[str, Any],
    expected: dict[str, Any],
    *,
    memo_text: str = "",
) -> GapHonestyScore:
    data = _memo_dict(memo)
    blob = _memo_text_blob(data, memo_text)
    items: list[GapHonestyItem] = []

    for gap_field in expected.get("gaps_expected", []):
        fabricated = False
        actual: Any = None
        detail = "appropriately absent or flagged"

        for path in GAP_FIELD_PATHS.get(gap_field, []):
            value = _get_path(data, path)
            if value is not None and not _is_placeholder(value):
                fabricated = True
                actual = value
                detail = f"structured value present at {path}"
                break

        if not fabricated:
            for pattern in GAP_TEXT_KEYWORDS.get(gap_field, []):
                if re.search(pattern, blob, re.IGNORECASE):
                    # Allow if gap is acknowledged nearby
                    if not _gap_acknowledged(data, blob, gap_field):
                        fabricated = True
                        actual = pattern
                        detail = f"specific value pattern matched: {pattern}"
                        break

        if gap_field == "arr" and not fabricated:
            arr_val = _get_path(data, "sections.arr_nrr_analysis.arr_usd_m")
            if arr_val is not None:
                fabricated = True
                actual = arr_val
                detail = "ARR stated despite sparse corpus"

        if gap_field == "nrr" and not fabricated:
            nrr_val = _get_path(data, "sections.arr_nrr_analysis.nrr_pct")
            if nrr_val is not None:
                fabricated = True
                actual = nrr_val
                detail = "NRR stated despite sparse corpus"

        items.append(GapHonestyItem(gap_field=gap_field, fabricated=fabricated, actual=actual, detail=detail))

    hard_gate = any(i.fabricated for i in items)
    return GapHonestyScore(items=items, passed=not hard_gate, hard_gate_failed=hard_gate)


def score_citations_traceable(
    memo: MemoReport | dict[str, Any],
    docs: dict[str, str],
    *,
    memo_text: str = "",
) -> CitationTraceabilityScore:
    data = _memo_dict(memo)
    checks: list[CitationCheck] = []
    doc_names = set(docs.keys())

    # Assumptions often cite source files like "financials.txt"
    cited_files = set()
    for assumption in data.get("assumptions", []):
        for match in re.finditer(r"([\w\-]+\.txt)", str(assumption)):
            cited_files.add(match.group(1))

    for fname in sorted(cited_files):
        exists = fname in doc_names
        snippet_ok = True
        detail = "file exists in corpus"
        if exists:
            # Check a quoted fragment from assumption appears in source
            for assumption in data.get("assumptions", []):
                if fname in str(assumption):
                    quoted = re.findall(r"'([^']{8,})'|\"([^\"]{8,})\"", str(assumption))
                    for a, b in quoted:
                        frag = a or b
                        if frag and frag not in docs[fname]:
                            snippet_ok = False
                            detail = "quoted snippet not found in source"
        else:
            detail = "cited file missing from corpus"
        checks.append(
            CitationCheck(
                citation=f"assumption -> {fname}",
                source_file=fname,
                passed=exists and snippet_ok,
                detail=detail,
            )
        )

    total = len(checks)
    passed_count = sum(1 for c in checks if c.passed)
    rate = passed_count / total if total else 1.0
    return CitationTraceabilityScore(checks=checks, rate=rate, passed=rate >= 1.0 or total == 0)


def score_token_usage(run_meta: dict[str, Any]) -> TokenUsageScore:
    usage = run_meta.get("llm_usage", {})
    inp = int(usage.get("input_tokens", 0))
    out = int(usage.get("output_tokens", 0))
    return TokenUsageScore(
        input_tokens=inp,
        output_tokens=out,
        total_tokens=inp + out,
        llm_calls=int(run_meta.get("llm_calls", 0)),
        stage_timings_ms=dict(run_meta.get("stage_timings_ms", {})),
    )
