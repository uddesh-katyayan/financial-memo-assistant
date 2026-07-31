from __future__ import annotations

from agent_auquan.context import PipelineContext
from agent_auquan.formats.registry import get_exporter


class ExportStage:
    name = "ExportStage"

    def run(self, context: PipelineContext) -> PipelineContext:
        if not context.report:
            raise ValueError("No report to export")
        if not context.rendered_memo:
            raise ValueError("No rendered memo to export")

        formats = context.config.output_formats
        if not formats:
            return context

        out = context.config.out_dir
        written: list[str] = []
        for format_id in formats:
            exporter = get_exporter(format_id)
            path = exporter.write(context.report, context.rendered_memo, out)
            written.append(path.name)

        context.metadata["exported_formats"] = list(formats)
        context.logs.append(f"export: wrote {', '.join(written)}")
        return context
