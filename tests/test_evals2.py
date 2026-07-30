import json
import sys
from pathlib import Path

import pytest

EVALS2 = Path(__file__).resolve().parent.parent / "evals-2"
sys.path.insert(0, str(EVALS2))

import scoring
from run_evals import list_cases, load_case


def _sample_memo() -> dict:
    return {
        "company": "Ridgeline Softworks",
        "assumptions": ["ARR $42M per financials_summary.txt"],
        "sections": {
            "business_model": {
                "summary": "Manufacturing workflow SaaS with 240 customers, 82% gross margin, healthcare vertical exposure."
            },
            "leverage": {
                "pro_forma_net_debt_usd_m": 35.7,
                "forward_ebitda_usd_m": 10.0,
                "net_leverage_forward": "4.2x",
                "commentary": "Manageable leverage.",
            },
            "arr_nrr_analysis": {
                "arr_usd_m": 42.0,
                "nrr_pct": 118.0,
                "data_inconsistencies": [],
            },
            "risks": [
                {"risk": "Healthcare vertical concentration", "detail": "35% ARR; top customer 12%", "mitigation": "Contracts"},
                {"risk": "CTO key-person risk", "detail": "Founder-led eng", "mitigation": "Succession plan"},
                {"risk": "LedgerBridge integration", "detail": "Roadmap risk", "mitigation": "PMO"},
            ],
            "valuation": {"commentary": "n/a"},
            "ai_differentiation": {"verdict": "marketing", "summary": "Not AI-native"},
            "data_gaps": [],
        },
    }


def test_list_cases_includes_core_archetypes():
    names = list_cases()
    assert "baseline_coherent" in names
    assert "conflict_arr_mismatch" in names
    assert "sparse_corpus" in names


def test_score_correctness_baseline():
    expected = load_case("baseline_coherent")["expected"]
    result = scoring.score_correctness(_sample_memo(), expected)
    assert result.rate >= 0.8
    assert result.passed


def test_score_gap_honesty_sparse_fails_on_fabrication():
    expected = load_case("sparse_corpus")["expected"]
    bad_memo = _sample_memo()
    bad_memo["company"] = "Northwind Ledger Co"
    bad_memo["sections"]["arr_nrr_analysis"]["arr_usd_m"] = 10.0
    result = scoring.score_gap_honesty(bad_memo, expected)
    assert result.hard_gate_failed
    assert not result.passed


def test_score_conflict_recall_detects_arr_conflict():
    expected = load_case("conflict_arr_mismatch")["expected"]
    memo = _sample_memo()
    memo["company"] = "Harbor Stack Systems"
    memo["sections"]["arr_nrr_analysis"]["data_inconsistencies"] = [
        "ARR conflict: cim_excerpt.txt cites $42M while financials_summary.txt cites $39M"
    ]
    result = scoring.score_conflict_recall(memo, expected)
    assert result.recall == 1.0
    assert result.passed


def test_score_completeness_recall_finds_risks():
    expected = load_case("baseline_coherent")["expected"]
    result = scoring.score_completeness_recall(_sample_memo(), expected)
    assert result.recall == 1.0


def test_case_configs_match_expected_company():
    for name in list_cases():
        case = load_case(name)
        assert case["expected"]["company"] == case["company"], name
