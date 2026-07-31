from __future__ import annotations

from agent_auquan.formats.base import MemoFormatExporter
from agent_auquan.formats.html import HtmlMemoExporter

_EXPORTERS: dict[str, MemoFormatExporter] = {
    HtmlMemoExporter.format_id: HtmlMemoExporter(),
}


def available_formats() -> tuple[str, ...]:
    return tuple(sorted(_EXPORTERS))


def get_exporter(format_id: str) -> MemoFormatExporter:
    key = format_id.strip().lower()
    try:
        return _EXPORTERS[key]
    except KeyError as exc:
        supported = ", ".join(available_formats()) or "(none)"
        raise ValueError(f"Unsupported output format '{format_id}'. Supported: {supported}") from exc


def register_exporter(exporter: MemoFormatExporter) -> None:
    """Register a format exporter (used when adding pdf, csv, etc.)."""
    _EXPORTERS[exporter.format_id] = exporter
