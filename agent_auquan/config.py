from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


MAX_CHARS_PER_FILE = 80_000
DEFAULT_MAX_OUTPUT_TOKENS = int(os.environ.get("MEMO_AGENT_MAX_OUTPUT_TOKENS", "8192"))
DEFAULT_MAX_LLM_CALLS = os.environ.get("MEMO_AGENT_MAX_LLM_CALLS")
DEFAULT_MAX_LLM_CALLS_INT: int | None = (
    int(DEFAULT_MAX_LLM_CALLS) if DEFAULT_MAX_LLM_CALLS else None
)


@dataclass
class RunConfig:
    company_name: str
    docs_dir: Path
    out_dir: Path
    assume_defaults: bool = True
    max_chars_per_file: int = MAX_CHARS_PER_FILE
    model: str | None = None  # env MEMO_AGENT_MODEL
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    max_llm_calls: int | None = DEFAULT_MAX_LLM_CALLS_INT
    verbose: bool = True
    output_formats: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.company_name.strip():
            raise ValueError("--company is required")
        self.docs_dir = Path(self.docs_dir)
        self.out_dir = Path(self.out_dir)
        self.output_formats = tuple(
            dict.fromkeys(fmt.strip().lower() for fmt in self.output_formats if fmt.strip())
        )
