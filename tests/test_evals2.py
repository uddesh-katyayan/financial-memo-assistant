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
            "valuation": {"commentary": "Reasonable multiple."},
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


def test_score_completeness_baseline_schema():
    expected = load_case("baseline_coherent")["expected"]
    result = scoring.score_completeness(_sample_memo(), expected)
    assert result.rate == 1.0
    assert result.passed
    assert all(i.name.startswith("schema:") for i in result.items)


def test_score_completeness_fails_on_missing_section():
    expected = load_case("baseline_coherent")["expected"]
    incomplete = _sample_memo()
    incomplete["sections"]["business_model"]["summary"] = ""
    incomplete["sections"]["risks"] = []
    result = scoring.score_completeness(incomplete, expected)
    assert not result.passed
    assert result.rate < expected["completeness_threshold"]


def test_case_configs_match_expected_company():
    for name in list_cases():
        case = load_case(name)
        assert case["expected"]["company"] == case["company"], name


def test_judges_calibrated_after_mock_calibration(tmp_path, monkeypatch):
    from judges_runner import judges_calibrated

    results = EVALS2 / "calibration" / "calibration_results.json"
    backup = results.read_text(encoding="utf-8")
    try:
        monkeypatch.chdir(EVALS2)
        import calibration.calibrate_judge as calibrate

        monkeypatch.setattr(calibrate, "RESULTS", tmp_path / "calibration_results.json")
        monkeypatch.setattr(calibrate, "LABELED", EVALS2 / "calibration" / "labeled_sample.json")
        monkeypatch.setenv("MEMO_AGENT_MOCK_LLM", "1")
        out = calibrate.run_calibration(mock=True)
        assert out["agreement_rate"] >= 0.6
        assert out["total"] == 5

        monkeypatch.setattr(
            "judges_runner.CALIBRATION_FILE",
            tmp_path / "calibration_results.json",
        )
        assert judges_calibrated()
    finally:
        results.write_text(backup, encoding="utf-8")
