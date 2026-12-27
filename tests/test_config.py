"""Settings and prices: where they come from, and what happens without them."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scenedirector import cli, config
from scenedirector.director import UsageTracker

PACKAGE = Path(config.__file__).parent


@pytest.fixture
def settings(tmp_path):
    """Read the settings the way a new process does, in a clone of our own."""
    shutil.copytree(PACKAGE, tmp_path / "src" / "scenedirector",
                    ignore=shutil.ignore_patterns("__pycache__"))

    def read(dotenv: str = "", **environment) -> list[str]:
        (tmp_path / ".env").write_text(dotenv, encoding="utf-8")
        clean = {k: v for k, v in os.environ.items()
                 if k not in ("SCENEDIRECTOR_MODEL", "ANTHROPIC_API_KEY")}
        done = subprocess.run(
            [sys.executable, "-c",
             "from scenedirector import config; "
             "print(config.MODEL, config.load_api_key())"],
            env={**clean, "PYTHONPATH": str(tmp_path / "src"), **environment},
            capture_output=True, text=True, check=True,
        )
        return done.stdout.split()

    return read


def test_model_read_from_dotenv(settings):
    assert settings("SCENEDIRECTOR_MODEL=claude-sonnet-5\n") == ["claude-sonnet-5", "None"]


def test_environment_wins_over_dotenv(settings):
    dotenv = 'SCENEDIRECTOR_MODEL=claude-sonnet-5\nANTHROPIC_API_KEY="from-file"\n'
    assert settings(dotenv) == ["claude-sonnet-5", "from-file"]
    assert settings(
        dotenv, SCENEDIRECTOR_MODEL="claude-haiku-5-5", ANTHROPIC_API_KEY="from-shell",
    ) == ["claude-haiku-5-5", "from-shell"]


def test_blank_and_commented_settings_mean_the_default(settings):
    dotenv = "ANTHROPIC_API_KEY=\n# SCENEDIRECTOR_MODEL=claude-sonnet-5\n"
    assert settings(dotenv) == ["claude-haiku-4-5", "None"]
    assert settings(dotenv, SCENEDIRECTOR_MODEL="") == ["claude-haiku-4-5", "None"]


@pytest.mark.parametrize("model,dollars", [
    ("claude-haiku-4-5", 6.00),
    ("claude-haiku-5-5", 0.60),
    ("claude-sonnet-5", 12.00),
    ("claude-sonnet-5-5", 12.00),
    ("claude-sonnet-5-6", 12.00),
    ("claude-opus-4-8", 30.00),
    ("claude-opus-5", 30.00),
    ("claude-opus-5-5", 24.00),
    ("claude-opus-5-6", 24.00),
])
def test_price_table(model, dollars):
    """A million tokens in and a million out, at the published prices."""
    tracker = UsageTracker(model=model, input_tokens=1_000_000, output_tokens=1_000_000)
    assert tracker.cost_usd == pytest.approx(dollars)


def test_unknown_model_has_no_price():
    tracker = UsageTracker(model="claude-imaginary-9", input_tokens=100, output_tokens=40)
    assert tracker.cost_usd is None
    assert tracker.summary()["cost_usd"] is None
    assert "price not known" in config.describe_model("claude-imaginary-9")


def test_try_says_which_model_it_uses(fake_api, capsys):
    fake_api('{"speed": 2.0}')
    assert cli.main(["make it fast"]) == 0
    printed = capsys.readouterr()
    assert config.MODEL in printed.err
    assert json.loads(printed.out)["ok"]  # the result itself is still plain JSON
