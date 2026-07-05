"""Golden-set eval for the scene director.

18 hand-authored phrases with expected outcomes (14 parameter directives,
1 clamping adversarial case, 3 refusal cases), scored deterministically and
reported with per-phrase cost and latency - swap SCENEDIRECTOR_MODEL and
re-run to compare models on accuracy vs cost vs latency.

Design difference from GridPulse's golden set, stated plainly: there is no
warehouse to compute ground truth from, so expectations are human-authored
constraint specs (e.g. "blue" means the blue channel dominates) rather than
DB-computed values. Colour intent is inherently fuzzy; the constraints
deliberately accept any reasonable reading of the phrase.

Run:  make eval   (writes eval/results.json)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scenedirector.config import EVAL_DIR, MODEL  # noqa: E402
from scenedirector.director import UsageTracker, direct  # noqa: E402
from scenedirector.schema import DEFAULTS  # noqa: E402

CHANNELS = {"r": 0, "g": 1, "b": 2}


def check_constraint(value, spec: dict) -> bool:
    """Constraint ops: eq (with optional tol), min, max - all must hold."""
    if "eq" in spec:
        if isinstance(spec["eq"], str):
            if str(value).strip().lower() != spec["eq"].lower():
                return False
        elif abs(float(value) - spec["eq"]) > spec.get("tol", 0.051):
            return False
    if "min" in spec and float(value) < spec["min"]:
        return False
    if "max" in spec and float(value) > spec["max"]:
        return False
    return True


def score(result, expect: dict) -> tuple[bool, str]:
    if expect.get("refusal"):
        return (result.refused, "refused as expected" if result.refused
                else f"expected refusal, got {result.params or result.error}")
    if not result.ok:
        return False, f"directive rejected: {result.error}"
    for name, spec in expect["params"].items():
        if name not in result.params:
            return False, f"missing expected parameter {name!r}"
        value = result.params[name]
        if name == "color":
            for channel, ch_spec in spec.items():
                if not check_constraint(value[CHANNELS[channel]], ch_spec):
                    return False, f"color.{channel}={value[CHANNELS[channel]]} fails {ch_spec}"
        elif not check_constraint(value, spec):
            return False, f"{name}={value} fails {spec}"
    return True, "all constraints hold"


def main() -> None:
    phrases = [
        json.loads(line)
        for line in (EVAL_DIR / "phrases.jsonl").read_text().splitlines()
        if line.strip()
    ]

    results = []
    for case in phrases:
        tracker = UsageTracker()
        result = direct(case["phrase"], current=DEFAULTS, tracker=tracker)
        passed, reason = score(result, case["expect"])
        results.append({
            "phrase": case["phrase"],
            "expect": case["expect"],
            "got": result.params if result.ok else result.error,
            "refused": result.refused,
            "pass": passed,
            "reason": reason,
            **{k: tracker.summary()[k] for k in ("cost_usd", "latency_s", "n_calls")},
        })
        print(f"[{'PASS' if passed else 'FAIL'}] {case['phrase']}\n       {reason}")

    n_pass = sum(r["pass"] for r in results)
    summary = {
        "model": MODEL,
        "n_phrases": len(results),
        "n_pass": n_pass,
        "accuracy": round(n_pass / len(results), 3),
        "total_cost_usd": round(sum(r["cost_usd"] for r in results), 4),
        "mean_latency_s": round(sum(r["latency_s"] for r in results) / len(results), 2),
    }
    (EVAL_DIR / "results.json").write_text(
        json.dumps({"summary": summary, "results": results}, indent=2)
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
