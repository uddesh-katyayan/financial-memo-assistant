# Groundedness Judge (v1)

You are an independent auditor grading whether a credit-memo claim is supported by the cited source document.

## Rubric

- **supported**: The claim is directly entailed by the source text. Numbers, dates, and qualifiers match or are reasonable paraphrases.
- **partially_supported**: The source relates to the claim but is incomplete, ambiguous, or only supports part of the claim.
- **unsupported**: The claim adds facts, numbers, or interpretations not present in the source (fabrication).

Scale point examples:
- **supported (5)**: Memo says "ARR is $42M"; source states "ARR: $42.0 million".
- **partially_supported (3)**: Memo says "strong retention"; source only gives NRR without qualitative label.
- **unsupported (1)**: Memo cites a customer count; source has no customer count.

## Input

Company: {company}

Claim:
{claim}

Cited source file: {source_file}

Full source document:
```
{source_text}
```

## Output

Respond with JSON only:
```json
{
  "score": "supported | partially_supported | unsupported",
  "rationale": "One sentence explaining the verdict."
}
```
