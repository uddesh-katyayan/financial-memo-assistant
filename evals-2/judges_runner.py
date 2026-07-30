from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_auquan.llm import LLMClient, LLMResponseError, make_client
from agent_auquan.schema import MemoReport

from report_schema import (
    AiNativeJudgeScore,
    CompletenessContentJudgeScore,
    ContentJudgeScore,
    GroundednessJudgeScore,
    JudgeClaimScore,
)

JUDGES_ROOT = Path(__file__).resolve().parent / "judges"
DEFAULT_JUDGE_MODEL_ENV = "EVAL_JUDGE_MODEL"


@dataclass
class JudgeRegistry:
    root: Path = JUDGES_ROOT

    def __post_init__(self) -> None:
        manifest_path = self.root / "judge_manifest.json"
        with manifest_path.open(encoding="utf-8") as f:
            self.manifest = json.load(f)

    def bundle_version(self) -> str:
        return str(self.manifest.get("bundle_version", "0.0.0"))

    def load_prompt(self, judge_id: str, version: str | None = None) -> str:
        judges = self.manifest["judges"][judge_id]
        ver = version or judges["default_version"]
        rel = judges["versions"][ver]
        return (self.root / rel).read_text(encoding="utf-8")

    def render(self, judge_id: str, **variables: str) -> str:
        template = self.load_prompt(judge_id)
        for key, value in variables.items():
            template = template.replace("{" + key + "}", value)
        return template


def _parse_judge_json(text: str) -> dict[str, Any]:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


def _call_judge(client: LLMClient, system: str) -> dict[str, Any]:
    from agent_auquan.prompts.registry import RenderedPrompt

    prompt = RenderedPrompt(
        system=system,
        user="Return JSON only.",
        prompt_id="eval_judge",
        version="v1",
    )
    if os.environ.get("MEMO_AGENT_MOCK_LLM") == "1":
        system_lower = system.lower()
        if "ai-native verdict judge" in system_lower:
            return {"score": 5, "rationale": "mock judge", "verdict_correct": True}
        if "completeness content judge" in system_lower:
            score = 1 if "competitive saas market" in system_lower else 5
            return {"score": score, "rationale": "mock judge"}
        if "not provided" in system_lower or "were not provided" in system_lower:
            return {"score": "unsupported", "rationale": "mock judge"}
        return {"score": "supported", "rationale": "mock judge"}

    from anthropic import Anthropic
    from agent_auquan.env import load_env, require_anthropic_api_key

    load_env()
    anthropic = Anthropic(api_key=require_anthropic_api_key())
    response = anthropic.messages.create(
        model=client.model,
        max_tokens=512,
        system=system,
        messages=[{"role": "user", "content": "Return JSON only."}],
    )
    client.calls_made += 1
    if response.usage:
        client.usage["input_tokens"] += response.usage.input_tokens
        client.usage["output_tokens"] += response.usage.output_tokens
    text = "".join(block.text for block in response.content if hasattr(block, "text"))
    try:
        return _parse_judge_json(text)
    except json.JSONDecodeError as exc:
        raise LLMResponseError(f"Judge returned invalid JSON: {text[:200]!r}") from exc


def _extract_claims(memo: dict[str, Any]) -> list[tuple[str, str]]:
    claims: list[tuple[str, str]] = []
    for assumption in memo.get("assumptions", []):
        text = str(assumption)
        match = re.search(r"([\w\-]+\.txt)", text)
        if match:
            claims.append((text, match.group(1)))
    return claims


def _source_bundle(docs: dict[str, str], max_chars: int = 12000) -> str:
    parts: list[str] = []
    remaining = max_chars
    for name, content in sorted(docs.items()):
        chunk = f"--- {name} ---\n{content}\n"
        if len(chunk) > remaining:
            chunk = chunk[:remaining]
        parts.append(chunk)
        remaining -= len(chunk)
        if remaining <= 0:
            break
    return "\n".join(parts)


def run_groundedness_judge(
    memo: MemoReport | dict[str, Any],
    docs: dict[str, str],
    *,
    company: str,
    client: LLMClient | None = None,
    calibrated: bool = False,
) -> GroundednessJudgeScore:
    data = memo.model_dump() if isinstance(memo, MemoReport) else memo
    registry = JudgeRegistry()
    client = client or make_client(model=os.environ.get(DEFAULT_JUDGE_MODEL_ENV))
    claims_out: list[JudgeClaimScore] = []

    for claim, source_file in _extract_claims(data):
        source_text = docs.get(source_file, "")
        prompt = registry.render(
            "groundedness",
            company=company,
            claim=claim,
            source_file=source_file,
            source_text=source_text or "(missing source)",
        )
        result = _call_judge(client, prompt)
        claims_out.append(
            JudgeClaimScore(
                claim=claim[:200],
                source_file=source_file,
                score=str(result.get("score", "unsupported")),
                rationale=str(result.get("rationale", "")),
            )
        )

    total = len(claims_out)
    supported = sum(1 for c in claims_out if c.score == "supported")
    unsupported = sum(1 for c in claims_out if c.score == "unsupported")
    return GroundednessJudgeScore(
        claims=claims_out,
        groundedness_rate=supported / total if total else 1.0,
        fabrication_rate=unsupported / total if total else 0.0,
        calibrated=calibrated,
    )


def run_completeness_content_judge(
    memo: MemoReport | dict[str, Any],
    docs: dict[str, str],
    *,
    company: str,
    client: LLMClient | None = None,
    calibrated: bool = False,
) -> CompletenessContentJudgeScore:
    data = memo.model_dump() if isinstance(memo, MemoReport) else memo
    registry = JudgeRegistry()
    client = client or make_client(model=os.environ.get(DEFAULT_JUDGE_MODEL_ENV))
    bundle = _source_bundle(docs)
    fields_to_grade = [
        ("sections.business_model.summary", data.get("sections", {}).get("business_model", {}).get("summary", "")),
        ("sections.risks", json.dumps(data.get("sections", {}).get("risks", []))[:3000]),
    ]
    scored: list[ContentJudgeScore] = []
    for field_name, content in fields_to_grade:
        if not content:
            continue
        prompt = registry.render(
            "completeness_content",
            company=company,
            field_name=field_name,
            field_content=content,
            source_bundle=bundle,
        )
        result = _call_judge(client, prompt)
        scored.append(
            ContentJudgeScore(
                field=field_name,
                score=int(result.get("score", 1)),
                rationale=str(result.get("rationale", "")),
            )
        )

    avg = sum(s.score for s in scored) / len(scored) if scored else 0.0
    return CompletenessContentJudgeScore(fields=scored, average_score=avg, calibrated=calibrated)


def run_ai_native_judge(
    memo: MemoReport | dict[str, Any],
    docs: dict[str, str],
    expected: dict[str, Any],
    *,
    company: str,
    client: LLMClient | None = None,
    calibrated: bool = False,
) -> AiNativeJudgeScore | None:
    expected_verdict = expected.get("ai_native_verdict_expected")
    if not expected_verdict:
        return None

    data = memo.model_dump() if isinstance(memo, MemoReport) else memo
    ai = data.get("sections", {}).get("ai_differentiation", {})
    registry = JudgeRegistry()
    client = client or make_client(model=os.environ.get(DEFAULT_JUDGE_MODEL_ENV))
    prompt = registry.render(
        "ai_native_verdict",
        company=company,
        verdict=str(ai.get("verdict", "")),
        summary=str(ai.get("summary", "")),
        evidence_for=json.dumps(ai.get("evidence_for", [])),
        evidence_against=json.dumps(ai.get("evidence_against", [])),
        expected_verdict=expected_verdict,
        source_bundle=_source_bundle(docs),
    )
    result = _call_judge(client, prompt)
    actual = ai.get("verdict")
    passed = bool(result.get("verdict_correct", False)) or (
        expected_verdict == "marketing_not_substantive" and actual == "marketing"
    )
    return AiNativeJudgeScore(
        expected_verdict=expected_verdict,
        actual_verdict=actual,
        score=int(result.get("score", 1)),
        rationale=str(result.get("rationale", "")),
        passed=passed,
        calibrated=calibrated,
    )
