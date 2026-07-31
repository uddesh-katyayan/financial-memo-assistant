from __future__ import annotations

import json

from pydantic import ValidationError

from agent_auquan.context import PipelineContext
from agent_auquan.llm import LLMClient, LLMResponseError
from agent_auquan.prompts.registry import PromptRegistry
from agent_auquan.schema import MemoReport


class AnalysisStage:
    name = "AnalysisStage"

    def __init__(self, llm: LLMClient, prompts: PromptRegistry) -> None:
        self.llm = llm
        self.prompts = prompts

    def run(self, context: PipelineContext) -> PipelineContext:
        company = context.config.company_name
        clarify = context.clarify_result
        assumptions = "\n".join(clarify.assumptions) if clarify else ""
        inc_lines = "\n".join(i.message for i in context.inconsistencies)
        extractions_json = (
            context.extractions.model_dump_json(indent=2)
            if context.extractions
            else "{}"
        )

        if context.config.verbose:
            print("[AGENT_AUQUAN] analysis: synthesizing memo JSON (calling API…)…", flush=True)

        files = clarify.files_discovered if clarify else []
        source_files = ", ".join(files) if files else "(see Extractions JSON)"

        rendered = self.prompts.render(
            "analyze",
            company_name=company,
            analyst_brief=self.prompts.load_analyst_brief(),
            clarify_assumptions=assumptions,
            inconsistencies=inc_lines or "(none detected)",
            extractions_json=extractions_json,
            source_files=source_files,
        )

        report = self._synthesize_report(context, rendered, company)

        if report is None:
            if context.config.verbose:
                print("[AGENT_AUQUAN] analysis: repair pass (calling API…)…", flush=True)
            err = context.metadata.get("last_validation_error", "")
            prev = json.dumps(context.metadata.get("last_analyze_payload", {}))
            if len(prev) > 12_000:
                prev = prev[:12_000] + "\n... [truncated]"
            repair = self.prompts.render(
                "repair_json",
                company_name=company,
                validation_errors=err,
                previous_json=prev,
            )
            report = self._synthesize_report(context, repair, company)

        if report is None:
            hint = context.metadata.get("last_json_error") or context.metadata.get(
                "last_validation_error", "unknown"
            )
            raise ValueError(f"Failed to produce valid MemoReport after repair. {hint}")

        context.report = report.model_copy(update={"company": company})
        context.logs.append("analysis: memo JSON validated")
        return context

    def _synthesize_report(
        self,
        context: PipelineContext,
        rendered,
        company: str,
    ) -> MemoReport | None:
        try:
            report = self.llm.complete_pydantic(rendered, MemoReport)
            context.metadata["last_analyze_payload"] = report.model_dump()
            return self._finalize_report(context, report.model_dump(), company)
        except (LLMResponseError, ValidationError) as exc:
            context.metadata["last_json_error"] = str(exc)
            context.logs.append(f"analysis: structured output failed ({exc})")

        try:
            data = self.llm.complete_json(rendered)
            context.metadata["last_analyze_payload"] = data
            return self._finalize_report(context, data, company)
        except LLMResponseError as exc:
            context.metadata["last_json_error"] = str(exc)
            context.logs.append(f"analysis: JSON parse failed ({exc})")
            return None

    def _finalize_report(
        self, context: PipelineContext, data: dict, company: str
    ) -> MemoReport | None:
        data = dict(data)
        data["company"] = company
        if not data.get("generated_at"):
            data["generated_at"] = MemoReport.now_iso()
        try:
            return MemoReport.model_validate(data)
        except ValidationError as exc:
            context.metadata["last_validation_error"] = str(exc)
            return None
