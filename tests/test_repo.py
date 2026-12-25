"""What the files in the repo say about each other has to stay true."""
import subprocess

import pytest
import score_pinch

from scenedirector import demo, director
from scenedirector.config import REPO_ROOT

README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")


@pytest.fixture
def tracked():
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, text=True)
    if listing.returncode != 0:
        pytest.skip("not a git checkout")
    return [name for name in listing.stdout.split("\0") if name]


def test_no_home_paths(tracked):
    """A path into someone's home folder works on one computer only."""
    home = "/" + "Users/"  # in two parts, so that this file passes
    assert [name for name in tracked
            if home in (REPO_ROOT / name).read_text(encoding="utf-8", errors="ignore")] == []


def test_repo_map_is_complete_and_true(tracked):
    block = README.split("## Repo map")[1].split("```")[1]
    listed = [line.split()[0] for line in block.splitlines() if line.strip() and not line.startswith(" ")]
    assert [path for path in listed if not (REPO_ROOT / path).exists()] == []
    folders = {name.split("/")[0] for name in tracked if "/" in name} - {".github"}
    assert folders == {path.split("/")[0] for path in listed}


@pytest.mark.skipif(not score_pinch.RECORDING.exists(), reason="no pinches recorded yet")
def test_readme_shows_how_the_recorded_pinches_score():
    table = score_pinch.report(score_pinch.load(score_pinch.RECORDING))
    assert f"```\n{table}\n```\n" in README


def test_readme_shows_what_the_demo_prints(capsys, monkeypatch):
    monkeypatch.setattr(director.requests, "post", None)  # so any real call fails
    monkeypatch.setattr(director, "load_api_key", lambda: None)
    assert demo.main() == 0
    assert f"```\n{capsys.readouterr().out}```\n" in README
