from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_auquan.llm import LLMClient, LLMResponseError, make_client
from agent_auquan.schema import MemoReport

from report_schema import GroundednessJudgeScore, JudgeClaimScore

JUDGES_ROOT = Path(__file__).resolve().parent / "judges"
CALIBRATION_FILE = Path(__file__).resolve().parent / "calibration" / "calibration_results.json"
DEFAULT_JUDGE_MODEL_ENV = "EVAL_JUDGE_MODEL"


def judges_calibrated() -> bool:
    if not CALIBRATION_FILE.is_file():
        return False
    with CALIBRATION_FILE.open(encoding="utf-8") as f:
        data = json.load(f)
    if not data.get("calibration_run_at"):
        return False
    registry = JudgeRegistry()
    recorded = str(data.get("judge_bundle_version", ""))
    return recorded == registry.bundle_version()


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
    if not text:
        raise json.JSONDecodeError("empty", "", 0)

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    else:
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text).strip()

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

    score_match = re.search(
        r'"score"\s*:\s*"(supported|partially_supported|unsupported)"',
        text,
    )
    if score_match:
        rationale_match = re.search(r'"rationale"\s*:\s*"(.*?)(?:"|$)', text, re.DOTALL)
        rationale = rationale_match.group(1) if rationale_match else ""
        rationale = rationale.replace('\\"', '"').strip()
        return {"score": score_match.group(1), "rationale": rationale or "(recovered from malformed JSON)"}

    raise json.JSONDecodeError("unparseable judge JSON", text, 0)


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
        if "not provided" in system_lower or "no financial metrics disclosed" in system_lower:
            return {"score": "unsupported", "rationale": "mock judge"}
        if "strong recurring revenue momentum" in system_lower:
            return {"score": "partially_supported", "rationale": "mock judge"}
        return {"score": "supported", "rationale": "mock judge"}

    from anthropic import Anthropic
    from agent_auquan.env import load_env, require_anthropic_api_key

    load_env()
    anthropic = Anthropic(api_key=require_anthropic_api_key())
    user_msg = "Return valid JSON only (no markdown fences). Keep rationale under 25 words."
    response = anthropic.messages.create(
        model=client.model,
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": user_msg}],
    )
    client.calls_made += 1
    if response.usage:
        client.usage["input_tokens"] += response.usage.input_tokens
        client.usage["output_tokens"] += response.usage.output_tokens
    text = "".join(block.text for block in response.content if hasattr(block, "text"))
    try:
        return _parse_judge_json(text)
    except json.JSONDecodeError:
        retry = anthropic.messages.create(
            model=client.model,
            max_tokens=1024,
            system=system,
            messages=[
                {"role": "user", "content": user_msg},
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": (
                        "That was not valid JSON. Reply with a single JSON object only: "
                        '{"score":"supported|partially_supported|unsupported","rationale":"..."}'
                    ),
                },
            ],
        )
        client.calls_made += 1
        if retry.usage:
            client.usage["input_tokens"] += retry.usage.input_tokens
            client.usage["output_tokens"] += retry.usage.output_tokens
        retry_text = "".join(block.text for block in retry.content if hasattr(block, "text"))
        try:
            return _parse_judge_json(retry_text)
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                f"Judge returned invalid JSON: {retry_text[:200]!r}"
            ) from exc


def _extract_claims(memo: dict[str, Any]) -> list[tuple[str, list[str]]]:
    claims: list[tuple[str, list[str]]] = []
    for assumption in memo.get("assumptions", []):
        text = str(assumption)
        files = re.findall(r"([\w\-]+\.txt)", text)
        if not files:
            continue
        unique: list[str] = []
        for name in files:
            if name not in unique:
                unique.append(name)
        claims.append((text, unique))
    return claims


def _format_cited_sources(docs: dict[str, str], source_files: list[str]) -> tuple[str, str]:
    blocks: list[str] = []
    for name in source_files:
        body = docs.get(name, "(missing source)")
        blocks.append(f"### {name}\n```\n{body}\n```")
    return ", ".join(source_files), "\n\n".join(blocks)


def _claim_grounding_weight(score: str) -> float:
    if score == "supported":
        return 1.0
    if score == "partially_supported":
        return 0.5
    return 0.0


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

    for claim, source_files in _extract_claims(data):
        source_file, source_text = _format_cited_sources(docs, source_files)
        prompt = registry.render(
            "groundedness",
            company=company,
            claim=claim,
            source_file=source_file,
            source_text=source_text,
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
    groundedness_rate = (
        sum(_claim_grounding_weight(c.score) for c in claims_out) / total if total else 1.0
    )
    unsupported = sum(1 for c in claims_out if c.score == "unsupported")
    return GroundednessJudgeScore(
        claims=claims_out,
        groundedness_rate=groundedness_rate,
        fabrication_rate=unsupported / total if total else 0.0,
        calibrated=calibrated,
    )
