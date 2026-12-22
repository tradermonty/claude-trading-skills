"""Evidence attribution and failure behavior for the explicit refresh command."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import refresh_quality_dashboard as refresh

SHA = "a" * 40
NOW = "2026-10-17T12:00:00Z"
RUN_TIME = "2026-10-15T10:00:00Z"
RUN = {
    "id": 101,
    "status": "completed",
    "conclusion": "success",
    "head_branch": "main",
    "event": "push",
    "head_sha": SHA,
    "updated_at": RUN_TIME,
    "html_url": "https://github.com/owner/repo/actions/runs/101",
}
ARTIFACT = {
    "id": 202,
    "name": "executable-code-coverage-report",
    "expired": False,
    "workflow_run": {"id": 101, "head_sha": SHA},
}


def archive(rows=None, **overrides):
    data = {
        "schema_version": 1,
        "skills": [{"id": "alpha", "actual": 82.5}] if rows is None else rows,
    }
    data.update(overrides)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("per-skill-coverage.json", json.dumps(data))
    return output.getvalue()


class FakeGitHub:
    base = "repos/owner/repo"

    def __init__(self):
        self.runs = [dict(RUN)]
        self.artifacts = [{**ARTIFACT, "workflow_run": dict(ARTIFACT["workflow_run"])}]
        self.payload = archive()
        self.downloaded = []
        self.latest = []
        self.jobs = []
        self.nightly = []
        self.nightly_artifacts = []
        self.replay_artifacts = []
        self.dual_axis_runs = []
        self.dual_axis_artifacts = []
        self.dual_axis_payloads = {}

    def pages(self, endpoint, *, key=None):
        if key == "jobs":
            assert endpoint == "actions/runs/102/jobs?filter=latest&per_page=100"
            return self.jobs
        assert endpoint == "issues?state=open&per_page=100"
        return [
            {"title": "[P0] failure", "labels": []},
            {"title": "a bug", "labels": [{"name": "P1"}]},
            {"title": "[P1] change", "pull_request": {}, "labels": []},
            {"title": "[P2] feature", "labels": []},
        ]

    def get(self, endpoint):
        if endpoint.startswith("actions/workflows/dual-axis-score-report.yml/runs?"):
            event = "schedule" if "event=schedule" in endpoint else "workflow_dispatch"
            assert "status=success&per_page=20" in endpoint
            return {
                "workflow_runs": [run for run in self.dual_axis_runs if run.get("event") == event]
            }
        dual_artifact_match = re.match(
            r"actions/runs/(\d+)/artifacts\?name=dual-axis-score-report&per_page=100$", endpoint
        )
        if dual_artifact_match:
            run_id = int(dual_artifact_match.group(1))
            artifacts = [
                artifact
                for artifact in self.dual_axis_artifacts
                if artifact["workflow_run"]["id"] == run_id
            ]
            return {"total_count": len(artifacts), "artifacts": artifacts}
        if endpoint.startswith("actions/workflows/packaged-deps-nightly.yml/runs?"):
            assert "event=schedule&status=completed" in endpoint
            return {"workflow_runs": self.nightly}
        if endpoint.startswith("actions/runs/103/artifacts?name=packaged-deps-nightly-report"):
            return {"total_count": len(self.nightly_artifacts), "artifacts": self.nightly_artifacts}
        if endpoint == "actions/runs/102/artifacts?name=workflow-replay-report&per_page=100":
            return {"total_count": len(self.replay_artifacts), "artifacts": self.replay_artifacts}
        if endpoint.startswith("actions/workflows/ci.yml/runs?"):
            if "status=completed" in endpoint:
                return {"workflow_runs": self.latest}
            return {"workflow_runs": self.runs}
        assert (
            endpoint
            == "actions/runs/101/artifacts?name=executable-code-coverage-report&per_page=100"
        )
        return {"total_count": len(self.artifacts), "artifacts": self.artifacts}

    def artifact(self, artifact_id):
        self.downloaded.append(artifact_id)
        if artifact_id == 204:
            return self.replay_payload
        if artifact_id in self.dual_axis_payloads:
            return self.dual_axis_payloads[artifact_id]
        return self.nightly_payload if artifact_id == 203 else self.payload


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        refresh, "beta_since", lambda path, sha, ids: dict.fromkeys(ids, "2026-04-01")
    )
    (tmp_path / "skills-index.yaml").write_text(
        yaml.safe_dump(
            {
                "skills": [
                    {
                        "id": "alpha",
                        "status": "production",
                        "verification": {"unit_tests": "passed"},
                    },
                    {"id": "beta", "status": "beta"},
                ]
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "docs/assets").mkdir(parents=True)
    return tmp_path


def test_collected_evidence_keeps_historical_measurement_separate(root):
    gh = FakeGitHub()
    snapshot = refresh.collect(root, gh, NOW, "b" * 40)
    assert snapshot["as_of"] == NOW
    assert snapshot["per_skill_coverage_pct"] == {"alpha": 82.5}
    assert snapshot["open_high_severity_issues"] == 2
    assert snapshot["input_provenance"]["per_skill_coverage_pct"] == {
        "commit": SHA,
        "measured_at": RUN_TIME,
        "source": "https://github.com/owner/repo/actions/runs/101/artifacts/202",
    }
    assert snapshot["input_provenance"]["catalog"]["commit"] == "b" * 40
    assert gh.downloaded == [202]
    assert snapshot["production_verification_declarations"]["unit_tests"] == {
        "passed": 1,
        "not_verified": 0,
        "not_applicable": 0,
    }
    assert snapshot["workflow_replay"] == refresh.NOT_YET_MEASURED
    assert snapshot["executed_smoke_count"] == refresh.NOT_YET_MEASURED
    assert snapshot["latest_successful_live_sample"] == refresh.NOT_YET_MEASURED


@pytest.mark.parametrize("mode", ["expired", "missing", "no-runs"])
def test_unavailable_evidence_is_unknown_and_never_carries_old_values(root, mode):
    (root / refresh.DEFAULT_SNAPSHOT_PATH).write_text('{"per_skill_coverage_pct":{"alpha":99}}')
    gh = FakeGitHub()
    if mode == "expired":
        gh.artifacts[0]["expired"] = True
    elif mode == "missing":
        gh.artifacts = []
    else:
        gh.runs = []
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["per_skill_coverage_pct"] == {}
    assert "per_skill_coverage_pct" not in snapshot["input_provenance"]
    assert not gh.downloaded


@pytest.mark.parametrize("value", [True, -1, 101, float("nan"), float("inf"), "82"])
def test_invalid_percentages_rejected(value):
    with pytest.raises(refresh.RefreshError):
        refresh.coverage_values(archive([{"id": "alpha", "actual": value}]), {"alpha"})


@pytest.mark.parametrize(
    "rows",
    [
        [{"id": "alpha", "actual": 10}, {"id": "alpha", "actual": 20}],
        [{"id": "unknown", "actual": 10}],
        [{}],
        None,
    ],
)
def test_bad_rows_rejected(rows):
    if rows is None:
        payload = archive(skills=None)
    else:
        payload = archive(rows)
    with pytest.raises(refresh.RefreshError):
        refresh.coverage_values(payload, {"alpha"})


@pytest.mark.parametrize("schema", [True, 2, "1", None])
def test_invalid_schema_rejected(schema):
    with pytest.raises(refresh.RefreshError):
        refresh.coverage_values(archive(schema_version=schema), {"alpha"})


def test_nullable_coverage_and_repo_scripts_not_published():
    assert (
        refresh.coverage_values(
            archive(
                [
                    {"id": "alpha", "actual": None},
                    {"id": "repo-scripts", "actual": 91},
                ]
            ),
            {"alpha"},
        )
        == {}
    )


def test_artifact_identity_mismatch_rejected(root):
    gh = FakeGitHub()
    gh.artifacts[0]["workflow_run"]["id"] = 999
    with pytest.raises(refresh.RefreshError, match="identity"):
        refresh.collect(root, gh, NOW, SHA)
    assert gh.downloaded == []


@pytest.mark.parametrize(
    "field,value", [("conclusion", "failure"), ("event", "pull_request"), ("head_branch", "other")]
)
def test_untrusted_ci_run_rejected(root, field, value):
    gh = FakeGitHub()
    gh.runs[0][field] = value
    with pytest.raises(refresh.RefreshError):
        refresh.collect(root, gh, NOW, SHA)


def test_duplicate_artifact_rejected(root):
    gh = FakeGitHub()
    gh.artifacts *= 2
    with pytest.raises(refresh.RefreshError, match="ambiguous"):
        refresh.collect(root, gh, NOW, SHA)


def test_archive_paths_are_never_extracted(tmp_path):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("../per-skill-coverage.json", "{}")
    with pytest.raises(refresh.RefreshError):
        refresh.coverage_values(output.getvalue(), {"alpha"})
    assert list(tmp_path.iterdir()) == []


def test_late_api_failure_leaves_snapshot_and_pages_unchanged(root, monkeypatch):
    paths = [
        root / refresh.DEFAULT_SNAPSHOT_PATH,
        root / "docs/en/quality-dashboard.md",
        root / "docs/ja/quality-dashboard.md",
    ]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("old content")
    gh = FakeGitHub()

    def fail_download(_):
        raise refresh.RefreshError("API failed")

    gh.artifact = fail_download
    monkeypatch.setattr(refresh, "GitHub", lambda _: gh)
    monkeypatch.setattr(refresh, "command", lambda _: SHA.encode())
    assert refresh.main(["--project-root", str(root)]) == 1
    assert all(p.read_text() == "old content" for p in paths)
    assert not (root / refresh.DEFAULT_SNAPSHOT_PATH).with_suffix(".tmp").exists()


def test_github_pagination_flattens_all_pages(monkeypatch):
    calls = []

    def fake_command(args):
        calls.append(args)
        return b'[[{"title":"a"}],[{"title":"b"}]]'

    monkeypatch.setattr(refresh, "command", fake_command)
    assert refresh.GitHub("owner/repo").pages("issues?per_page=100") == [
        {"title": "a"},
        {"title": "b"},
    ]
    assert "--paginate" in calls[0] and "--slurp" in calls[0]


def test_command_timeout_and_errors_hide_response_bodies(monkeypatch):
    monkeypatch.setattr(
        refresh.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, b"", b"secret")
    )
    with pytest.raises(refresh.RefreshError) as error:
        refresh.command(["gh", "api"])
    assert "secret" not in str(error.value)

    def timeout(*args, **kwargs):
        assert kwargs["timeout"] == 60
        raise subprocess.TimeoutExpired(args[0], 60)

    monkeypatch.setattr(refresh.subprocess, "run", timeout)
    with pytest.raises(refresh.RefreshError, match="timed out"):
        refresh.command(["gh", "api"])


def test_workflow_validates_bot_updates_without_recursive_ci():
    workflow = yaml.safe_load(
        (
            Path(__file__).resolve().parents[2] / ".github/workflows/quality-dashboard-refresh.yml"
        ).read_text()
    )
    job = workflow["jobs"]["refresh"]
    assert job["permissions"] == {
        "contents": "read",
        "actions": "read",
        "issues": "read",
    }
    assert job["steps"][0]["with"]["fetch-depth"] == 0
    scripts = "\n".join(step.get("run", "") for step in job["steps"])
    for required in (
        "pytest",
        "ruff check",
        "ruff format --check",
        "--check",
        "check_docs_site.py source",
        "test_stage_quality_dashboard.py",
        "test_propose_quality_dashboard.py",
    ):
        assert required in scripts
    assert "bash scripts/propose_quality_dashboard.sh" not in scripts
    assert "--force" not in scripts
    publisher = (Path(__file__).resolve().parents[1] / "propose_quality_dashboard.sh").read_text()
    assert "--body-file" in publisher
    assert "--force " not in publisher
    assert "--force-with-lease=" in publisher


def test_missing_all_beta_dates_blocks_refresh(root, monkeypatch):
    monkeypatch.setattr(refresh, "beta_since", lambda *args: {})
    with pytest.raises(refresh.RefreshError, match="No beta dates"):
        refresh.collect(root, FakeGitHub(), NOW, SHA)


def test_no_beta_skills_need_no_dates(root):
    index = root / "skills-index.yaml"
    index.write_text(yaml.safe_dump({"skills": [{"id": "alpha", "status": "production"}]}))
    snapshot = refresh.collect(root, FakeGitHub(), NOW, SHA)
    assert snapshot["beta_since"] == {}
    assert "beta_since" not in snapshot["input_provenance"]


def test_beta_dates_have_their_own_evidence(root, monkeypatch):
    def dates(path, sha, ids):
        assert (path, sha, ids) == (root, SHA, {"beta"})
        return {"beta": "2026-04-01"}

    monkeypatch.setattr(refresh, "beta_since", dates)
    snapshot = refresh.collect(root, FakeGitHub(), NOW, SHA)
    assert snapshot["beta_since"] == {"beta": "2026-04-01"}
    assert snapshot["input_provenance"]["beta_since"]["commit"] == SHA


def metadata_job():
    return {
        "name": "Metadata + Workflow checks",
        "run_id": 102,
        "head_sha": "b" * 40,
        "steps": [
            {"name": name, "status": "completed", "conclusion": "success"}
            for names in refresh.DRIFT_STEPS.values()
            for name in names
        ],
    }


def test_newer_failed_ci_does_not_borrow_green_drift_results_from_coverage(root):
    gh = FakeGitHub()
    gh.latest = [
        {
            **RUN,
            "id": 102,
            "head_sha": "b" * 40,
            "conclusion": "failure",
            "html_url": "https://github.com/owner/repo/actions/runs/102",
        }
    ]
    gh.jobs = [metadata_job()]
    for step in gh.jobs[0]["steps"]:
        if step["name"] == "Skill docs drift check":
            step["conclusion"] = "failure"
        if step["name"] == "Navigator snapshot drift check":
            step["conclusion"] = "skipped"
    gh.jobs[0]["steps"].extend([{"name": "Run setup"}] * 2)
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["workflow_replay"] == refresh.NOT_YET_MEASURED
    assert "workflow_replay" not in snapshot["input_provenance"]
    assert snapshot["drift_status"] == {"docs": "check failed", "package": "clean"}
    assert snapshot["input_provenance"]["drift_status"]["commit"] == "b" * 40
    assert snapshot["input_provenance"]["per_skill_coverage_pct"]["commit"] == SHA


def test_missing_step_never_counts_as_clean_even_on_green_run(root):
    gh = FakeGitHub()
    gh.latest = [{**RUN, "id": 102, "head_sha": "b" * 40}]
    gh.jobs = [metadata_job()]
    gh.jobs[0]["steps"] = [
        s for s in gh.jobs[0]["steps"] if s["name"] != "Skillset docs drift check"
    ]
    assert refresh.collect(root, gh, NOW, SHA)["drift_status"] == {
        "navigator": "clean",
        "package": "clean",
    }


@pytest.mark.parametrize("bad", ["sha", "run", "duplicate", "duplicate-step"])
def test_drift_identity_checks(root, bad):
    gh = FakeGitHub()
    gh.latest = [{**RUN, "id": 102, "head_sha": "b" * 40}]
    gh.jobs = [metadata_job()]
    if bad == "sha":
        gh.jobs[0]["head_sha"] = SHA
    elif bad == "run":
        gh.jobs[0]["run_id"] = 101
    elif bad == "duplicate":
        gh.jobs *= 2
    else:
        gh.jobs[0]["steps"] *= 2
    with pytest.raises(refresh.RefreshError):
        refresh.collect(root, gh, NOW, SHA)


def test_job_pagination_and_step_names_match_workflow(monkeypatch):
    monkeypatch.setattr(refresh, "command", lambda _: b'[{"jobs":[1]}, {"jobs":[2]}]')
    assert refresh.GitHub("owner/repo").pages("jobs?per_page=100", key="jobs") == [1, 2]
    workflow = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / ".github/workflows/ci.yml").read_text()
    )
    job = workflow["jobs"]["metadata"]
    assert job["name"] == metadata_job()["name"]
    actual = [step.get("name") for step in job["steps"]]
    for step in metadata_job()["steps"]:
        assert actual.count(step["name"]) == 1


def nightly_zip(rows=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("deps-report.json", json.dumps({"skills": []}))
        if rows is not None:
            zf.writestr("deps-nightly-smoke.json", json.dumps({"skills": rows}))
    return output.getvalue()


def test_nightly_counts_commands_even_when_incomplete_but_ignores_skips(root):
    gh = FakeGitHub()
    gh.nightly = [
        {
            **RUN,
            "event": "schedule",
            "id": 103,
            "head_sha": "c" * 40,
            "html_url": "https://github.com/owner/repo/actions/runs/103",
        }
    ]
    gh.nightly_artifacts = [
        {
            "id": 203,
            "name": "packaged-deps-nightly-report",
            "expired": False,
            "workflow_run": {"id": 103, "head_sha": "c" * 40},
        }
    ]
    gh.nightly_payload = nightly_zip()
    missing = refresh.collect(root, gh, NOW, SHA)
    assert missing["executed_smoke_count"] == refresh.NOT_YET_MEASURED
    assert "executed_smoke_count" not in missing["input_provenance"]
    executed = {
        "script": "test.py",
        "skipped": False,
        "expect_exit_match": True,
        "expect_out_match": True,
    }
    gh.nightly_payload = nightly_zip(
        [
            {"id": "a", "contracts": [executed, {"skipped": True}]},
            {"id": "b", "contracts": [{**executed, "expect_out_match": False}]},
            {"id": "pending", "contracts": []},
        ]
    )
    result = refresh.collect(root, gh, NOW, SHA)
    assert result["executed_smoke_count"] == 2
    assert result["input_provenance"]["executed_smoke_count"]["source"].endswith(
        "/103/artifacts/203"
    )


@pytest.mark.parametrize(
    "rows",
    [
        [{"id": "a", "contracts": [{"skipped": 0}]}],
        [{"id": "a", "contracts": [{"skipped": False}]}],
        [{"id": "a", "contracts": []}, {"id": "a", "contracts": []}],
        [{"id": "a"}],
    ],
)
def test_smoke_rejects_malformed_or_duplicate_evidence(rows):
    with pytest.raises(refresh.RefreshError):
        refresh.smoke_count(nightly_zip(rows))


def test_nightly_harness_failure_does_not_publish_an_undercount():
    failed = {"id": "a", "contracts_status": "not_run", "outcome": "fail", "contracts": []}
    assert refresh.smoke_count(nightly_zip([failed])) is None


def replay_zip(rows, covered=1):
    data = {
        "schema_version": 1,
        "coverage": {"covered": covered, "total": covered},
        "rows": rows,
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("workflow-replay-report.json", json.dumps(data))
    return output.getvalue()


def replay_rows(workflow):
    return [
        {
            "workflow_id": workflow,
            "variant": variant,
            "status": "pass",
            "differences": [],
            "execution": {
                "workflow_id": workflow,
                "variant": variant,
                "steps": [{"step": 1, "executor": "example"}],
                "status": "completed",
            },
        }
        for variant in ("required-only", "full-path")
    ]


def test_replay_reports_both_variants_from_latest_completed_push_even_after_failure(root):
    gh = FakeGitHub()
    latest = {
        **RUN,
        "id": 102,
        "head_sha": "b" * 40,
        "html_url": "https://github.com/owner/repo/actions/runs/102",
        "conclusion": "failure",
    }
    gh.latest = [latest]
    gh.replay_artifacts = [
        {
            "id": 204,
            "name": "workflow-replay-report",
            "expired": False,
            "workflow_run": {"id": 102, "head_sha": latest["head_sha"]},
        }
    ]
    rows = replay_rows("alpha") + replay_rows("beta")
    rows[-1].update(status="drift", differences=["content drift"])
    gh.replay_payload = replay_zip(rows, covered=2)
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["workflow_replay"] == {"passed": 1, "covered": 2}
    assert snapshot["input_provenance"]["workflow_replay"] == {
        "commit": latest["head_sha"],
        "measured_at": RUN_TIME,
        "source": latest["html_url"] + "/artifacts/204",
    }
    gh.replay_artifacts[0]["expired"] = True
    assert refresh.collect(root, gh, NOW, SHA)["workflow_replay"] == refresh.NOT_YET_MEASURED


@pytest.mark.parametrize("outcome", ["error", "halted"])
def test_replay_failure_is_a_measured_zero(outcome):
    rows = replay_rows("alpha")
    if outcome == "error":
        rows[0].pop("execution")
        rows[0]["status"] = "error"
    else:
        rows[0]["execution"]["status"] = "halted"
    assert refresh.replay_results(replay_zip(rows)) == {"passed": 0, "covered": 1}


def test_partial_or_unvalidated_replay_report_is_not_a_measurement():
    rows = replay_rows("alpha")
    assert refresh.replay_results(replay_zip(rows[:-1])) is None
    assert refresh.replay_results(replay_zip(rows, covered=2)) is None
    assert refresh.replay_results(replay_zip([{"stage": "validation", "status": "error"}])) is None


@pytest.mark.parametrize("bad", ["variant", "duplicate", "identity", "missing", "difference"])
def test_malformed_replay_never_counts_as_success(bad):
    rows = replay_rows("alpha")
    if bad == "variant":
        rows[0]["variant"] = "wrong"
    elif bad == "duplicate":
        rows.append(rows[0])
    elif bad == "identity":
        rows[0]["execution"]["workflow_id"] = "beta"
    elif bad == "missing":
        rows[0].pop("execution")
    else:
        rows[0]["differences"] = ["unexpected drift"]
    with pytest.raises(refresh.RefreshError, match="replay"):
        refresh.replay_results(replay_zip(rows))


@pytest.mark.parametrize("steps", [[None], [{"step": 1}], [{"step": True, "executor": "example"}]])
def test_malformed_step_cannot_prove_execution(steps):
    rows = replay_rows("alpha")
    rows[0]["execution"]["steps"] = steps
    with pytest.raises(refresh.RefreshError, match="execution"):
        refresh.replay_results(replay_zip(rows))


def dual_axis_zip(scores=None, **overrides):
    data = {
        "schema_version": 1,
        "generated_at": "2026-12-20T00:00:00Z",
        "commit": SHA,
        "method": refresh.DUAL_AXIS_METHOD,
        "scores": [{"id": "alpha", "score": 95}, {"id": "beta", "score": 72}]
        if scores is None
        else scores,
    }
    data.update(overrides)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("dual-axis-score-report.json", json.dumps(data))
    return output.getvalue()


def dual_run(run_id=104, event="schedule", updated_at="2026-12-20T01:00:00Z"):
    return {
        **RUN,
        "id": run_id,
        "event": event,
        "updated_at": updated_at,
        "html_url": f"https://github.com/owner/repo/actions/runs/{run_id}",
    }


def configure_dual_axis(gh, runs, payloads):
    gh.dual_axis_runs = list(runs)
    gh.dual_axis_artifacts = [
        {
            "id": artifact_id,
            "name": "dual-axis-score-report",
            "expired": False,
            "workflow_run": {"id": run["id"], "head_sha": run["head_sha"]},
        }
        for run, artifact_id in zip(runs, sorted(payloads))
    ]
    gh.dual_axis_payloads = payloads


def test_dual_axis_distribution_collected_with_provenance(root):
    gh = FakeGitHub()
    run = dual_run()
    configure_dual_axis(gh, [run], {205: dual_axis_zip()})
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["schema_version"] == 3
    assert snapshot["dual_axis_score_distribution"] == {
        "method": refresh.DUAL_AXIS_METHOD,
        "total": 2,
        "bands": {"90-100": 1, "80-89": 0, "70-79": 1, "below-70": 0},
    }
    assert snapshot["input_provenance"]["dual_axis_score_distribution"] == {
        "commit": SHA,
        "measured_at": "2026-12-20T01:00:00Z",
        "source": "https://github.com/owner/repo/actions/runs/104/artifacts/205",
    }


@pytest.mark.parametrize(
    ("schedule_time", "dispatch_time", "expected_run", "expected_artifact"),
    [
        ("2026-12-20T01:00:00Z", "2026-12-20T02:00:00Z", 105, 206),
        ("2026-12-20T03:00:00Z", "2026-12-20T02:00:00Z", 104, 205),
    ],
)
def test_dual_axis_uses_newest_successful_run_across_events(
    root, schedule_time, dispatch_time, expected_run, expected_artifact
):
    gh = FakeGitHub()
    schedule = dual_run(104, "schedule", schedule_time)
    dispatch = dual_run(105, "workflow_dispatch", dispatch_time)
    configure_dual_axis(
        gh,
        [schedule, dispatch],
        {
            205: dual_axis_zip(),
            206: dual_axis_zip([{"id": "alpha", "score": 60}, {"id": "beta", "score": 65}]),
        },
    )
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["input_provenance"]["dual_axis_score_distribution"]["source"].endswith(
        f"/{expected_run}/artifacts/{expected_artifact}"
    )


@pytest.mark.parametrize("mode", ["missing", "expired"])
def test_dual_axis_missing_or_expired_is_unknown(root, mode):
    gh = FakeGitHub()
    run = dual_run()
    configure_dual_axis(gh, [run], {205: dual_axis_zip()})
    if mode == "missing":
        gh.dual_axis_artifacts = []
    else:
        gh.dual_axis_artifacts[0]["expired"] = True
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["dual_axis_score_distribution"] == refresh.NOT_YET_MEASURED
    assert "dual_axis_score_distribution" not in snapshot["input_provenance"]


@pytest.mark.parametrize(
    "scores",
    [
        [{"id": "alpha", "score": 95}],
        [{"id": "alpha", "score": 95}, {"id": "beta", "score": 72}, {"id": "gamma", "score": 80}],
    ],
)
def test_dual_axis_stale_catalog_coverage_is_unavailable(root, scores):
    gh = FakeGitHub()
    configure_dual_axis(gh, [dual_run()], {205: dual_axis_zip(scores)})
    snapshot = refresh.collect(root, gh, NOW, SHA)
    assert snapshot["dual_axis_score_distribution"] == refresh.NOT_YET_MEASURED
    assert "dual_axis_score_distribution" not in snapshot["input_provenance"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"schema_version": 2},
        {"schema_version": True},
        {"method": "other"},
        {"generated_at": "not-a-date"},
        {"generated_at": "2026-12-20T00:00:00"},
        {"generated_at": "2026-12-20"},
        {"commit": "b" * 40},
        {"commit": None},
        {"commit": "not-a-commit"},
        {"scores": "not-a-list"},
        {"scores": [{"id": "alpha", "score": 95}, {"id": "alpha", "score": 72}]},
        {"scores": [{"id": "", "score": 95}]},
        {"scores": ["not-an-object"]},
        {"scores": [{"id": "alpha", "score": True}]},
        {"scores": [{"id": "alpha", "score": 95.5}]},
        {"scores": [{"id": "alpha", "score": -1}]},
        {"scores": [{"id": "alpha", "score": 101}]},
    ],
)
def test_dual_axis_malformed_artifact_rejected(root, kwargs):
    gh = FakeGitHub()
    configure_dual_axis(gh, [dual_run()], {205: dual_axis_zip(**kwargs)})
    with pytest.raises(refresh.RefreshError):
        refresh.collect(root, gh, NOW, SHA)


def test_dual_axis_artifact_requires_single_bounded_member(root):
    gh = FakeGitHub()
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zf:
        zf.writestr("other.json", "{}")
    configure_dual_axis(gh, [dual_run()], {205: output.getvalue()})
    with pytest.raises(refresh.RefreshError):
        refresh.collect(root, gh, NOW, SHA)


@pytest.mark.parametrize("bad", ["branch", "conclusion", "sha"])
def test_dual_axis_rejects_untrusted_run_identity(root, bad):
    gh = FakeGitHub()
    run = dual_run()
    if bad == "branch":
        run["head_branch"] = "feature"
    elif bad == "conclusion":
        run["conclusion"] = "failure"
    else:
        run["head_sha"] = "not-a-sha"
    configure_dual_axis(gh, [run], {205: dual_axis_zip()})
    with pytest.raises(refresh.RefreshError):
        refresh.collect(root, gh, NOW, SHA)
