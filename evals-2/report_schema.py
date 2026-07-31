from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field


class FieldScore(BaseModel):
    field: str
    expected: Any
    actual: Any
    passed: bool
    detail: str = ""


class CorrectnessScore(BaseModel):
    fields: list[FieldScore] = Field(default_factory=list)
    rate: float = 0.0
    passed: bool = True


class CompletenessItemScore(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class CompletenessScore(BaseModel):
    items: list[CompletenessItemScore] = Field(default_factory=list)
    rate: float = 0.0
    passed: bool = True
    threshold: float = 0.85


class TokenUsageScore(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)


class JudgeClaimScore(BaseModel):
    claim: str
    source_file: str
    score: str
    rationale: str = ""


class GroundednessJudgeScore(BaseModel):
    claims: list[JudgeClaimScore] = Field(default_factory=list)
    groundedness_rate: float = 0.0
    fabrication_rate: float = 0.0
    calibrated: bool = False


class CaseReport(BaseModel):
    case: str
    company: str
    passed: bool
    failures: list[str] = Field(default_factory=list)
    correctness: CorrectnessScore
    completeness: CompletenessScore
    token_usage: TokenUsageScore
    groundedness: Optional[GroundednessJudgeScore] = None
    out_dir: str = ""
    elapsed_ms: int = 0


class AggregateReport(BaseModel):
    generated_at: str
    prompt_bundle_version: str = ""
    judge_bundle_version: str = ""
    judges_calibrated: bool = False
    cases: list[CaseReport] = Field(default_factory=list)
    passed: bool = True
    failures: list[str] = Field(default_factory=list)
    token_regression_failed: bool = False
    compare_to: Optional[str] = None
    metric_deltas: dict[str, Any] = Field(default_factory=dict)

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
