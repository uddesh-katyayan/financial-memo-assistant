from __future__ import annotations

from collections import defaultdict

from agent_auquan.context import PipelineContext
from agent_auquan.schema import Inconsistency


def _normalize_value(value: str) -> str:
    return value.strip().lower().replace(",", "")


class ConsistencyStage:
    name = "ConsistencyStage"

    def run(self, context: PipelineContext) -> PipelineContext:
        inconsistencies: list[Inconsistency] = []
        if not context.extractions:
            context.inconsistencies = inconsistencies
            return context

        by_key: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for m in context.extractions.metrics:
            by_key[m.canonical_key].append((m.value, m.source_file))

        for key, pairs in by_key.items():
            distinct = {_normalize_value(v) for v, _ in pairs}
            if len(distinct) <= 1:
                continue
            values = [v for v, _ in pairs]
            sources = [s for _, s in pairs]
            inconsistencies.append(
                Inconsistency(
                    canonical_key=key,
                    values=values,
                    sources=sources,
                    message=f"{key}: conflicting values across sources: {list(zip(values, sources))}",
                )
            )

        for note in context.extractions.inconsistencies_raw:
            inconsistencies.append(
                Inconsistency(
                    canonical_key="note",
                    values=[note],
                    sources=[],
                    message=note,
                )
            )

        context.inconsistencies = inconsistencies
        context.logs.append(
            f"consistency: {len(inconsistencies)} issue(s) flagged"
        )
        return context
