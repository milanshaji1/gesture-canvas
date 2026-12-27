"""Schema invariants - the single source of truth must be self-consistent."""
import json

from scenedirector.director import SYSTEM_PROMPT
from scenedirector.schema import DEFAULTS, SCHEMA, prompt_schema_block
from scenedirector.validate import validate_directive


def test_every_field_appears_in_prompt_block():
    block = prompt_schema_block()
    for name in SCHEMA:
        assert f'"{name}"' in block


def test_prompt_states_every_default():
    """ "Reset everything to defaults" is a guess for a model that was never
    told what they are."""
    lines = {line.split('"')[1]: line for line in prompt_schema_block().splitlines()}
    for name, value in DEFAULTS.items():
        assert f"default {json.dumps(value)}" in lines[name]
    assert prompt_schema_block() in SYSTEM_PROMPT


def test_numeric_ranges_are_sane():
    for f in SCHEMA.values():
        if f.kind == "float":
            assert f.minimum is not None and f.maximum is not None
            assert f.minimum < f.maximum
        if f.kind == "enum":
            assert f.choices


def test_defaults_cover_every_field():
    assert set(DEFAULTS) == set(SCHEMA)


def test_defaults_pass_their_own_validator():
    """If the defaults themselves don't validate, the contract is broken."""
    result = validate_directive(json.dumps(DEFAULTS))
    assert result.ok, result.error
