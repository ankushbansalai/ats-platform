"""
Regression tests over the golden dataset.

Each test mocks call_gemini so no API key is needed.
The pipeline structure, scoring logic, and judge behaviour
are exercised against curated job+resume pairs.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.services.ats_scorer import run_ats_pipeline
from app.services.llm_judge import judge_ats_result

GOLDEN_PATH = Path(__file__).parent / "golden_dataset.json"


@pytest.fixture(scope="module")
def golden_dataset():
    return json.loads(GOLDEN_PATH.read_text())


@pytest.mark.parametrize("case_id", ["golden_001", "golden_002", "golden_003", "golden_004", "golden_005"])
def test_pipeline_produces_expected_score_range(golden_dataset, case_id):
    """Pipeline returns a score within expected_score_min..expected_score_max for each golden pair."""
    case = next(c for c in golden_dataset if c["id"] == case_id)

    normalize_result = {
        "normalized_job_skills": case["job_data"]["required_skills"],
        "normalized_resume_skills": list(case["resume_data"].get("inferred_skills", [])),
        "adjacent_matches": [],
    }

    with patch("app.services.ats_scorer.normalize_skills", return_value=normalize_result), \
         patch("app.services.ats_scorer.call_gemini", return_value=case["canonical_ats_result"]):
        result = run_ats_pipeline(case["job_data"], case["resume_data"])

    score = result["overall_score"]
    assert case["expected_score_min"] <= score <= case["expected_score_max"], (
        f"{case_id}: score {score} outside expected range "
        f"[{case['expected_score_min']}, {case['expected_score_max']}]"
    )
    assert result["verdict"] == case["expected_verdict"], (
        f"{case_id}: verdict '{result['verdict']}' != expected '{case['expected_verdict']}'"
    )


@pytest.mark.parametrize("case_id", ["golden_001", "golden_002", "golden_003", "golden_004", "golden_005"])
def test_judge_identifies_accurate_canonical_results(golden_dataset, case_id):
    """LLM judge correctly flags canonical ATS results as accurate."""
    case = next(c for c in golden_dataset if c["id"] == case_id)

    expected_verdict = {
        "is_accurate": True,
        "score_assessment": "correct",
        "confidence": 0.92,
        "matched_skills_verified": True,
        "reasoning": f"Score of {case['canonical_ats_result']['overall_score']} is consistent with matched skills.",
        "suggested_score_range": {
            "min": case["expected_score_min"],
            "max": case["expected_score_max"],
        },
    }

    with patch("app.services.llm_judge.call_gemini", return_value=expected_verdict):
        result = judge_ats_result(
            case["job_data"],
            case["resume_data"],
            case["canonical_ats_result"],
        )

    assert result["is_accurate"] == case["expected_judge_accurate"]
    assert result["score_assessment"] == "correct"
    assert 0.0 <= result["confidence"] <= 1.0
    assert "reasoning" in result
    assert result["suggested_score_range"]["min"] <= result["suggested_score_range"]["max"]


def test_judge_flags_overscored_result(golden_dataset):
    """Judge flags a deliberately inflated score (scoring 95 for a weak-match pair)."""
    case = next(c for c in golden_dataset if c["id"] == "golden_002")

    inflated_ats = {**case["canonical_ats_result"], "overall_score": 95, "verdict": "Strong match"}

    judge_verdict = {
        "is_accurate": False,
        "score_assessment": "overscored",
        "confidence": 0.95,
        "matched_skills_verified": False,
        "reasoning": "Score of 95 is inconsistent — candidate has zero ML skills for an ML role.",
        "suggested_score_range": {"min": 5, "max": 25},
    }

    with patch("app.services.llm_judge.call_gemini", return_value=judge_verdict):
        result = judge_ats_result(case["job_data"], case["resume_data"], inflated_ats)

    assert result["is_accurate"] is False
    assert result["score_assessment"] == "overscored"


def test_judge_flags_underscored_result(golden_dataset):
    """Judge flags a deliberately deflated score (scoring 20 for a strong-match pair)."""
    case = next(c for c in golden_dataset if c["id"] == "golden_001")

    deflated_ats = {**case["canonical_ats_result"], "overall_score": 20, "verdict": "Weak match"}

    judge_verdict = {
        "is_accurate": False,
        "score_assessment": "underscored",
        "confidence": 0.90,
        "matched_skills_verified": True,
        "reasoning": "Score of 20 is too low — candidate has all required skills and 7 years experience.",
        "suggested_score_range": {"min": 80, "max": 95},
    }

    with patch("app.services.llm_judge.call_gemini", return_value=judge_verdict):
        result = judge_ats_result(case["job_data"], case["resume_data"], deflated_ats)

    assert result["is_accurate"] is False
    assert result["score_assessment"] == "underscored"


def test_golden_dataset_has_all_required_fields():
    """Golden dataset schema validation — all required fields present."""
    dataset = json.loads(GOLDEN_PATH.read_text())
    required_fields = {
        "id", "description", "job_data", "resume_data", "canonical_ats_result",
        "expected_score_min", "expected_score_max", "expected_verdict", "expected_judge_accurate",
    }
    for case in dataset:
        missing = required_fields - case.keys()
        assert not missing, f"{case.get('id', '?')} missing fields: {missing}"
        assert case["expected_score_min"] < case["expected_score_max"]
        assert case["expected_verdict"] in {"Strong match", "Good match", "Partial match", "Weak match"}
        assert isinstance(case["expected_judge_accurate"], bool)
