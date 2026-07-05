"""Paths, model choice, pricing, and API-key resolution.

Model choice is configurable so the eval harness can compare models on
accuracy vs cost vs latency - swap via SCENEDIRECTOR_MODEL, re-run
`make eval`, compare. Latency matters here more than in a daily-brief
pipeline (a person is standing at the canvas waiting), so the default
is the fastest model, not the strongest.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "eval"
SESSION_LOG_DIR = REPO_ROOT / "reports" / "session_logs"

MODEL = os.environ.get("SCENEDIRECTOR_MODEL", "claude-haiku-4-5")

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"

# USD per million tokens (input, output) - used for run-cost reporting.
PRICING = {
    "claude-sonnet-5": (3.00, 15.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-haiku-4-5": (1.00, 5.00),
}


def load_api_key() -> str | None:
    """ANTHROPIC_API_KEY from the environment, falling back to the repo .env.

    The .env fallback matters inside TouchDesigner: a .toe launched from
    Finder does not inherit shell exports, so the key would otherwise be
    unreachable there. The .env file is gitignored; never commit a real key.
    """
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                return value or None
    return None
