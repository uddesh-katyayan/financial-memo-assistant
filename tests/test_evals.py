import json
import os
from pathlib import Path

import pytest

from evals.case_loader import list_cases, load_case
from evals.checks import check_expect, check_golden


def test_list_cases_has_archetypes():
    names = list_cases()
    assert "baseline_coherent" in names
    assert "cross_doc_conflict" in names
    assert "sparse_corpus" in names


def test_check_expect_risks_bounds():
    output = {
        "company": "Co",
        "sections": {"risks": [{"risk": "a"}, {"risk": "b"}, {"risk": "c"}]},
    }
    failures = check_expect(
        {"risks_count": [3, 5], "company_matches": True},
        output,
        "",
        company="Co",
        file_count=1,
    )
    assert failures == []


def test_check_golden_must_include_any():
    golden = {"must_include_any": [["leverage", "debt"], ["ARR"]]}
    output = {"sections": {"leverage": {"commentary": "net debt"}}}
    failures = check_golden(golden, output, "ARR is $10M")
    assert failures == []


def test_check_golden_field_checks():
    golden = {
        "field_checks": {"sections.ai_differentiation.verdict": ["real", "mixed"]}
    }
    output = {"sections": {"ai_differentiation": {"verdict": "mixed"}}}
    assert check_golden(golden, output, "") == []


def test_mock_evals_all_pass(tmp_path):
    os.environ["MEMO_AGENT_MOCK_LLM"] = "1"
    try:
        from evals.run_evals import _run_case

        out = tmp_path / "eval_out"
        for name in list_cases():
            result = _run_case(name, out, mock=True, verbose=False)
            assert result["passed"], f"{name}: {result.get('failures')}"
    finally:
        os.environ.pop("MEMO_AGENT_MOCK_LLM", None)


def test_case_yaml_loads_golden_path():
    case = load_case("baseline_coherent")
    assert case["company"] == "Horizon Analytics"
    assert case["_golden_path"].is_file()
    with case["_golden_path"].open(encoding="utf-8") as f:
        golden = json.load(f)
    assert "must_include_any" in golden
