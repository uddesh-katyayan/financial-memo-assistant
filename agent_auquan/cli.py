from __future__ import annotations

from pathlib import Path
import argparse

from agent_auquan import AGENT_NAME
from agent_auquan.config import RunConfig
from agent_auquan.context import PipelineContext
from agent_auquan.document_store import LocalTxtDocumentStore
from agent_auquan.llm import LLMClient, make_client
from agent_auquan.orchestrator import PipelineOrchestrator
from agent_auquan.prompts.registry import PromptRegistry
from agent_auquan.stages.analysis import AnalysisStage
from agent_auquan.stages.clarify import ClarifyStage
from agent_auquan.stages.consistency import ConsistencyStage
from agent_auquan.stages.extraction import ExtractionStage
from agent_auquan.stages.ingestion import IngestionStage
from agent_auquan.formats import available_formats, get_exporter
from agent_auquan.stages.export import ExportStage
from agent_auquan.stages.render import RenderStage


def build_orchestrator(llm: LLMClient, prompts: PromptRegistry) -> PipelineOrchestrator:
    stages = [
        ClarifyStage(),
        IngestionStage(),
        ExtractionStage(llm, prompts),
        ConsistencyStage(),
        AnalysisStage(llm, prompts),
        RenderStage(),
        ExportStage(),
    ]
    return PipelineOrchestrator(stages)


def run_pipeline(config: RunConfig) -> PipelineContext:
    prompts = PromptRegistry()
    llm = make_client(
        config.model,
        max_output_tokens=config.max_output_tokens,
        max_llm_calls=config.max_llm_calls,
    )
    store = LocalTxtDocumentStore(config.docs_dir)

    if not store.list_documents():
        raise SystemExit("No documents found in docs directory.")

    context = PipelineContext(config=config, document_store=store, llm=llm)
    context.metadata["agent"] = AGENT_NAME
    context.metadata["model"] = llm.model
    context.metadata["prompt_bundle_id"] = prompts.bundle_id()
    context.metadata["prompt_bundle_version"] = prompts.bundle_version()
    context.metadata["prompt_versions"] = prompts.resolved_versions()

    context.logs.append(f"agent={AGENT_NAME}")
    context.logs.append(f"company={config.company_name}")
    context.logs.append(f"docs_dir={config.docs_dir.resolve()}")
    context.logs.append(f"model={llm.model}")
    context.logs.append(
        f"prompt_bundle={context.metadata['prompt_bundle_id']}@"
        f"{context.metadata['prompt_bundle_version']}"
    )

    orchestrator = build_orchestrator(llm, prompts)
    context = orchestrator.run(context)
    if context.llm:
        context.metrics["llm_calls"] = context.llm.calls_made
        context.metrics["llm_usage"] = dict(context.llm.usage)
    return context


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(description=f"{AGENT_NAME} — IC credit memo pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run full pipeline")
    run_p.add_argument("--company", help="Deal / company name for this run")
    run_p.add_argument("--docs-dir", type=Path, help="Directory of .txt sources")
    run_p.add_argument(
        "--case",
        help="Eval case name (resolves company and docs-dir from evals/cases/)",
    )
    run_p.add_argument("--out-dir", type=Path, default=Path("out"), help="Output directory")
    run_p.add_argument("--assume-defaults", action="store_true", default=True)
    run_p.add_argument(
        "--model",
        default=None,
        help="Anthropic model id (default: MEMO_AGENT_MODEL env or claude-sonnet-4-6)",
    )
    run_p.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress progress messages while running",
    )
    run_p.add_argument(
        "--format",
        action="append",
        dest="output_formats",
        metavar="FORMAT",
        choices=available_formats(),
        help=(
            "Additional memo output format (repeatable). "
            f"Supported: {', '.join(available_formats()) or 'none'}"
        ),
    )

    args = parser.parse_args(argv)

    if args.command == "run":
        company = args.company
        docs_dir = args.docs_dir

        if args.case:
            from evals.case_loader import resolve_case_run

            case_company, case_docs = resolve_case_run(args.case)
            company = company or case_company
            docs_dir = docs_dir or case_docs

        if not company or not str(company).strip():
            raise SystemExit("--company is required (or use --case)")
        if docs_dir is None:
            raise SystemExit("--docs-dir is required (or use --case)")

        config = RunConfig(
            company_name=company,
            docs_dir=docs_dir,
            out_dir=args.out_dir,
            assume_defaults=args.assume_defaults,
            model=args.model,
            verbose=not args.quiet,
            output_formats=tuple(args.output_formats or ()),
        )
        context = run_pipeline(config)
        out = config.out_dir
        print(f"Wrote {out / 'output.json'}")
        print(f"Wrote {out / 'memo.txt'}")
        for format_id in config.output_formats:
            print(f"Wrote {out / get_exporter(format_id).filename}")
        print(f"Wrote {out / 'run_meta.json'}")
        print(f"Wrote {out / 'pipeline.log'}")
        if context.inconsistencies:
            print(f"Flagged {len(context.inconsistencies)} cross-source inconsistency(ies).")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
