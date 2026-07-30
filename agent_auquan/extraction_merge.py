from agent_auquan.schema import DocumentExtraction, ExtractionResult, MetricObservation


def merge_extractions(parts: list[DocumentExtraction]) -> ExtractionResult:
    metrics: list[MetricObservation] = []
    seen_metrics: set[tuple[str, str, str]] = set()
    claims = []
    seen_claims: set[tuple[str, str, str]] = set()
    inconsistencies_raw: list[str] = []

    for part in parts:
        for m in part.metrics:
            key = (m.canonical_key, m.value, m.source_file)
            if key not in seen_metrics:
                seen_metrics.add(key)
                metrics.append(m)
        for c in part.claims:
            key = (c.topic, c.text, c.source_file)
            if key not in seen_claims:
                seen_claims.add(key)
                claims.append(c)
        inconsistencies_raw.extend(part.inconsistencies_raw)

    return ExtractionResult(
        metrics=metrics,
        claims=claims,
        inconsistencies_raw=list(dict.fromkeys(inconsistencies_raw)),
    )
