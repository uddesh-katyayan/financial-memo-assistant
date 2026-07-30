from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Type, TypeVar

from pydantic import BaseModel

from agent_auquan.prompts.registry import RenderedPrompt

T = TypeVar("T", bound=BaseModel)

# Pinned Sonnet snapshot (see https://docs.anthropic.com/en/docs/about-claude/models).
# Override with MEMO_AGENT_MODEL or --model if your account uses a different id.
DEFAULT_MODEL = "claude-sonnet-4-6"

# Cap completion size per call type (input is bounded by ingest truncation + one doc per extract).
_MAX_TOKENS_BY_PROMPT: dict[str, int] = {
    "extract_document": 4096,
    "analyze": 8192,
    "repair_json": 8192,
}


class LLMResponseError(RuntimeError):
    """LLM returned text that could not be parsed as JSON."""


@dataclass
class LLMClient:
    model: str
    max_output_tokens: int = 8192
    max_calls: int | None = None
    calls_made: int = 0
    usage: dict[str, int] = field(
        default_factory=lambda: {"input_tokens": 0, "output_tokens": 0}
    )

    def complete_json(
        self,
        prompt: RenderedPrompt,
        *,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        if self.max_calls is not None and self.calls_made >= self.max_calls:
            raise RuntimeError(
                f"LLM call budget exhausted ({self.max_calls} calls). "
                "Raise MEMO_AGENT_MAX_LLM_CALLS or reduce documents."
            )

        if os.environ.get("MEMO_AGENT_MOCK_LLM") == "1":
            self.calls_made += 1
            return _mock_response(prompt)

        from anthropic import Anthropic

        from agent_auquan.env import load_env, require_anthropic_api_key

        load_env()
        client = Anthropic(api_key=require_anthropic_api_key())
        messages = [{"role": "user", "content": prompt.user or "Respond with JSON only."}]

        limit = max_tokens or _MAX_TOKENS_BY_PROMPT.get(
            prompt.prompt_id, self.max_output_tokens
        )

        response = client.messages.create(
            model=self.model,
            max_tokens=limit,
            system=prompt.system,
            messages=messages,
        )
        self.calls_made += 1
        if response.usage:
            self.usage["input_tokens"] += response.usage.input_tokens
            self.usage["output_tokens"] += response.usage.output_tokens

        text = _collect_text(response)
        try:
            return _parse_json(text)
        except LLMResponseError as exc:
            raise LLMResponseError(
                f"{exc} (prompt_id={prompt.prompt_id}, stop_reason={response.stop_reason})"
            ) from exc

    def complete_pydantic(
        self,
        prompt: RenderedPrompt,
        model_type: Type[T],
        *,
        max_tokens: int | None = None,
    ) -> T:
        """Prefer tool-use for structured output (more reliable than free-form JSON)."""
        if self.max_calls is not None and self.calls_made >= self.max_calls:
            raise RuntimeError(
                f"LLM call budget exhausted ({self.max_calls} calls). "
                "Raise MEMO_AGENT_MAX_LLM_CALLS or reduce documents."
            )

        if os.environ.get("MEMO_AGENT_MOCK_LLM") == "1":
            self.calls_made += 1
            return model_type.model_validate(_mock_response(prompt))

        from anthropic import Anthropic

        from agent_auquan.env import load_env, require_anthropic_api_key

        load_env()
        client = Anthropic(api_key=require_anthropic_api_key())
        limit = max_tokens or _MAX_TOKENS_BY_PROMPT.get(
            prompt.prompt_id, self.max_output_tokens
        )
        schema = model_type.model_json_schema()
        tool_name = "submit_memo_report"

        response = client.messages.create(
            model=self.model,
            max_tokens=limit,
            system=prompt.system,
            messages=[
                {"role": "user", "content": prompt.user or "Submit the structured report."}
            ],
            tools=[
                {
                    "name": tool_name,
                    "description": "Submit the IC credit memo as structured JSON.",
                    "input_schema": schema,
                }
            ],
            tool_choice={"type": "tool", "name": tool_name},
        )
        self.calls_made += 1
        if response.usage:
            self.usage["input_tokens"] += response.usage.input_tokens
            self.usage["output_tokens"] += response.usage.output_tokens

        for block in response.content:
            if getattr(block, "type", None) == "tool_use" and block.name == tool_name:
                return model_type.model_validate(block.input)

        text = _collect_text(response)
        return model_type.model_validate(_parse_json(text))


def _collect_text(response: Any) -> str:
    text = ""
    for block in response.content:
        if hasattr(block, "text"):
            text += block.text
    return text


def _parse_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        raise LLMResponseError("Model returned empty response (no JSON).")

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start >= 0:
            try:
                obj, _ = json.JSONDecoder().raw_decode(text, start)
                return obj
            except json.JSONDecodeError:
                pass
        raise LLMResponseError(
            f"Could not parse JSON from model output (preview): {text[:400]!r}"
        )


def _mock_response(prompt: RenderedPrompt) -> dict[str, Any]:
    if prompt.prompt_id == "extract_document":
        return {
            "metrics": [
                {
                    "canonical_key": "arr_usd_m",
                    "value": "18.0",
                    "unit": "USDm",
                    "source_file": "mock.txt",
                    "quote_snippet": "ARR $18M",
                    "confidence": "high",
                }
            ],
            "claims": [],
            "inconsistencies_raw": [],
        }
    return {
        "company": "Mock Co",
        "generated_at": "2026-01-01T00:00:00Z",
        "assumptions": ["Mock run"],
        "sections": {
            "business_model": {
                "summary": "Mock business.",
                "growth_drivers": ["SaaS"],
                "one_off_flags": [],
            },
            "leverage": {
                "current_net_debt_usd_m": None,
                "pro_forma_net_debt_usd_m": 48.0,
                "ltm_ebitda_usd_m": -1.7,
                "forward_ebitda_usd_m": 1.6,
                "net_leverage_ltm": "N/M",
                "net_leverage_forward": "~30x",
                "commentary": "Mock",
            },
            "arr_nrr_analysis": {
                "arr_usd_m": 18.0,
                "nrr_pct": 118,
                "gross_logo_churn_pct": 6.3,
                "red_flags": [],
                "data_inconsistencies": [],
            },
            "risks": [
                {"risk": "Mock risk 1", "detail": "Detail", "mitigation": "Mitigation"},
                {"risk": "Mock risk 2", "detail": "Detail", "mitigation": "Mitigation"},
                {"risk": "Mock risk 3", "detail": "Detail", "mitigation": "Mitigation"},
            ],
            "valuation": {
                "arr_multiple_implied": 6.1,
                "comp_range_arr_multiple": "6-9x",
                "ev_usd_m_implied": 110,
                "commentary": "Mock",
            },
            "ai_differentiation": {
                "verdict": "mixed",
                "evidence_for": [],
                "evidence_against": [],
                "summary": "Mock",
            },
            "data_gaps": [],
        },
    }


def make_client(
    model: str | None = None,
    *,
    max_output_tokens: int = 8192,
    max_llm_calls: int | None = None,
) -> LLMClient:
    return LLMClient(
        model=model or os.environ.get("MEMO_AGENT_MODEL", DEFAULT_MODEL),
        max_output_tokens=max_output_tokens,
        max_calls=max_llm_calls,
    )
