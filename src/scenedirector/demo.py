"""What the checks do with good and bad model replies. Needs no API key.

    python -m scenedirector.demo

The replies are written by hand. Everything that happens to them is the code
that runs live: direct(), generate_recap() and their checks.
"""
from __future__ import annotations

import json
import sys

from scenedirector.config import REPO_ROOT
from scenedirector.director import UsageTracker, direct
from scenedirector.recap import generate_recap
from scenedirector.schema import DEFAULTS

# A direction, the model's reply and, where that fails the checks, its second.
DIRECTIONS = [
    ("burst mode with golden yellow sparks",
     '{"mode": "burst", "color": [1.0, 0.84, 0.0]}'),
    ("cover it in glitter",
     '{"glitter": 0.9}',
     '{"density": 0.9}'),
    ("go as fast as you can",
     '{"speed": 9000}',
     '{"speed": "maximum"}'),
    ("what's the weather in Brisbane tomorrow?",
     '{"refusal": "not about the scene"}'),
]
SESSION = "reports/session_logs/session_20260710.jsonl"
RECAPS = (
    "You pinched 12 times in {{163.3|duration_s}} seconds.",
    "You made {{3|n_events}} gestures in {{163.3|duration_s}} seconds.",
)


def show(who: str, what: str) -> None:
    print(f"  {who:<9} {what}")


class HandWritten(UsageTracker):
    """Replies from a list instead of the API, and prints the exchange."""

    def __init__(self, replies):
        super().__init__()
        self.replies = iter(replies)

    def create(self, system: str, messages: list) -> dict:
        if len(messages) > 1:  # the model is being told what the checks found
            for line in messages[-1]["content"].splitlines():
                if line.startswith("- "):
                    show("check", line.removeprefix("- "))
        reply = next(self.replies)
        show("model", reply)
        return {"content": [{"type": "text", "text": reply}]}


def main() -> int:
    print("The model replies are written by hand, so this needs no API key.")
    print("The checks are the ones that run live.")
    scene = dict(DEFAULTS)
    for direction, *replies in DIRECTIONS:
        print(f'\n"{direction}"')
        result = direct(direction, current=scene, tracker=HandWritten(replies))
        if result.ok:
            scene.update(result.params)
            show("applied", json.dumps(result.params))
        elif result.refused:
            show("refused", "nothing changes")
        else:
            show("check", result.error)
            show("blocked", "nothing changes")
    print(f"\nscene now: {json.dumps(scene)}")

    print(f"\na recap of {SESSION}")
    recap = generate_recap(REPO_ROOT / SESSION, tracker=HandWritten(RECAPS))
    show("shown", recap.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
