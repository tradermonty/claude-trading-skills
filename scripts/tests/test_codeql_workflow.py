"""Regression checks for the CodeQL advanced-setup workflow (#611)."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / ".github/workflows/codeql.yml"


def load():
    # BaseLoader keeps the `on` key a string instead of the boolean True.
    return yaml.load(PATH.read_text(), Loader=yaml.BaseLoader)


def step(job, action):
    found = [
        s for s in job["steps"] if s.get("uses", "").startswith(f"github/codeql-action/{action}@")
    ]
    assert len(found) == 1, action
    return found[0]


def test_languages_and_build_mode():
    job = load()["jobs"]["analyze"]
    assert job["strategy"]["matrix"]["language"] == ["python", "actions"]
    init = step(job, "init")
    assert init["with"]["build-mode"] == "none"
    assert init["with"]["languages"] == "${{ matrix.language }}"


def test_analyze_uploads_one_category_per_language():
    job = load()["jobs"]["analyze"]
    assert step(job, "analyze")["with"]["category"] == "/language:${{ matrix.language }}"


def test_triggers_cover_main_pr_schedule_and_dispatch():
    on = load()["on"]
    assert on["push"]["branches"] == ["main"]
    assert on["pull_request"]["branches"] == ["main"]
    assert on["schedule"]
    assert "workflow_dispatch" in on


def test_only_pull_request_runs_share_a_concurrency_group():
    concurrency = load()["concurrency"]
    # Non-PR events must not share a group: a group keeps one pending run only.
    assert "github.run_id" in concurrency["group"]
    assert "github.event_name == 'pull_request'" in concurrency["group"]
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


def test_least_privilege_permissions():
    config = load()
    assert config["permissions"] == {"contents": "read"}
    assert config["jobs"]["analyze"]["permissions"] == {
        "security-events": "write",
        "contents": "read",
    }


def test_all_actions_pinned_to_full_sha():
    for job in load()["jobs"].values():
        for item in job["steps"]:
            if "uses" in item:
                assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", item["uses"]), item["uses"]
