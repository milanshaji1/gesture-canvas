"""Verified session recap: the LLM may only state numbers that reproduce.

The same idea as Dispatch's verified daily brief, with the session log
standing in for the warehouse: the model writes every figure as a
{{value|stat_key}} citation, and each one is checked against stats computed
directly from the log. A figure written any other way fails too: bare digits,
a number word, a broken citation. One repair round is allowed, then the recap
is blocked rather than shown.

The gate checks figures. It does not judge the words around them, such as
"most" or "never".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from scenedirector.director import ApiError, UsageTracker, response_text, stopped_early
from scenedirector.session_log import compute_stats
from scenedirector.validate import values_match

CITATION_RE = re.compile(r"\{\{\s*([^|{}]+?)\s*\|\s*([^{}]+?)\s*\}\}")
PLAIN_NUMBER_RE = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", re.ASCII)

# "first" and "second" are left out: they are everyday words, and seconds are
# the unit of duration_s.
NUMBER_WORDS = """
    zero one two three four five six seven eight nine ten eleven twelve thirteen
    fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty
    fifty sixty seventy eighty ninety hundred thousand million billion trillion
    dozen third fourth fifth sixth seventh eighth ninth tenth half halves quarter
    once twice thrice couple pair double doubled halved triple tripled
""".split()
NUMBER_WORD_RE = re.compile(rf"\b(?:{'|'.join(NUMBER_WORDS)})s?\b", re.IGNORECASE)

# Once its key is stripped, a figure has to read as itself. "${{3|n_pinches}}"
# or "{{3|n_pinches}}%" holds a true value and still makes a false claim.
OPENING_MARKS = "([\"'\u201c\u2018\u2014"
STANDS_ALONE_RE = re.compile(r"$|[\s.,;:!?)\]\"'\u201d\u2019\u2014]|-[a-z]", re.IGNORECASE)
UNIT_RE = re.compile(
    r"[\s-]*(%|(?:per\s?cent|fps|dollars?|seconds?|minutes?|hours?|days?)\b)",
    re.IGNORECASE,
)

RECAP_SYSTEM = """\
You write a 2-3 sentence recap of an interactive particle-canvas session.
You are given SESSION STATS as JSON. A checker compares every figure with the
stats and blocks the recap if one does not hold.
- Write every figure as a citation {{value|stat_key}}, where stat_key is the
  exact stats key it came from, e.g. "you pinched {{14|n_pinches}} times".
- The value is the plain number from the stats: no words, no unit, no $ or %.
- duration_s is in seconds. Write "seconds" straight after it; do not convert.
- Write no other number, in digits or in words (no "one", "twice" or "half").
- Of the commands, n_refused were off topic, n_blocked failed the checks and
  n_api_errors got no answer.
- Plain prose otherwise: no markdown, no lists.
"""


@dataclass
class Citation:
    claimed: str
    key: str | None  # None for a figure that was written without a citation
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


def _citation_error(
    claimed: str, key: str, stats: dict, before: str, after: str
) -> str | None:
    """Why a citation does not hold, or None if it does."""
    if key not in stats:
        return f"unknown stat key {key!r}"
    if not PLAIN_NUMBER_RE.fullmatch(claimed):
        return f"{claimed!r} is not a plain number"
    if not values_match(claimed, stats[key]):
        return f"claimed {claimed!r} but log shows {str(stats[key])!r}"
    last = before[-1:]  # empty at the start of the text, which counts as open
    if not (last.isspace() or last in OPENING_MARKS) or not STANDS_ALONE_RE.match(after):
        return "touches other text, so it would read as a different figure"
    unit = UNIT_RE.match(after)
    if key == "duration_s":
        if not unit or not unit[1].lower().startswith("second"):
            return "is in seconds, so 'seconds' must follow it"
    elif unit:
        return f"is a count, so {unit[1]!r} cannot follow it"
    return None


def verify_recap(text: str, stats: dict) -> list[Citation]:
    """Check every figure in the text against the stats computed from the log.

    Returns one entry per figure, cited or not. The recap may be shown only if
    there is at least one and all of them are ok.
    """
    checks = []
    for m in CITATION_RE.finditer(text):
        claimed, key = m.groups()
        error = _citation_error(claimed, key, stats, text[:m.start()], text[m.end():])
        checks.append(Citation(
            claimed=claimed, key=key, error=error, ok=error is None,
            actual=str(stats[key]) if key in stats else None,
        ))
    for word in CITATION_RE.sub(" ", text).split():
        if NUMBER_WORD_RE.search(word) or any(c.isnumeric() or c in "{}" for c in word):
            checks.append(Citation(
                claimed=word.strip(".,;:!?"), key=None,
                error="figure written without a valid citation",
            ))
    return checks


def render_recap(text: str) -> str:
    """Strip citation keys for display, keeping the verified value."""
    return CITATION_RE.sub(lambda m: m.group(1), text)


def failure_report(citations: list[Citation]) -> str:
    if not citations:
        return "- no citations found"
    lines = []
    for c in citations:
        if not c.ok:
            written = f"{{{{{c.claimed}|{c.key}}}}}" if c.key else c.claimed
            lines.append(f"- {written}: {c.error}")
    return "\n".join(lines)


def generate_recap(log_path, tracker: UsageTracker | None = None) -> RecapResult:
    tracker = tracker or UsageTracker()
    stats = compute_stats(log_path)
    if not stats["n_events"]:
        return RecapResult(error="empty session log")

    import json

    messages = [{"role": "user", "content": f"SESSION STATS: {json.dumps(stats)}"}]
    text, citations = "", []
    for attempt in range(2):  # draft + one repair round, then block
        try:
            data = tracker.create(system=RECAP_SYSTEM, messages=messages)
        except ApiError as e:
            return RecapResult(error=f"API error: {e}", usage=tracker.summary())
        if reason := stopped_early(data):
            return RecapResult(error=reason, usage=tracker.summary())
        text = response_text(data)
        citations = verify_recap(text, stats)
        if citations and all(c.ok for c in citations):
            return RecapResult(
                ok=True, text=render_recap(text), citations=citations,
                usage=tracker.summary(),
            )
        if attempt == 0:
            if text:  # the API rejects a request that holds an empty message
                messages.append({"role": "assistant", "content": text})
            messages.append({
                "role": "user",
                "content": (
                    "The recap failed verification against the log:\n"
                    f"{failure_report(citations)}\n"
                    "Rewrite it. Cite only stats that verify and state no other number."
                ),
            })

    return RecapResult(
        ok=False, citations=citations, usage=tracker.summary(),
        error=(
            "recap blocked: unverified figures after repair round\n"
            f"{failure_report(citations)}"
        ),
    )
