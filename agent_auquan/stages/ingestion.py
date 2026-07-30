from __future__ import annotations

from agent_auquan.context import Document, PipelineContext


def _truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    half = max_chars // 2
    head = text[:half]
    tail = text[-half:]
    return f"{head}\n\n[... truncated ...]\n\n{tail}", True


class IngestionStage:
    name = "IngestionStage"

    def run(self, context: PipelineContext) -> PipelineContext:
        max_chars = context.config.max_chars_per_file
        docs: list[Document] = []
        any_truncated = False

        for ref in context.document_store.list_documents():
            raw = context.document_store.read_document(ref.doc_id)
            text, truncated = _truncate_text(raw, max_chars)
            any_truncated = any_truncated or truncated
            docs.append(
                Document(
                    doc_id=ref.doc_id,
                    filename=ref.filename,
                    text=text,
                    truncated=truncated,
                )
            )

        context.documents = docs
        if any_truncated:
            context.metadata["truncated"] = True
        context.metadata["files_ingested"] = [d.filename for d in docs]
        context.logs.append(
            f"ingestion: loaded {len(docs)} document(s)"
            + (" (some truncated)" if any_truncated else "")
        )
        return context
