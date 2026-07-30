#!/usr/bin/env python3
"""Entry point for AGENT_AUQUAN (see agent_auquan/cli.py)."""

from agent_auquan.env import load_env

load_env()

from agent_auquan.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
