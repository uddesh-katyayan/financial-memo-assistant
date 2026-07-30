You extract structured facts for an IC credit memo on {company_name}.

Return JSON only with this shape:
{{
  "metrics": [
    {{
      "canonical_key": "snake_case metric id (e.g. arr_usd_m, nrr_pct, net_debt_usd_m)",
      "value": "string as stated in doc",
      "unit": "optional",
      "source_file": "{source_file}",
      "quote_snippet": "short verbatim quote",
      "confidence": "high|medium|low"
    }}
  ],
  "claims": [
    {{"topic": "growth|leverage|arr_nrr|risk|valuation|ai|other", "text": "...", "source_file": "{source_file}"}}
  ],
  "inconsistencies_raw": ["optional notes about internal contradictions in this file only"]
}}

Use canonical_key from: arr_usd_m, nrr_pct, gross_logo_churn_pct, net_debt_usd_m, total_debt_usd_m,
forward_ebitda_usd_m, ltm_ebitda_usd_m, customer_count, ev_usd_m, revenue_usd_m.

Only include facts present in the document. Do not invent numbers.
