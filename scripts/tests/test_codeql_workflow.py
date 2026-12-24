"""Regression checks for the CodeQL advanced-setup workflow (#611)."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / ".github/workflows/codeql.yml"


def load():
    # BaseLoader keeps the `on` key a string instead of the boolean True.
    return yaml.load(PATH.read_text(), Loader=yaml.BaseLoader)


def test_languages_and_build_mode():
    config = load()
    job = config["jobs"]["analyze"]
    assert job["strategy"]["matrix"]["language"] == ["python", "actions"]
    init = [s for s in job["steps"] if s.get("uses", "").startswith("github/codeql-action/init@")]
    assert len(init) == 1
    assert init[0]["with"]["build-mode"] == "none"


def test_triggers_cover_main_pr_and_schedule():
    on = load()["on"]
    assert on["push"]["branches"] == ["main"]
    assert on["pull_request"]["branches"] == ["main"]
    assert on["schedule"]


def test_least_privilege_permissions():
    config = load()
    assert config["permissions"] == {"contents": "read"}
    assert config["jobs"]["analyze"]["permissions"] == {
        "security-events": "write",
        "contents": "read",
        "actions": "read",
    }


def test_all_actions_pinned_to_full_sha():
    for job in load()["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step["uses"]), step["uses"]
