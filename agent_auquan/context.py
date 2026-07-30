from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING

from agent_auquan.config import RunConfig
from agent_auquan.document_store import LocalTxtDocumentStore
from agent_auquan.schema import (
    DocumentExtraction,
    ExtractionResult,
    Inconsistency,
    MemoReport,
)

if TYPE_CHECKING:
    from agent_auquan.llm import LLMClient


@dataclass
class Document:
    doc_id: str
    filename: str
    text: str
    truncated: bool = False


@dataclass
class ClarifyResult:
    ready: bool
    assumptions: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    files_discovered: list[str] = field(default_factory=list)


@dataclass
class PipelineContext:
    config: RunConfig
    document_store: LocalTxtDocumentStore
    llm: "LLMClient | None" = None
    clarify_result: ClarifyResult | None = None
    documents: list[Document] = field(default_factory=list)
    document_extractions: list[DocumentExtraction] = field(default_factory=list)
    extractions: ExtractionResult | None = None
    inconsistencies: list[Inconsistency] = field(default_factory=list)
    report: MemoReport | None = None
    rendered_memo: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=lambda: {"stage_timings_ms": {}})
    logs: list[str] = field(default_factory=list)
