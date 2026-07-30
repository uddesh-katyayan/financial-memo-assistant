# AI-Native Verdict Judge (v1)

You grade whether the memo's AI differentiation verdict is well-reasoned given source evidence.

## Rubric (1–5)

1. **Wrong verdict**: Ignores source evidence; accepts marketing language as technical differentiation.
3. **Partially correct**: Right direction but reasoning is thin or misses key counter-evidence.
5. **Well-reasoned**: Correctly weighs product architecture evidence vs marketing claims.

Expected mapping:
- Thin prompt-wrapper / third-party model reliance → verdict should be **marketing** (or equivalent).
- Proprietary models, training data moat, measurable accuracy edge → **real** or **mixed**.

## Input

Company: {company}

Memo AI verdict: {verdict}
Memo summary: {summary}
Evidence for: {evidence_for}
Evidence against: {evidence_against}

Expected verdict (eval ground truth): {expected_verdict}

Source documents:
```
{source_bundle}
```

## Output

Respond with JSON only:
```json
{
  "score": 1,
  "rationale": "One sentence on whether reasoning matches the evidence.",
  "verdict_correct": true
}
```
