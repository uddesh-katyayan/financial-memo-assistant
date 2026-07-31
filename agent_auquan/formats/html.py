from __future__ import annotations

import html
from pathlib import Path

from agent_auquan import AGENT_NAME
from agent_auquan.schema import MemoReport, RiskItem


def _esc(value: object) -> str:
    if value is None:
        return ""
    return html.escape(str(value))


def _list_items(items: list[str]) -> str:
    if not items:
        return '<p class="muted">None</p>'
    return "<ul>" + "".join(f"<li>{_esc(item)}</li>" for item in items) + "</ul>"


def _metric_row(label: str, value: object) -> str:
    return (
        f"<tr><th scope=\"row\">{_esc(label)}</th>"
        f"<td>{_esc(value) if value is not None else '—'}</td></tr>"
    )


def _risks_html(risks: list[RiskItem]) -> str:
    if not risks:
        return '<p class="muted">None</p>'
    blocks = []
    for index, risk in enumerate(risks, 1):
        blocks.append(
            "<article class=\"risk\">"
            f"<h3>{index}. {_esc(risk.risk)}</h3>"
            f"<p>{_esc(risk.detail)}</p>"
            f"<p><strong>Mitigation:</strong> {_esc(risk.mitigation)}</p>"
            "</article>"
        )
    return "\n".join(blocks)


def render_memo_html(report: MemoReport) -> str:
    sections = report.sections
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>IC Credit Memo — {_esc(report.company)}</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f7f4ef;
      --paper: #ffffff;
      --ink: #1f2933;
      --muted: #5f6c7b;
      --accent: #0f4c5c;
      --border: #d9e2ec;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      background: var(--bg);
      color: var(--ink);
      line-height: 1.55;
    }}
    main {{
      max-width: 920px;
      margin: 2rem auto;
      padding: 2.5rem;
      background: var(--paper);
      border: 1px solid var(--border);
      box-shadow: 0 12px 40px rgba(15, 76, 92, 0.08);
    }}
    header {{
      border-bottom: 3px solid var(--accent);
      margin-bottom: 2rem;
      padding-bottom: 1rem;
    }}
    h1 {{
      margin: 0 0 0.5rem;
      font-size: 1.9rem;
      color: var(--accent);
    }}
    .meta {{
      color: var(--muted);
      font-size: 0.95rem;
      font-family: ui-sans-serif, system-ui, sans-serif;
    }}
    section {{
      margin: 2rem 0;
    }}
    h2 {{
      font-size: 1.15rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--accent);
      border-bottom: 1px solid var(--border);
      padding-bottom: 0.35rem;
      margin-bottom: 1rem;
    }}
    h3 {{
      margin: 0 0 0.5rem;
      font-size: 1rem;
    }}
    p {{ margin: 0.5rem 0; }}
    ul {{
      margin: 0.5rem 0 0.5rem 1.25rem;
      padding: 0;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 0.75rem 0;
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.95rem;
    }}
    th, td {{
      border: 1px solid var(--border);
      padding: 0.55rem 0.75rem;
      text-align: left;
      vertical-align: top;
    }}
    th {{
      width: 38%;
      background: #f0f4f8;
      font-weight: 600;
    }}
    .risk {{
      border-left: 3px solid var(--accent);
      padding: 0.25rem 0 0.25rem 1rem;
      margin: 1rem 0;
    }}
    .verdict {{
      display: inline-block;
      padding: 0.15rem 0.55rem;
      border-radius: 999px;
      background: #e3f2f5;
      color: var(--accent);
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.85rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    .muted {{ color: var(--muted); }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>IC Credit Memo — {_esc(report.company)}</h1>
      <p class="meta">Generated: {_esc(report.generated_at)} · Agent: {_esc(AGENT_NAME)}</p>
    </header>

    <section>
      <h2>Assumptions</h2>
      {_list_items(report.assumptions)}
    </section>

    <section>
      <h2>Business Model</h2>
      <p>{_esc(sections.business_model.summary)}</p>
      <h3>Growth drivers</h3>
      {_list_items(sections.business_model.growth_drivers)}
      <h3>One-off flags</h3>
      {_list_items(sections.business_model.one_off_flags)}
    </section>

    <section>
      <h2>Leverage</h2>
      <table>
        {_metric_row("Pro-forma net debt (USDm)", sections.leverage.pro_forma_net_debt_usd_m)}
        {_metric_row("LTM EBITDA (USDm)", sections.leverage.ltm_ebitda_usd_m)}
        {_metric_row("Forward EBITDA (USDm)", sections.leverage.forward_ebitda_usd_m)}
        {_metric_row("Net leverage (LTM)", sections.leverage.net_leverage_ltm)}
        {_metric_row("Net leverage (forward)", sections.leverage.net_leverage_forward)}
      </table>
      <p>{_esc(sections.leverage.commentary)}</p>
    </section>

    <section>
      <h2>ARR / NRR</h2>
      <table>
        {_metric_row("ARR (USDm)", sections.arr_nrr_analysis.arr_usd_m)}
        {_metric_row("NRR (%)", sections.arr_nrr_analysis.nrr_pct)}
        {_metric_row("Gross logo churn (%)", sections.arr_nrr_analysis.gross_logo_churn_pct)}
      </table>
      <h3>Red flags</h3>
      {_list_items(sections.arr_nrr_analysis.red_flags)}
      <h3>Data inconsistencies</h3>
      {_list_items(sections.arr_nrr_analysis.data_inconsistencies)}
    </section>

    <section>
      <h2>Risks</h2>
      {_risks_html(sections.risks)}
    </section>

    <section>
      <h2>Valuation</h2>
      <table>
        {_metric_row("Implied ARR multiple", sections.valuation.arr_multiple_implied)}
        {_metric_row("Comp range", sections.valuation.comp_range_arr_multiple)}
        {_metric_row("Implied EV (USDm)", sections.valuation.ev_usd_m_implied)}
      </table>
      <p>{_esc(sections.valuation.commentary)}</p>
    </section>

    <section>
      <h2>AI Differentiation</h2>
      <p><span class="verdict">{_esc(sections.ai_differentiation.verdict)}</span></p>
      <p>{_esc(sections.ai_differentiation.summary)}</p>
      <h3>Evidence for</h3>
      {_list_items(sections.ai_differentiation.evidence_for)}
      <h3>Evidence against</h3>
      {_list_items(sections.ai_differentiation.evidence_against)}
    </section>

    <section>
      <h2>Data Gaps</h2>
      {_list_items(sections.data_gaps)}
    </section>
  </main>
</body>
</html>
"""


class HtmlMemoExporter:
    format_id = "html"
    filename = "memo.html"

    def write(self, report: MemoReport, memo_text: str, out_dir: Path) -> Path:
        del memo_text  # HTML is rendered from structured report data.
        path = out_dir / self.filename
        path.write_text(render_memo_html(report), encoding="utf-8")
        return path
