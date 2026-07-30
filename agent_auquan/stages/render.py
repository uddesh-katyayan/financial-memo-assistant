from __future__ import annotations

import json
from datetime import datetime, timezone

from agent_auquan import AGENT_NAME
from agent_auquan.context import PipelineContext
from agent_auquan.schema import MemoReport


def render_memo_text(report: MemoReport) -> str:
    s = report.sections
    lines = [
        f"IC CREDIT MEMO — {report.company}",
        f"Generated: {report.generated_at}",
        f"Agent: {AGENT_NAME}",
        "",
        "ASSUMPTIONS",
        *[f"  • {a}" for a in report.assumptions],
        "",
        "BUSINESS MODEL",
        f"  {s.business_model.summary}",
        "  Growth drivers:",
        *[f"    - {g}" for g in s.business_model.growth_drivers],
        "  One-off flags:",
        *[f"    - {o}" for o in s.business_model.one_off_flags],
        "",
        "LEVERAGE",
        f"  Pro-forma net debt (USDm): {s.leverage.pro_forma_net_debt_usd_m}",
        f"  LTM EBITDA (USDm): {s.leverage.ltm_ebitda_usd_m}",
        f"  Forward EBITDA (USDm): {s.leverage.forward_ebitda_usd_m}",
        f"  Net leverage (LTM): {s.leverage.net_leverage_ltm}",
        f"  Net leverage (forward): {s.leverage.net_leverage_forward}",
        f"  {s.leverage.commentary}",
        "",
        "ARR / NRR",
        f"  ARR (USDm): {s.arr_nrr_analysis.arr_usd_m}",
        f"  NRR (%): {s.arr_nrr_analysis.nrr_pct}",
        f"  Gross logo churn (%): {s.arr_nrr_analysis.gross_logo_churn_pct}",
        "  Red flags:",
        *[f"    - {r}" for r in s.arr_nrr_analysis.red_flags],
        "  Data inconsistencies:",
        *[f"    - {d}" for d in s.arr_nrr_analysis.data_inconsistencies],
        "",
        "RISKS",
    ]
    for i, r in enumerate(s.risks, 1):
        lines.extend(
            [
                f"  {i}. {r.risk}",
                f"     {r.detail}",
                f"     Mitigation: {r.mitigation}",
            ]
        )
    lines.extend(
        [
            "",
            "VALUATION",
            f"  Implied ARR multiple: {s.valuation.arr_multiple_implied}",
            f"  Comp range: {s.valuation.comp_range_arr_multiple}",
            f"  Implied EV (USDm): {s.valuation.ev_usd_m_implied}",
            f"  {s.valuation.commentary}",
            "",
            "AI DIFFERENTIATION",
            f"  Verdict: {s.ai_differentiation.verdict}",
            f"  {s.ai_differentiation.summary}",
            "  Evidence for:",
            *[f"    - {e}" for e in s.ai_differentiation.evidence_for],
            "  Evidence against:",
            *[f"    - {e}" for e in s.ai_differentiation.evidence_against],
            "",
            "DATA GAPS",
            *[f"  • {g}" for g in s.data_gaps],
        ]
    )
    return "\n".join(lines).strip() + "\n"


class RenderStage:
    name = "RenderStage"

    def run(self, context: PipelineContext) -> PipelineContext:
        if not context.report:
            raise ValueError("No report to render")
        context.rendered_memo = render_memo_text(context.report)

        out = context.config.out_dir
        out.mkdir(parents=True, exist_ok=True)
        (out / "output.json").write_text(
            context.report.model_dump_json(indent=2), encoding="utf-8"
        )
        (out / "memo.txt").write_text(context.rendered_memo, encoding="utf-8")

        log_lines = list(context.logs)
        log_header = (
            f"# {AGENT_NAME} pipeline log — "
            f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        )
        (out / "pipeline.log").write_text(
            log_header + "\n".join(log_lines) + "\n", encoding="utf-8"
        )

        llm = context.llm
        run_meta = {
            "agent": AGENT_NAME,
            "company_name": context.config.company_name,
            "model": context.metadata.get("model"),
            "prompt_bundle_id": context.metadata.get("prompt_bundle_id"),
            "prompt_bundle_version": context.metadata.get("prompt_bundle_version"),
            "prompt_versions": context.metadata.get("prompt_versions"),
            "stage_timings_ms": context.metrics.get("stage_timings_ms"),
            "llm_calls": llm.calls_made if llm else context.metrics.get("llm_calls"),
            "llm_usage": dict(llm.usage) if llm else context.metrics.get("llm_usage"),
            "truncated": context.metadata.get("truncated", False),
            "files_ingested": context.metadata.get("files_ingested", []),
            "logs": log_lines,
        }
        (out / "run_meta.json").write_text(
            json.dumps(run_meta, indent=2), encoding="utf-8"
        )
        context.logs.append("render: wrote output.json, memo.txt, run_meta.json, pipeline.log")
        return context
