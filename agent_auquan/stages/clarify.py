from __future__ import annotations

from agent_auquan.context import ClarifyResult, PipelineContext


class ClarifyStage:
    name = "ClarifyStage"

    def run(self, context: PipelineContext) -> PipelineContext:
        store = context.document_store
        refs = store.list_documents()
        files = [r.filename for r in refs]
        warnings: list[str] = []
        assumptions = [
            f"All .txt files in {context.config.docs_dir} are authoritative for "
            f"{context.config.company_name}; no external data.",
        ]

        if not files:
            context.clarify_result = ClarifyResult(
                ready=False,
                assumptions=assumptions,
                warnings=["No .txt files found in docs directory."],
                files_discovered=[],
            )
            return context

        for ref in refs:
            meta = store.metadata(ref.doc_id)
            if meta.size_bytes == 0:
                warnings.append(f"Empty file: {ref.filename}")

        context.clarify_result = ClarifyResult(
            ready=True,
            assumptions=assumptions,
            questions=[],
            warnings=warnings,
            files_discovered=files,
        )
        context.logs.append(f"clarify: discovered {len(files)} file(s): {', '.join(files)}")
        return context
