import os
from pathlib import Path

import pytest

from agent_auquan.config import RunConfig
from agent_auquan.cli import run_pipeline
from agent_auquan.extraction_merge import merge_extractions
from agent_auquan.prompts.registry import PromptRegistry
from agent_auquan.schema import DocumentExtraction, MetricObservation
from agent_auquan.stages.consistency import ConsistencyStage
from agent_auquan.context import PipelineContext
from agent_auquan.document_store import LocalTxtDocumentStore


def test_prompt_manifest_files_exist():
    reg = PromptRegistry()
    assert reg.bundle_version() == "1.0.0"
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
