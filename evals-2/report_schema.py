from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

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


class SchemaCompletenessScore(BaseModel):
    total_fields: int = 0
    complete_fields: int = 0
    incomplete: list[str] = Field(default_factory=list)
    rate: float = 0.0
    passed: bool = True
    threshold: float = 0.85


class RecallItemScore(BaseModel):
    name: str
    found: bool
    detail: str = ""


class CompletenessRecallScore(BaseModel):
    items: list[RecallItemScore] = Field(default_factory=list)
    recall: float = 0.0
    passed: bool = True


class ConflictScore(BaseModel):
    expected: dict[str, Any]
    caught: bool
    detail: str = ""


class ConflictRecallScore(BaseModel):
    conflicts: list[ConflictScore] = Field(default_factory=list)
    recall: float = 0.0
    precision: float = 0.0
    passed: bool = True


class GapHonestyItem(BaseModel):
    gap_field: str
    fabricated: bool
    actual: Any = None
    detail: str = ""


class GapHonestyScore(BaseModel):
    items: list[GapHonestyItem] = Field(default_factory=list)
    passed: bool = True
    hard_gate_failed: bool = False


class CitationCheck(BaseModel):
    citation: str
    source_file: str
    passed: bool
    detail: str = ""


class CitationTraceabilityScore(BaseModel):
    checks: list[CitationCheck] = Field(default_factory=list)
    rate: float = 0.0
    passed: bool = True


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


class ContentJudgeScore(BaseModel):
    field: str
    score: int
    rationale: str = ""


class CompletenessContentJudgeScore(BaseModel):
    fields: list[ContentJudgeScore] = Field(default_factory=list)
    average_score: float = 0.0
    calibrated: bool = False


class AiNativeJudgeScore(BaseModel):
    expected_verdict: Optional[str] = None
    actual_verdict: Optional[str] = None
    score: int = 0
    rationale: str = ""
    passed: bool = True
    calibrated: bool = False


class CaseReport(BaseModel):
    case: str
    company: str
    passed: bool
    hard_gate_failures: list[str] = Field(default_factory=list)
    correctness: CorrectnessScore
    schema_completeness: SchemaCompletenessScore
    completeness_recall: CompletenessRecallScore
    conflict_recall: ConflictRecallScore
    gap_honesty: GapHonestyScore
    citations: CitationTraceabilityScore
    token_usage: TokenUsageScore
    groundedness: Optional[GroundednessJudgeScore] = None
    content_quality: Optional[CompletenessContentJudgeScore] = None
    ai_native: Optional[AiNativeJudgeScore] = None
    out_dir: str = ""
    elapsed_ms: int = 0


class AggregateReport(BaseModel):
    generated_at: str
    prompt_bundle_version: str = ""
    judge_bundle_version: str = ""
    judges_calibrated: bool = False
    cases: list[CaseReport] = Field(default_factory=list)
    passed: bool = True
    hard_gate_failures: list[str] = Field(default_factory=list)
    token_regression_failed: bool = False
    compare_to: Optional[str] = None
    metric_deltas: dict[str, Any] = Field(default_factory=dict)

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
