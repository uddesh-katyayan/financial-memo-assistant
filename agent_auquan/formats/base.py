from __future__ import annotations

from pathlib import Path
from typing import Protocol

from agent_auquan.schema import MemoReport


class MemoFormatExporter(Protocol):
    """Write a rendered memo to an additional output format."""

    format_id: str
    filename: str

    def write(self, report: MemoReport, memo_text: str, out_dir: Path) -> Path:
        """Write the memo under out_dir and return the file path."""
        ...
