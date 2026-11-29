"""Regression checks for locked orchestration and the independent PR gate."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SYNC = "uv sync --locked --no-install-project --extra dev --extra ci"


def workflow(name):
    return yaml.load((ROOT / ".github/workflows" / name).read_text(), Loader=yaml.BaseLoader)


def test_every_project_job_uses_locked_environment():
    for name in (
        "ci.yml",
        "fmp-contract-canary.yml",
        "public-csv-contract-canary.yml",
        "compat-nightly.yml",
    ):
        config = workflow(name)
        assert config["permissions"] == {"contents": "read"}
        for job_id, job in config["jobs"].items():
            # Exemptions are keyed by (workflow, job) so a same-named job elsewhere
            # is still checked. `preflight` (fmp-contract-canary.yml) is a bash-only
            # gate: it runs no Python and has no project environment to lock.
            # `hash-locked-install` deliberately installs into a clean venv from
            # requirements.lock with --require-hashes instead of the uv environment.
            if (name, job_id) in {
                ("ci.yml", "market-calendar-compat"),
                ("ci.yml", "dependency-review"),
                ("ci.yml", "hash-locked-install"),
                ("fmp-contract-canary.yml", "preflight"),
            }:
                continue
            steps = job["steps"]
            sync_steps = [step for step in steps if SYNC in step.get("run", "")]
            assert len(sync_steps) == 1, (name, job_id)
            assert 'echo "$PWD/.venv/bin" >> "$GITHUB_PATH"' in sync_steps[0]["run"]
            uv_steps = [step for step in steps if "astral-sh/setup-uv@" in step.get("uses", "")]
            assert len(uv_steps) == 1
            assert uv_steps[0]["with"]["version"] == "0.12.10"
            # Standalone smoke intentionally invokes pip only within its fresh venvs.
            assert all(not step.get("run", "").startswith("pip install") for step in steps)
            assert all("pip install -e" not in step.get("run", "") for step in steps)


def test_packaged_deps_python39_probe_does_not_consume_root_lock():
    job = workflow("packaged-deps-nightly.yml")["jobs"]["smoke"]
    steps = job["steps"]
    setup = next(step for step in steps if "actions/setup-python@" in step.get("uses", ""))
    assert setup["with"]["python-version"] == "3.9"
    runs = "\n".join(step.get("run", "") for step in steps)
    assert SYNC not in runs
    for name in ("Offline dependency declaration report", "Clean-room venv smoke per skill"):
        step = next(step for step in steps if step.get("name") == name)
        run = step["run"]
        # Both steps probe in an isolated environment that must not consume
        # the repository's locked root environment (--isolated --no-project).
        assert run.startswith("uv run --isolated --no-project --with ")
        assert "packaging" in run
    # The declaration report parses skills-index.yaml (load_integrations ->
    # import yaml), so it needs pyyaml. Each package must be its own --with
    # flag: "--with packaging pyyaml" would treat pyyaml as the command to run.
    report = next(
        step for step in steps if step.get("name") == "Offline dependency declaration report"
    )
    run = report["run"]
    # The folded YAML loads as one line: deps first, then the command. Verify
    # both the dependency args and the executed command precisely.
    assert run.strip() == (
        "uv run --isolated --no-project --with packaging --with pyyaml "
        "python scripts/check_skill_deps.py report > deps-report.json"
    )


def test_matrix_only_checks_installed_requirements_and_security_uses_python311():
    jobs = workflow("ci.yml")["jobs"]
    runs = [step.get("run", "") for step in jobs["test"]["steps"]]
    assert 'python scripts/ci_test_matrix.py install --check "${{ matrix.id }}"' in runs
    python_steps = [
        step
        for step in jobs["security"]["steps"]
        if "actions/setup-python@" in step.get("uses", "")
    ]
    assert python_steps[0]["with"]["python-version"] == "3.11"


def test_audit_is_blocking_and_uploads_failure_evidence():
    job = workflow("ci.yml")["jobs"]["supply-chain"]
    assert job.get("continue-on-error", "false") == "false"
    runs = [step.get("run", "") for step in job["steps"]]
    assert "python scripts/check_supply_chain.py check" in runs
    assert "python scripts/check_supply_chain.py audit --report supply-chain-audit.json" in runs
    upload = next(step for step in job["steps"] if "upload-artifact@" in step.get("uses", ""))
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == "supply-chain-audit.json"


def test_dependency_review_is_strict_pr_only_and_read_only():
    job = workflow("ci.yml")["jobs"]["dependency-review"]
    assert job["if"] == "github.event_name == 'pull_request'"
    assert job["permissions"] == {"contents": "read"}
    assert job.get("continue-on-error", "false") == "false"
    action = next(
        step for step in job["steps"] if "dependency-review-action@" in step.get("uses", "")
    )
    assert action["with"] == {
        "fail-on-severity": "low",
        "fail-on-scopes": "runtime, development, unknown",
        "license-check": "false",
    }


def test_compat_jobs_do_isolated_packaged_import():
    # Each compat job must import the core skills' declared dependencies from a
    # clean, isolated environment (issue #311). Running only against the shared
    # dev env masks missing per-skill dependency declarations, so this must be
    # present in both the max-Python PR leg (ci.yml) and the min-Python nightly.
    for name in ("ci.yml", "compat-nightly.yml"):
        config = workflow(name)
        targets = ["compat-smoke"] if name == "ci.yml" else ["compat-nightly"]
        for job_id in targets:
            job = config["jobs"][job_id]
            runs = [step.get("run", "") for step in job["steps"]]
            assert runs.count("python scripts/check_isolated_skill_imports.py") == 1, (
                name,
                job_id,
            )


def test_dependabot_tracks_all_manifest_families_weekly():
    config = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
    assert {
        (item["package-ecosystem"], item.get("directory") or tuple(item["directories"]))
        for item in config["updates"]
    } == {
        ("uv", "/"),
        ("github-actions", "/"),
        ("pip", ("/skills/*",)),  # standalone skills/*/requirements.txt
        ("docker", "/"),  # Dockerfile.sandbox base-image digests
        ("bundler", "/docs"),
    }
    assert all(item["schedule"]["interval"] == "weekly" for item in config["updates"])


def test_dependabot_holds_market_calendar_at_python39_floor():
    # pandas-market-calendars > 5.2.2 breaks the standalone Python 3.9 floor
    # (config/market-calendar-dependency.yaml); bumps need a policy change, not a PR.
    config = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
    for ecosystem in ("uv", "pip"):
        entry = next(item for item in config["updates"] if item["package-ecosystem"] == ecosystem)
        assert {"dependency-name": "pandas-market-calendars"} in entry.get("ignore", [])
    authority = yaml.safe_load((ROOT / "config/market-calendar-dependency.yaml").read_text())
    assert authority["requirement"] == "pandas-market-calendars==5.2.2"
