"""Paths, model choice, pricing, and API-key resolution.

Model choice is configurable so the eval harness can compare models on
accuracy vs cost vs latency - swap via SCENEDIRECTOR_MODEL (in the
environment or in .env), re-run `make eval`, compare. Latency matters here
more than in a daily-brief pipeline (a person is standing at the canvas
waiting), so the default is a fast model, not the strongest.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "eval"
SESSION_LOG_DIR = REPO_ROOT / "reports" / "session_logs"


def _setting(name: str, default: str | None = None) -> str | None:
    """A setting from the environment, falling back to the repo .env.

    The .env fallback matters inside TouchDesigner: a .toe launched from
    Finder does not inherit shell exports, so a setting would otherwise be
    unreachable there. The .env file is gitignored; never commit a real key.
    A blank value counts as not set.
    """
    if value := os.environ.get(name, "").strip():
        return value
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip('"').strip("'") or default
    return default


MODEL = _setting("SCENEDIRECTOR_MODEL", "claude-haiku-4-5")

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"

# USD per million tokens (input, output) - used for run-cost reporting.
# Checked on 2026-12-27: https://platform.claude.com/docs/en/about-claude/pricing
PRICING = {
    "claude-haiku-4-5": (1.00, 5.00),
    # Prompts over 100K tokens cost more. The ones here are a few hundred.
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5-6": (4.00, 20.00),
}


def load_api_key() -> str | None:
    return _setting("ANTHROPIC_API_KEY")


def describe_model(model: str = MODEL) -> str:
    """One line to print before a run, so it is clear what is being paid for."""
    if model not in PRICING:
        return f"model: {model} (price not known, so no cost will be reported)"
    in_rate, out_rate = PRICING[model]
    return f"model: {model} (${in_rate:.2f} in, ${out_rate:.2f} out per million tokens)"
