import os
from pathlib import Path

import pytest

from agent_auquan.config import RunConfig
from agent_auquan.cli import run_pipeline
from agent_auquan.extraction_merge import merge_extractions
from agent_auquan.formats.html import HtmlMemoExporter
from agent_auquan.formats.registry import get_exporter
from agent_auquan.prompts.registry import PromptRegistry
from agent_auquan.schema import (
    AiDifferentiationSection,
    ArrNrrSection,
    BusinessModelSection,
    DocumentExtraction,
    LeverageSection,
    MemoReport,
    MemoSections,
    MetricObservation,
    ValuationSection,
)
from agent_auquan.stages.consistency import ConsistencyStage
from agent_auquan.stages.export import ExportStage
from agent_auquan.context import PipelineContext
from agent_auquan.document_store import LocalTxtDocumentStore


def test_prompt_manifest_files_exist():
    reg = PromptRegistry()
    assert reg.bundle_version() == "1.1.0"
    assert reg.resolved_versions()["analyze"] == "v2"
    rendered = reg.render(
        "extract_document",
        company_name="Test Co",
        source_file="a.txt",
        document_text="hello",
    )
    assert "Test Co" in rendered.system


def test_merge_dedupes_metrics():
    a = DocumentExtraction(
        metrics=[
            MetricObservation(
                canonical_key="arr_usd_m",
                value="18",
                source_file="a.txt",
                quote_snippet="x",
            )
        ]
    )
    b = DocumentExtraction(
        metrics=[
            MetricObservation(
                canonical_key="arr_usd_m",
                value="18",
                source_file="a.txt",
                quote_snippet="x",
            )
        ]
    )
    merged = merge_extractions([a, b])
    assert len(merged.metrics) == 1


def test_consistency_flags_conflict(tmp_path):
    docs = tmp_path / "d"
    docs.mkdir()
    ext = merge_extractions(
        [
            DocumentExtraction(
                metrics=[
                    MetricObservation(
                        canonical_key="arr_usd_m",
                        value="18.0",
                        source_file="a.txt",
                    )
                ]
            ),
            DocumentExtraction(
                metrics=[
                    MetricObservation(
                        canonical_key="arr_usd_m",
                        value="18.2",
                        source_file="b.txt",
                    )
                ]
            ),
        ]
    )
    ctx = PipelineContext(
        config=RunConfig("Co", docs, tmp_path / "out"),
        document_store=LocalTxtDocumentStore(docs),
        extractions=ext,
    )
    ConsistencyStage().run(ctx)
    assert len(ctx.inconsistencies) >= 1


def test_pipeline_mock_e2e(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "one.txt").write_text("ARR is $10M.", encoding="utf-8")
    out = tmp_path / "out"
    os.environ["MEMO_AGENT_MOCK_LLM"] = "1"
    try:
        config = RunConfig(
            company_name="Acme Test",
            docs_dir=docs,
            out_dir=out,
        )
        ctx = run_pipeline(config)
        assert ctx.report is not None
        assert ctx.report.company == "Acme Test"
        assert (out / "output.json").is_file()
        assert (out / "memo.txt").is_file()
        assert "Acme Test" in (out / "memo.txt").read_text()
    finally:
        os.environ.pop("MEMO_AGENT_MOCK_LLM", None)


def _sample_report() -> MemoReport:
    return MemoReport(
        company="Acme Test",
        generated_at="2026-01-01T00:00:00Z",
        assumptions=["Base case underwriting"],
        sections=MemoSections(
            business_model=BusinessModelSection(summary="SaaS platform", growth_drivers=["Enterprise"]),
            leverage=LeverageSection(commentary="Moderate leverage"),
            arr_nrr_analysis=ArrNrrSection(arr_usd_m=10.0),
            risks=[],
            valuation=ValuationSection(commentary="In line with comps"),
            ai_differentiation=AiDifferentiationSection(verdict="mixed", summary="Some AI claims"),
            data_gaps=["Customer cohort detail"],
        ),
    )


def test_html_exporter_writes_memo_html(tmp_path):
    report = _sample_report()
    path = HtmlMemoExporter().write(report, "memo text", tmp_path)
    assert path == tmp_path / "memo.html"
    html = path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert "Acme Test" in html
    assert "SaaS platform" in html


def test_export_stage_skips_when_no_formats(tmp_path):
    report = _sample_report()
    ctx = PipelineContext(
        config=RunConfig("Acme Test", tmp_path, tmp_path / "out"),
        document_store=LocalTxtDocumentStore(tmp_path),
        report=report,
        rendered_memo="memo text",
    )
    ExportStage().run(ctx)
    assert not (tmp_path / "out" / "memo.html").exists()


def test_pipeline_mock_e2e_html_export(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "one.txt").write_text("ARR is $10M.", encoding="utf-8")
    out = tmp_path / "out"
    os.environ["MEMO_AGENT_MOCK_LLM"] = "1"
    try:
        config = RunConfig(
            company_name="Acme Test",
            docs_dir=docs,
            out_dir=out,
            output_formats=("html",),
        )
        ctx = run_pipeline(config)
        assert ctx.report is not None
        assert (out / "memo.html").is_file()
        assert "Acme Test" in (out / "memo.html").read_text(encoding="utf-8")
        assert ctx.metadata.get("exported_formats") == ["html"]
    finally:
        os.environ.pop("MEMO_AGENT_MOCK_LLM", None)


def test_get_exporter_rejects_unknown_format():
    with pytest.raises(ValueError, match="Unsupported output format"):
        get_exporter("pdf")
