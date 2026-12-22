"""Offline checks for the read-only to publication handoff."""

from pathlib import Path

import pytest
import yaml

from scripts.stage_quality_dashboard import FILES, fingerprint, read_files, stage


def test_write_job_requires_successful_changed_main_refresh():
    workflow = (
        Path(__file__).resolve().parents[2] / ".github/workflows/quality-dashboard-refresh.yml"
    )
    config = yaml.safe_load(workflow.read_text())
    assert config["permissions"] == {"contents": "read"}
    jobs = config["jobs"]
    assert set(jobs) == {"refresh", "publish"}
    refresh, publish = jobs["refresh"], jobs["publish"]
    assert publish["needs"] == "refresh"
    assert publish["if"] == (
        "github.ref == 'refs/heads/main' && needs.refresh.result == 'success' && "
        "needs.refresh.outputs.changed == 'true'"
    )
    assert publish["permissions"] == {"contents": "write", "pull-requests": "write"}
    for job in (refresh, publish):
        assert "env" not in job
        checkout = job["steps"][0]["with"]
        assert checkout["ref"] == "${{ github.sha }}"
        assert checkout["persist-credentials"] is False
        token_steps = [s for s in job["steps"] if "GH_TOKEN" in s.get("env", {})]
        assert len(token_steps) == 1
        if job is refresh:
            assert "refresh_quality_dashboard.py --repo" in token_steps[0]["run"]
        else:
            assert token_steps[0] == job["steps"][-1]

    upload = refresh["steps"][-1]
    assert set(upload["with"]["path"].splitlines()) == {"docs/" + name for name in FILES}
    assert upload["with"]["if-no-files-found"] == "error"
    assert refresh["outputs"]["changed"] == "${{ steps.validated.outputs.changed }}"
    _, setup, download, verify, propose = publish["steps"]
    assert setup["with"]["python-version"] == "3.11"
    assert download["with"]["path"] == "${{ runner.temp }}/dashboard"
    assert download["with"]["name"] == "${{ needs.refresh.outputs.artifact }}"
    assert verify["env"]["EXPECTED_DIGEST"] == "${{ needs.refresh.outputs.digest }}"
    assert (
        'scripts/stage_quality_dashboard.py "$RUNNER_TEMP/dashboard" "$EXPECTED_DIGEST"'
        in verify["run"]
    )
    assert propose["run"] == "bash scripts/propose_quality_dashboard.sh"


@pytest.fixture
def handoff(tmp_path):
    source = tmp_path / "artifact"
    docs = tmp_path / "docs"
    for name in FILES:
        for root in (source, docs):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
        (docs / name).write_bytes(b"baseline")
        (source / name).write_bytes(b"{}" if name.endswith(".json") else name.encode())
    return source, fingerprint(read_files(source)), docs


def test_only_validated_bytes_are_copied(handoff):
    source, digest, docs = handoff
    stage(source, digest, docs)
    assert read_files(source) == read_files(docs)


@pytest.mark.parametrize("problem", ["extra", "missing", "tamper", "invalid", "symlink", "target"])
def test_reject_before_writing(handoff, problem):
    source, digest, docs = handoff
    page = source / FILES[-1]
    if problem == "extra":
        (source / ".unexpected").write_text("extra")
    elif problem == "missing":
        page.unlink()
    elif problem == "tamper":
        page.write_text("modified")
    elif problem == "invalid":
        (source / FILES[0]).write_text("[]")
    elif problem == "symlink":
        page.unlink()
        page.symlink_to(docs / FILES[0])
    else:
        target = docs / FILES[-1]
        target.unlink()
        target.symlink_to(docs / FILES[0])
    with pytest.raises(ValueError):
        stage(source, digest, docs)
    assert all((docs / name).read_bytes() == b"baseline" for name in FILES)
