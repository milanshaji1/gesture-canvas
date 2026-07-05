"""Verified session recap: the LLM may only cite numbers that reproduce.

Structurally identical to GridPulse's verified daily brief, with the session
log standing in for the warehouse: the model writes every figure as a
{{value|stat_key}} citation, each citation is checked against stats computed
directly from the log, one repair round is allowed, and a recap with any
unverified figure is blocked rather than shown.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from scenedirector.director import UsageTracker
from scenedirector.session_log import compute_stats
from scenedirector.validate import values_match

CITATION_RE = re.compile(r"\{\{\s*([^|{}]+?)\s*\|\s*([^{}]+?)\s*\}\}")

RECAP_SYSTEM = """\
You write a 2-3 sentence recap of an interactive particle-canvas session.
You are given SESSION STATS as JSON. Every number you mention MUST be written
as a citation {{value|stat_key}} where stat_key is the exact stats key it came
from, e.g. "you pinched {{14|n_pinches}} times". Do not mention numbers that
are not in the stats. Plain prose otherwise - no markdown, no lists.
"""


@dataclass
class Citation:
    claimed: str
    key: str
    actual: str | None = None
    ok: bool = False
    error: str | None = None


@dataclass
class RecapResult:
    ok: bool = False
    text: str = ""
    citations: list[Citation] = field(default_factory=list)
    error: str | None = None
    usage: dict = field(default_factory=dict)


def verify_recap(text: str, stats: dict) -> list[Citation]:
    """Check every cited figure against the stats computed from the log."""
    citations = [
        Citation(claimed=m.group(1), key=m.group(2))
        for m in CITATION_RE.finditer(text)
    ]
    for c in citations:
        if c.key not in stats:
            c.error = f"unknown stat key {c.key!r}"
            continue
        c.actual = str(stats[c.key])
        c.ok = values_match(c.claimed, stats[c.key])
        if not c.ok:
            c.error = f"claimed {c.claimed!r} but log shows {c.actual!r}"
    return citations


def render_recap(text: str) -> str:
    """Strip citation keys for display, keeping the verified value."""
    return CITATION_RE.sub(lambda m: m.group(1), text)


def failure_report(citations: list[Citation]) -> str:
    return "\n".join(
        f"- {{{{{c.claimed}|{c.key}}}}}: {c.error}" for c in citations if not c.ok
    )


def generate_recap(log_path, tracker: UsageTracker | None = None) -> RecapResult:
    tracker = tracker or UsageTracker()
    stats = compute_stats(log_path)
    if not stats["n_events"]:
        return RecapResult(error="empty session log")

    import json

    messages = [{"role": "user", "content": f"SESSION STATS: {json.dumps(stats)}"}]
    text, citations = "", []
    for attempt in range(2):  # draft + one repair round, then block
        data = tracker.create(system=RECAP_SYSTEM, messages=messages)
        text = "".join(
            b["text"] for b in data.get("content", []) if b["type"] == "text"
        ).strip()
        citations = verify_recap(text, stats)
        if citations and all(c.ok for c in citations):
            return RecapResult(
                ok=True, text=render_recap(text), citations=citations,
                usage=tracker.summary(),
            )
        if attempt == 0:
            messages.append({"role": "assistant", "content": text})
            messages.append({
                "role": "user",
                "content": (
                    "These citations failed verification against the log:\n"
                    f"{failure_report(citations) or '- no citations found'}\n"
                    "Rewrite the recap citing only stats that verify."
                ),
            })

    return RecapResult(
        ok=False, citations=citations, usage=tracker.summary(),
        error="recap blocked: unverified figures after repair round",
    )
