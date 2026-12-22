"""Guard CI coverage of repository sources and published files."""

from __future__ import annotations

import json
import re
from pathlib import Path

import tomllib
import yaml
from detect_secrets.core.scan import scan_file
from detect_secrets.settings import transient_settings

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_ruff_runs_over_repo_root() -> None:
    assert "run: ruff check .\n" in CI
    assert "run: ruff format --check .\n" in CI


def test_package_check_covers_all_skills() -> None:
    assert "run: python3 scripts/package_skills.py --check\n" in CI
    assert "package_skills.py --check --skill" not in CI


def test_mypy_is_blocking_and_scoped() -> None:
    assert "run: mypy\n" in CI
    dev = PYPROJECT["project"]["optional-dependencies"]["dev"]
    assert any(dep.startswith("mypy") for dep in dev)
    files = PYPROJECT["tool"]["mypy"]["files"]
    for expected in (
        "scripts/fmp_client",
        "scripts/market_calendar",
        "skills/trader-memory-core/scripts",
        "skills/position-sizer/scripts",
    ):
        assert expected in files
        assert (ROOT / expected).is_dir()


def test_secret_scan_scope_matches_hook_and_reviewed_baseline() -> None:
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    hook = next(
        hook for repo in config["repos"] for hook in repo["hooks"] if hook["id"] == "detect-secrets"
    )
    baseline = json.loads((ROOT / ".secrets.baseline").read_text(encoding="utf-8"))
    patterns = [
        pattern
        for rule in baseline["filters_used"]
        if rule["path"].endswith(".should_exclude_file")
        for pattern in rule["pattern"]
    ]
    for path in ("skills/example/SKILL.md", "examples/report.json", "docs/data.csv"):
        assert not re.search(hook["exclude"], path), path
    assert patterns == [hook["exclude"]]
    assert f"--exclude-files '{hook['exclude']}'" in CI
    assert "--no-verify" in hook["args"]
    assert "detect-secrets scan --no-verify" in CI
    for entries in baseline["results"].values():
        for entry in entries:
            assert entry.get("is_secret") is False, entry["filename"]


def test_scanner_flags_fictional_token_in_published_formats(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    marker = "ghp_" + "ExampleStub9" * 3
    samples = {
        "SKILL.md": f"Example: {marker}",
        "report.json": json.dumps({"example": marker}),
        "fixture.csv": f"name,value\ndemo,{marker}\n",
    }
    baseline = json.loads((ROOT / ".secrets.baseline").read_text(encoding="utf-8"))
    with transient_settings(baseline) as settings:
        settings.disable_filters(
            "detect_secrets.filters.common.is_ignored_due_to_verification_policies"
        )
        for filename, content in samples.items():
            Path(filename).write_text(content, encoding="utf-8")
            assert any(scan_file(filename)), filename


def test_bandit_includes_repository_tools_and_root_python() -> None:
    assert 'bandit -c pyproject.toml -r skills/ scripts/ ./*.py --exclude "*/tests/*"' in CI


def test_sensitive_path_summary_never_runs_pull_request_code() -> None:
    job = CI.split("\n  sensitive-paths:\n", 1)[1].split("\n  # Compatibility smoke", 1)[0]
    assert "if: github.event_name == 'pull_request'" in job
    assert "permissions:\n      contents: read\n      pull-requests: read\n    steps:" in job
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in job
    assert "ref: ${{ github.event.pull_request.base.sha }}" in job
    assert "persist-credentials: false" in job
    assert "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0" in job
    assert "shell: bash" in job
    run = job.split("run: |\n", 1)[1]
    assert "${{" not in run
    assert "classifier not present on the base commit" in run
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha }}" in job
    assert "HEAD_SHA: ${{ github.event.pull_request.head.sha }}" in job
    assert ".changed_files" in run
    assert run.index('snapshot > "$RUNNER_TEMP/before.json"') < run.index("gh api --paginate")
    assert run.index("gh api --paginate") < run.index('snapshot > "$RUNNER_TEMP/after.json"')
    assert (
        '--snapshot "$BASE_SHA" "$HEAD_SHA" "$RUNNER_TEMP/before.json" "$RUNNER_TEMP/after.json"'
        in run
    )
