from __future__ import annotations

import time
from typing import Protocol

from agent_auquan.context import PipelineContext


class Stage(Protocol):
    name: str

    def run(self, context: PipelineContext) -> PipelineContext: ...


class PipelineOrchestrator:
    def __init__(
        self,
        stages: list[Stage],
        *,
        retry_stages: set[str] | None = None,
    ) -> None:
        self.stages = stages
        self.retry_stages = retry_stages or set()

    def run(self, context: PipelineContext) -> PipelineContext:
        for stage in self.stages:
            if context.config.verbose:
                print(f"[AGENT_AUQUAN] {stage.name}…", flush=True)
            context = self._run_stage(stage, context)
            if context.config.verbose:
                ms = context.metrics["stage_timings_ms"].get(stage.name, 0)
                print(f"[AGENT_AUQUAN] {stage.name} done ({ms:.0f} ms)", flush=True)
        return context

    def _run_stage(self, stage: Stage, context: PipelineContext) -> PipelineContext:
        attempts = 2 if stage.name in self.retry_stages else 1
        last_error: Exception | None = None
        for attempt in range(attempts):
            start = time.perf_counter()
            try:
                context = stage.run(context)
                elapsed = (time.perf_counter() - start) * 1000
                context.metrics["stage_timings_ms"][stage.name] = round(elapsed, 2)
                context.logs.append(f"{stage.name} completed in {elapsed:.0f}ms")
                return context
            except Exception as exc:
                last_error = exc
                context.logs.append(f"{stage.name} attempt {attempt + 1} failed: {exc}")
        assert last_error is not None
        raise last_error
