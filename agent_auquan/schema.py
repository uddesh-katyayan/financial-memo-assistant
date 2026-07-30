from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class BusinessModelSection(BaseModel):
    summary: str
    growth_drivers: List[str] = Field(default_factory=list)
    one_off_flags: List[str] = Field(default_factory=list)


class LeverageSection(BaseModel):
    current_net_debt_usd_m: Optional[float] = None
    pro_forma_net_debt_usd_m: Optional[float] = None
    ltm_ebitda_usd_m: Optional[float] = None
    forward_ebitda_usd_m: Optional[float] = None
    net_leverage_ltm: Optional[str] = None
    net_leverage_forward: Optional[str] = None
    commentary: str = ""


class ArrNrrSection(BaseModel):
    arr_usd_m: Optional[float] = None
    nrr_pct: Optional[float] = None
    gross_logo_churn_pct: Optional[float] = None
    red_flags: List[str] = Field(default_factory=list)
    data_inconsistencies: List[str] = Field(default_factory=list)


class RiskItem(BaseModel):
    risk: str
    detail: str
    mitigation: str


class ValuationSection(BaseModel):
    arr_multiple_implied: Optional[float] = None
    comp_range_arr_multiple: Optional[str] = None
    ev_usd_m_implied: Optional[float] = None
    commentary: str = ""


class AiDifferentiationSection(BaseModel):
    verdict: Literal["real", "marketing", "mixed"]
    evidence_for: List[str] = Field(default_factory=list)
    evidence_against: List[str] = Field(default_factory=list)
    summary: str = ""


class MemoSections(BaseModel):
    business_model: BusinessModelSection
    leverage: LeverageSection
    arr_nrr_analysis: ArrNrrSection
    risks: List[RiskItem]
    valuation: ValuationSection
    ai_differentiation: AiDifferentiationSection
    data_gaps: List[str] = Field(default_factory=list)


class MemoReport(BaseModel):
    company: str
    generated_at: str
    assumptions: List[str] = Field(default_factory=list)
    sections: MemoSections

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MetricObservation(BaseModel):
    canonical_key: str
    value: str
    unit: Optional[str] = None
    source_file: str
    quote_snippet: str = ""
    confidence: str = "medium"


class Claim(BaseModel):
    topic: str
    text: str
    source_file: str


class DocumentExtraction(BaseModel):
    metrics: List[MetricObservation] = Field(default_factory=list)
    claims: List[Claim] = Field(default_factory=list)
    inconsistencies_raw: List[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    metrics: List[MetricObservation] = Field(default_factory=list)
    claims: List[Claim] = Field(default_factory=list)
    inconsistencies_raw: List[str] = Field(default_factory=list)


class Inconsistency(BaseModel):
    canonical_key: str
    values: List[str]
    sources: List[str]
    message: str
