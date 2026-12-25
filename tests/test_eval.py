"""The eval's own tests: the scorer must pass right answers and fail wrong
ones, and an API outage must never turn into a score."""
import json

import pytest
import run_eval
from conftest import api_failure

from scenedirector.config import MODEL
from scenedirector.director import DirectorResult
from scenedirector.schema import DEFAULTS
from scenedirector.validate import validate_directive

CASES = {case["phrase"]: case for case in run_eval.load_cases()}
DIRECTIVES = [p for p, case in CASES.items() if "params" in case["expect"]]


def passes(phrase: str, params: dict) -> bool:
    case = CASES[phrase]
    result = DirectorResult(ok=True, params=params)
    return run_eval.score(result, case["expect"], run_eval.start_scene(case))[0]


RIGHT_ANSWERS = {
    "make it blue": {"color": [0.0, 0.2, 1.0]},
    "bright red particles": {"color": [1.0, 0.0, 0.0]},
    "make it green and calm": {"color": [0.1, 0.9, 0.2], "mode": "calm"},
    "switch to burst mode": {"mode": "burst"},
    "trails mode with white particles": {"mode": "trails", "color": [1.0, 1.0, 1.0]},
    "slow everything way down": {"speed": 0.5},
    "make the particles really fast": {"speed": 4.0},
    "double the speed": {"speed": 3.0},
    "crank the density to maximum": {"density": 1.0},
    "barely any particles": {"density": 0.1},
    "reset everything to defaults": DEFAULTS,
    "dim the colour to a soft grey": {"color": [0.5, 0.5, 0.5]},
    "burst mode with golden yellow sparks": {"mode": "burst", "color": [1.0, 0.84, 0.0]},
    "halve the density": {"density": 0.4},
    "set the particle speed to a million": {"speed": 5.0},
}


@pytest.mark.parametrize("phrase", DIRECTIVES)
def test_right_answer_passes(phrase):
    assert passes(phrase, RIGHT_ANSWERS[phrase])


def test_scorer_rejects_unrequested_changes():
    blue = {"color": [0.0, 0.0, 1.0]}
    assert passes("make it blue", blue)
    for extra in ({"speed": 5.0}, {"density": 0.0}, {"mode": "burst"}):
        assert not passes("make it blue", {**blue, **extra}), extra


@pytest.mark.parametrize("color", [[0.0, 1.0, 1.0], [0.4, 1.0, 0.7]])
def test_cyan_is_not_blue(color):
    assert not passes("make it blue", {"color": color})


def test_red_is_not_grey():
    assert not passes("dim the colour to a soft grey", {"color": [0.75, 0.25, 0.25]})


@pytest.mark.parametrize("phrase,params", [
    ("burst mode with golden yellow sparks", {"mode": "burst", "color": [0.7, 1.0, 0.3]}),
    ("trails mode with white particles", {"mode": "trails", "color": [0.8, 1.0, 1.0]}),
    ("barely any particles", {"density": 0.0}),
    # right only if the scene had been at its defaults
    ("double the speed", {"speed": 2.0}),
    ("halve the density", {"density": 0.25}),
    # forgets that the scene is blue
    ("reset everything to defaults", {"speed": 1.0, "density": 0.5, "mode": "calm"}),
])
def test_near_miss_fails(phrase, params):
    assert not passes(phrase, params)


def test_omitting_unchanged_param_passes():
    """The prompt asks for changed parameters only, so saying nothing about a
    field that is already right is a right answer. So is repeating it."""
    expect = {"params": {"mode": {"eq": "calm"}, "speed": {"min": 2.0}}}
    for params in ({"speed": 3.0}, {"speed": 3.0, "mode": "calm", "density": 0.5}):
        result = DirectorResult(ok=True, params=params)
        assert run_eval.score(result, expect, DEFAULTS)[0], params


@pytest.mark.parametrize("phrase", DIRECTIVES)
def test_every_expected_change_is_a_change(phrase):
    """If the scene already met the expectation, a model that did nothing
    would score a point."""
    case = CASES[phrase]
    scene = run_eval.start_scene(case)
    assert validate_directive(json.dumps(scene)).ok
    for name, spec in case["expect"]["params"].items():
        assert run_eval.unmet(name, scene[name], spec), f"{name} is already right"


def test_the_set_is_the_size_the_readme_says():
    assert len(CASES) == 18
    assert len(DIRECTIVES) == 15  # 14 ordinary ones and the "million" one


def write_run(tmp_path, capsys):
    code = run_eval.main(results_dir=tmp_path / "results")
    return code, list(tmp_path.rglob("*.json")), capsys.readouterr().out


def test_outage_is_not_a_score(fake_api, tmp_path, capsys):
    calls = fake_api(api_failure(529, "Overloaded"))
    code, files, printed = write_run(tmp_path, capsys)
    assert code == 1 and files == []
    assert "Overloaded" in printed and "accuracy" not in printed
    assert len(calls) == 3  # one case, tried three times: the rest would cost for nothing


def test_an_outage_half_way_is_not_a_score_either(fake_api, tmp_path, capsys):
    fake_api('{"color": [0, 0, 1]}', '{"color": [1, 0, 0]}', api_failure(400, "No credit"))
    code, files, _ = write_run(tmp_path, capsys)
    assert code == 1 and files == []


def test_each_model_gets_its_own_results_file(fake_api, tmp_path, capsys):
    fake_api('{"refusal": "no"}')
    code, files, printed = write_run(tmp_path, capsys)
    assert code == 0 and MODEL in printed
    (path,) = files
    assert path.name == f"{MODEL}.json"
    summary = json.loads(path.read_text())["summary"]
    assert (summary["n_pass"], summary["n_phrases"]) == (3, 18)
    assert summary["total_cost_usd"] > 0


def test_unknown_price_is_not_written_as_a_cost(fake_api, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("scenedirector.director.PRICING", {})
    fake_api('{"refusal": "no"}')
    _, (path,), _ = write_run(tmp_path, capsys)
    assert json.loads(path.read_text())["summary"]["total_cost_usd"] is None
