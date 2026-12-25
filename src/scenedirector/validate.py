"""Directive validator: nothing the model says reaches the render unchecked.

The model returns a JSON object of scene parameters. Before anything is
applied to a live operator, every field is checked against the schema -
unknown fields, wrong types, out-of-range values, or malformed JSON reject
the whole directive. This is the same gate as Dispatch's citation verifier,
generalised to a domain with no database: the verification target is a fixed
parameter schema instead of a re-executed SQL query.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from scenedirector.schema import REFUSAL_KEY, SCHEMA

_FENCE_RE = re.compile(r"^```[a-zA-Z]*\n?|```$", re.MULTILINE)


@dataclass
class FieldCheck:
    field: str
    value: object
    ok: bool = False
    error: str | None = None


@dataclass
class ValidationResult:
    ok: bool = False
    refused: bool = False
    params: dict = field(default_factory=dict)
    checks: list[FieldCheck] = field(default_factory=list)
    error: str | None = None


def _to_number(s) -> Decimal | None:
    try:
        number = Decimal(str(s).replace(",", ""))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def values_match(claimed, actual) -> bool:
    """Does a claimed value state the actual one? (numbers first, then text)

    A count must match exactly. A measurement may be rounded to the number of
    decimals the claim shows: 163.3 can be written as 163, but not as 164.
    """
    c_num, a_num = _to_number(claimed), _to_number(actual)
    if c_num is None or a_num is None:
        return str(claimed).strip().lower() == str(actual).strip().lower()
    if isinstance(actual, int):
        return c_num == a_num
    decimals = len(str(claimed).partition(".")[2])
    return abs(c_num - a_num) <= Decimal(10) ** -decimals / 2


def _is_number(v) -> bool:
    # bool is an int subclass; a model answering `true` for speed is a bug.
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_field(name: str, value) -> FieldCheck:
    check = FieldCheck(field=name, value=value)
    spec = SCHEMA.get(name)
    if spec is None:
        check.error = f"unknown parameter {name!r} - not in the schema"
        return check
    if spec.kind == "float":
        if not _is_number(value):
            check.error = f"{name} must be a number, got {type(value).__name__}"
        elif not (spec.minimum <= value <= spec.maximum):
            check.error = (
                f"{name}={value} outside allowed range "
                f"[{spec.minimum}, {spec.maximum}]"
            )
        else:
            check.ok = True
    elif spec.kind == "enum":
        if not isinstance(value, str) or value not in spec.choices:
            check.error = f"{name}={value!r} not one of {spec.choices}"
        else:
            check.ok = True
    elif spec.kind == "rgb":
        if (
            not isinstance(value, list)
            or len(value) != 3
            or not all(_is_number(c) and 0.0 <= c <= 1.0 for c in value)
        ):
            check.error = f"{name} must be [r, g, b] with each channel in 0.0-1.0"
        else:
            check.ok = True
    return check


def _no_repeats(pairs: list[tuple[str, object]]) -> dict:
    data: dict = {}
    for name, value in pairs:
        if name in data:
            raise ValueError(f"{name!r} is given more than once")
        data[name] = value
    return data


def validate_directive(raw: str) -> ValidationResult:
    """Parse and schema-check the model's raw output. Reject before apply."""
    result = ValidationResult()
    text = _FENCE_RE.sub("", str(raw)).strip()
    try:
        data = json.loads(text, object_pairs_hook=_no_repeats)
    except (ValueError, TypeError, RecursionError) as e:
        result.error = f"not valid JSON: {e}"
        return result
    if not isinstance(data, dict):
        result.error = f"expected a JSON object, got {type(data).__name__}"
        return result

    if set(data.keys()) == {REFUSAL_KEY} and isinstance(data[REFUSAL_KEY], str):
        result.refused = True
        result.error = data[REFUSAL_KEY]
        return result

    if not data:
        result.error = "empty object - no parameters to apply"
        return result

    result.checks = [_check_field(k, v) for k, v in data.items()]
    result.ok = all(c.ok for c in result.checks)
    if result.ok:
        result.params = data
    else:
        result.error = "; ".join(c.error for c in result.checks if not c.ok)
    return result


def failure_report(result: ValidationResult) -> str:
    """Human/LLM-readable list of failed checks, for the repair round."""
    if not result.checks:
        return f"- {result.error}"
    return "\n".join(f"- {c.field}: {c.error}" for c in result.checks if not c.ok)
