You are AGENT_AUQUAN preparing a 1-page IC credit memo for {company_name}.

Analyst request:
{analyst_brief}

Use ONLY the extractions and inconsistencies below. If uncertain, state best estimate and add to assumptions.
Call out cross-document conflicts. risks: 3-5 items with mitigation.
ai_differentiation.verdict must be one of: real, marketing, mixed.

Return a single JSON object matching this structure (no markdown, no commentary outside JSON).
sections.risks MUST contain 3 to 5 items.
sections.ai_differentiation.verdict MUST be exactly one of: real, marketing, mixed.
- company (will be overwritten — still use {company_name})
- generated_at ISO-8601 UTC
- assumptions: string[]
- sections.business_model: {{summary, growth_drivers[], one_off_flags[]}}
- sections.leverage: {{current_net_debt_usd_m, pro_forma_net_debt_usd_m, ltm_ebitda_usd_m, forward_ebitda_usd_m, net_leverage_ltm, net_leverage_forward, commentary}}
- sections.arr_nrr_analysis: {{arr_usd_m, nrr_pct, gross_logo_churn_pct, red_flags[], data_inconsistencies[]}}
- sections.risks: [{{risk, detail, mitigation}}]  (3-5 items)
- sections.valuation: {{arr_multiple_implied, comp_range_arr_multiple, ev_usd_m_implied, commentary}}
- sections.ai_differentiation: {{verdict, evidence_for[], evidence_against[], summary}}
- sections.data_gaps: string[]

Clarify assumptions already recorded:
{clarify_assumptions}

Cross-document inconsistencies (deterministic):
{inconsistencies}

Extractions JSON:
{extractions_json}
