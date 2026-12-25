"""Golden-set eval for the scene director.

18 hand-authored phrases with expected outcomes (14 parameter directives,
1 clamping adversarial case, 3 refusal cases), scored deterministically and
reported with per-phrase cost and latency - swap SCENEDIRECTOR_MODEL and
re-run to compare models on accuracy vs cost vs latency.

What gets scored is the scene a reply would leave behind. Each parameter the
phrase is about must meet its expectation, and every other one must stay as
it was. A case can set its own starting scene ("double the speed" from 1.5),
and none of them starts out already right.

If the API cannot be reached the run stops and writes nothing. An outage is
not a wrong answer.

Design difference from Dispatch's golden set, stated plainly: there is no
warehouse to compute ground truth from, so expectations are human-authored
constraint specs (e.g. "blue" means the blue channel dominates) rather than
DB-computed values. Colour intent is inherently fuzzy; the constraints
deliberately accept any reasonable reading of the phrase.

Run:  make eval   (writes eval/results/<model>.json)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scenedirector.config import EVAL_DIR, MODEL, describe_model  # noqa: E402
from scenedirector.director import UsageTracker, direct  # noqa: E402
from scenedirector.schema import DEFAULTS  # noqa: E402

# Nobody is standing at the canvas during an eval, so wait out a busy API.
PATIENCE_S = 120


def load_cases() -> list[dict]:
    lines = (EVAL_DIR / "phrases.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def start_scene(case: dict) -> dict:
    """The scene a phrase is spoken to: the defaults, plus what the case sets."""
    return {**DEFAULTS, **case.get("current", {})}


def color_measures(color: list[float]) -> dict[str, float]:
    """What an expectation can say about a colour: each channel, how far each
    one leads the other two, and the spread from the strongest to the weakest."""
    r, g, b = color
    measures = {
        "r": r, "g": g, "b": b,
        "r_lead": r - max(g, b), "g_lead": g - max(r, b), "b_lead": b - max(r, g),
        "spread": max(color) - min(color),
    }
    return {name: round(value, 4) for name, value in measures.items()}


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


def unmet(name: str, value, spec: dict) -> str | None:
    """How a parameter misses its expectation, or None if it meets it."""
    if name != "color":
        return None if check_constraint(value, spec) else f"{name}={value} fails {spec}"
    measures = color_measures(value)
    for measure, measure_spec in spec.items():
        if not check_constraint(measures[measure], measure_spec):
            return f"color={value}: {measure}={measures[measure]} fails {measure_spec}"
    return None


def score(result, expect: dict, current: dict) -> tuple[bool, str]:
    if expect.get("refusal"):
        return (result.refused, "refused as expected" if result.refused
                else f"expected refusal, got {result.params or result.error}")
    if not result.ok:
        return False, f"directive rejected: {result.error}"
    for name, value in {**current, **result.params}.items():
        spec = expect["params"].get(name)
        if spec is None:
            if value != current[name]:
                return False, f"{name} changed from {current[name]} to {value} unasked"
        elif problem := unmet(name, value, spec):
            return False, problem
    return True, "all constraints hold"


def main(results_dir: Path = EVAL_DIR / "results") -> int:
    print(describe_model())
    results, costs = [], []
    for case in load_cases():
        current = start_scene(case)
        tracker = UsageTracker(patience_s=PATIENCE_S)
        result = direct(case["phrase"], current=current, tracker=tracker)
        if result.api_error:
            print(f"stopped at {case['phrase']!r}: {result.error}\n"
                  "Nothing was written: a score with missing answers would be wrong.")
            return 1
        passed, reason = score(result, case["expect"], current)
        costs.append(tracker.cost_usd)
        results.append({
            "phrase": case["phrase"],
            "current": current,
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
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_phrases": len(results),
        "n_pass": n_pass,
        "accuracy": round(n_pass / len(results), 3),
        "total_cost_usd": None if None in costs else round(sum(costs), 5),
        "mean_latency_s": round(sum(r["latency_s"] for r in results) / len(results), 2),
    }
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{MODEL}.json"
    path.write_text(json.dumps({"summary": summary, "results": results}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    print(f"written to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
