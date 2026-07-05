"""The scene-parameter schema: single source of truth.

Both the system prompt shown to the model AND the validator that gates the
model's output are generated from SCHEMA below, so the contract the model is
told about and the contract that is enforced cannot drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # "rgb" | "float" | "enum"
    description: str
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None


SCHEMA: dict[str, Field] = {
    "color": Field(
        "color", "rgb",
        "particle colour as a list [r, g, b], each channel 0.0-1.0",
    ),
    "speed": Field(
        "speed", "float",
        "particle speed multiplier (1.0 = normal)",
        minimum=0.1, maximum=5.0,
    ),
    "density": Field(
        "density", "float",
        "particle emission density (0.0 = none, 1.0 = maximum)",
        minimum=0.0, maximum=1.0,
    ),
    "mode": Field(
        "mode", "enum",
        "overall scene mode",
        choices=("calm", "burst", "trails"),
    ),
}

DEFAULTS: dict = {
    "color": [1.0, 1.0, 1.0],
    "speed": 1.0,
    "density": 0.5,
    "mode": "calm",
}

# The model's escape hatch: for requests unrelated to the visual scene it must
# answer {"refusal": "<short reason>"} instead of inventing parameters.
REFUSAL_KEY = "refusal"


def prompt_schema_block() -> str:
    """Render the schema as the parameter contract for the system prompt."""
    lines = []
    for f in SCHEMA.values():
        constraint = ""
        if f.kind == "float":
            constraint = f" (number, {f.minimum} to {f.maximum})"
        elif f.kind == "enum":
            constraint = " (one of: " + ", ".join(f'"{c}"' for c in f.choices) + ")"
        elif f.kind == "rgb":
            constraint = " (list of 3 numbers, each 0.0-1.0)"
        lines.append(f'- "{f.name}": {f.description}{constraint}')
    return "\n".join(lines)
