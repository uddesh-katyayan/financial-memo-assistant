from __future__ import annotations

from agent_auquan.context import PipelineContext
from agent_auquan.extraction_merge import merge_extractions
from agent_auquan.llm import LLMClient
from agent_auquan.prompts.registry import PromptRegistry
from agent_auquan.schema import DocumentExtraction


class ExtractionStage:
    name = "ExtractionStage"

    def __init__(self, llm: LLMClient, prompts: PromptRegistry) -> None:
        self.llm = llm
        self.prompts = prompts

    def run(self, context: PipelineContext) -> PipelineContext:
        parts: list[DocumentExtraction] = []
        company = context.config.company_name

        for i, doc in enumerate(context.documents, start=1):
            if context.config.verbose:
                print(
                    f"[AGENT_AUQUAN] extraction {i}/{len(context.documents)}: "
                    f"{doc.filename} (calling API…)",
                    flush=True,
                )
            context.logs.append(f"extraction: LLM call for {doc.filename}")
            rendered = self.prompts.render(
                "extract_document",
                company_name=company,
                source_file=doc.filename,
                document_text=doc.text,
            )
            data = self.llm.complete_json(rendered)
            parts.append(DocumentExtraction.model_validate(data))

        context.document_extractions = parts
        context.extractions = merge_extractions(parts)
        n_metrics = len(context.extractions.metrics)
        n_claims = len(context.extractions.claims)
        context.logs.append(
            f"extraction: merged {n_metrics} metric(s), {n_claims} claim(s)"
        )
        return context
