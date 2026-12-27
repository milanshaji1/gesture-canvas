"""CLI smoke test - the whole pipeline with zero TouchDesigner dependency.

    python -m scenedirector.cli "make it blue and slow"
    python -m scenedirector.cli --current '{"speed": 2.0}' "half the speed"
    python -m scenedirector.cli --recap reports/session_logs/session.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys

from scenedirector.config import describe_model
from scenedirector.director import direct
from scenedirector.recap import generate_recap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scenedirector")
    parser.add_argument("text", nargs="?", help="natural-language scene direction")
    parser.add_argument("--current", help="current scene state as JSON")
    parser.add_argument("--recap", metavar="LOG", help="session log to recap")
    args = parser.parse_args(argv)
    if not (args.text or args.recap):
        parser.error("provide a direction, e.g. 'make it blue and slow'")

    print(describe_model(), file=sys.stderr)  # stdout carries only the JSON

    if args.recap:
        result = generate_recap(args.recap)
        print(json.dumps({
            "ok": result.ok,
            "recap": result.text,
            "error": result.error,
            "usage": result.usage,
        }, indent=2))
        return 0 if result.ok else 1

    current = json.loads(args.current) if args.current else None
    result = direct(args.text, current=current)
    print(json.dumps({
        "ok": result.ok,
        "refused": result.refused,
        "params": result.params,
        "error": result.error,
        "usage": result.usage,
    }, indent=2))
    # A clean refusal is the system working as designed, not a failure.
    return 0 if (result.ok or result.refused) else 1


if __name__ == "__main__":
    sys.exit(main())
