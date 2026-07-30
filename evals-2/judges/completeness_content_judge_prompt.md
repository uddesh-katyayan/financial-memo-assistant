# Completeness Content Judge (v1)

You grade whether narrative memo content is substantive and company-specific vs generic boilerplate.

## Rubric (1–5)

1. **Generic filler**: Could apply to any SaaS company; no document-specific facts.
3. **Mixed**: Some specifics but heavy template language; mitigations are vague.
5. **Substantive**: Names concrete facts from the documents (metrics, risks, products) with specific mitigations.

Examples:
- **1**: "The company faces competitive risks in a dynamic market."
- **3**: "Healthcare concentration is a risk; management has contracts in place."
- **5**: "35% ARR in healthcare distributors; mitigated by multi-year contracts with top 3 accounts named in banker notes."

## Input

Company: {company}

Field: {field_name}

Memo content:
```
{field_content}
```

Source documents (excerpt bundle):
```
{source_bundle}
```

## Output

Respond with JSON only:
```json
{
  "score": 1,
  "rationale": "One sentence explaining the score."
}
```
