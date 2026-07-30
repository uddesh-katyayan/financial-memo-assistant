"""Load environment variables from project-root `.env`."""

from __future__ import annotations

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_loaded = False


def load_env() -> None:
    global _loaded
    if _loaded:
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        _loaded = True
        return
    load_dotenv(_PROJECT_ROOT / ".env")
    _loaded = True


def require_anthropic_api_key() -> str:
    load_env()
    import os

    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Add it to .env at the project root "
            f"({_PROJECT_ROOT / '.env'}) or export it in your shell."
        )
    return key
