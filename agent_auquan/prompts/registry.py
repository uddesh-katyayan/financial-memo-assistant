from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

_PROMPTS_ROOT = Path(__file__).resolve().parent


@dataclass
class RenderedPrompt:
    system: str
    user: str
    prompt_id: str
    version: str


class PromptRegistry:
    def __init__(self, manifest_path: Path | None = None) -> None:
        path = manifest_path or _PROMPTS_ROOT / "manifest.yaml"
        with path.open(encoding="utf-8") as f:
            self._manifest = yaml.safe_load(f)
        self._root = path.parent

    def bundle_id(self) -> str:
        return self._manifest["bundle_id"]

    def bundle_version(self) -> str:
        return str(self._manifest["bundle_version"])

    def resolved_versions(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for pid, spec in self._manifest.get("prompts", {}).items():
            out[pid] = spec["default_version"]
        return out

    def load_analyst_brief(self) -> str:
        spec = self._manifest["shared"]["analyst_brief"]
        ver = spec["default_version"]
        rel = spec["versions"][ver]
        return (self._root / rel).read_text(encoding="utf-8")

    def render(self, prompt_id: str, *, version: str | None = None, **variables: str) -> RenderedPrompt:
        spec = self._manifest["prompts"][prompt_id]
        ver = version or spec["default_version"]
        files = spec["versions"][ver]
        system_tpl = (self._root / files["system"]).read_text(encoding="utf-8")
        user = ""
        if "user" in files:
            user_tpl = (self._root / files["user"]).read_text(encoding="utf-8")
            user = user_tpl.format(**variables)
        system = system_tpl.format(**variables)
        return RenderedPrompt(system=system, user=user, prompt_id=prompt_id, version=ver)
