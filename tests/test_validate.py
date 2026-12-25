"""Validator unit tests - including the seeded-bad-output cases that prove
the gate actually blocks (the analogue of Dispatch's seeded-wrong-number
verifier test)."""
import json

from scenedirector.schema import DEFAULTS
from scenedirector.validate import failure_report, validate_directive, values_match


def test_valid_partial_directive_accepted():
    result = validate_directive('{"speed": 2.5, "mode": "burst"}')
    assert result.ok
    assert result.params == {"speed": 2.5, "mode": "burst"}


def test_full_defaults_accepted():
    result = validate_directive(json.dumps(DEFAULTS))
    assert result.ok


def test_code_fenced_json_accepted():
    result = validate_directive('```json\n{"speed": 1.5}\n```')
    assert result.ok
    assert result.params == {"speed": 1.5}


def test_seeded_hallucinated_parameter_is_blocked():
    """The test this gate exists for: an invented parameter must fail."""
    result = validate_directive('{"speed": 2.0, "opacity": 0.5}')
    assert not result.ok
    assert result.params == {}  # nothing leaks through on partial failure
    assert "opacity" in result.error


def test_out_of_range_value_is_blocked():
    result = validate_directive('{"speed": 9000}')
    assert not result.ok
    assert "range" in result.error


def test_wrong_enum_value_is_blocked():
    result = validate_directive('{"mode": "explode"}')
    assert not result.ok


def test_boolean_is_not_a_number():
    result = validate_directive('{"density": true}')
    assert not result.ok


def test_color_wrong_shape_is_blocked():
    for bad in ('{"color": [1.0, 0.0]}', '{"color": "blue"}', '{"color": [1, 0, 2]}'):
        result = validate_directive(bad)
        assert not result.ok, bad


def test_malformed_json_is_blocked():
    result = validate_directive("sure! here are your parameters: speed=2")
    assert not result.ok
    assert "JSON" in result.error


def test_huge_integer_is_rejected():
    result = validate_directive('{"speed": ' + "9" * 5000 + "}")
    assert not result.ok and result.error


def test_deep_nesting_is_rejected():
    result = validate_directive("[" * 100_000 + "]" * 100_000)
    assert not result.ok and result.error


def test_duplicate_key_is_rejected():
    """Python keeps the last of two values, so the 9000 would go unnoticed."""
    result = validate_directive('{"speed": 9000, "speed": 2.0}')
    assert not result.ok
    assert "'speed' is given more than once" in failure_report(result)


def test_non_object_json_is_blocked():
    result = validate_directive("[1, 2, 3]")
    assert not result.ok


def test_empty_object_is_blocked():
    result = validate_directive("{}")
    assert not result.ok


def test_refusal_contract_detected():
    result = validate_directive('{"refusal": "not about the scene"}')
    assert result.refused
    assert not result.ok


def test_failure_report_names_the_field():
    result = validate_directive('{"speed": 9000, "mode": "calm"}')
    report = failure_report(result)
    assert "speed" in report
    assert "mode" not in report  # only failures are reported


def test_values_match_tolerates_rounding():
    assert values_match("2.5", 2.501)
    assert values_match("14", 14)
    assert values_match("calm", "Calm")


def test_values_mismatch_detected():
    assert not values_match("2.5", 4.0)
    assert not values_match("calm", "burst")
