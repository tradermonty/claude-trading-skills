"""Collect attributable GitHub evidence for the committed quality dashboard.

The generator stays offline. This explicit refresh requires read-only GitHub
access via gh; API failures abort before any output is written.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dashboard_beta import beta_since
from generate_quality_dashboard import (
    DEFAULT_SNAPSHOT_PATH,
    DUAL_AXIS_BANDS,
    DUAL_AXIS_METHOD,
    NOT_YET_MEASURED,
    catalog_fingerprint,
    load_index,
)
from validate_skills_index import VERIFICATION_AXES
from workflow_replay_pkg.constants import VARIANTS


class RefreshError(ValueError):
    """Unavailable or invalid evidence; do not publish a partial refresh."""


DUAL_AXIS_WORKFLOW = "dual-axis-score-report.yml"
DUAL_AXIS_ARTIFACT = "dual-axis-score-report"


def command(args: list[str]) -> bytes:
    try:
        result = subprocess.run(args, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RefreshError(f"command unavailable or timed out: {args[0]}") from exc
    if result.returncode:
        # Do not reflect token-bearing environment or server response bodies.
        raise RefreshError(f"command failed: {args[0]} (exit {result.returncode})")
    return result.stdout


class GitHub:
    def __init__(self, repo: str):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise RefreshError("repository must be OWNER/REPO")
        self.base = f"repos/{repo}"

    def get(self, endpoint: str) -> Any:
        try:
            return json.loads(command(["gh", "api", f"{self.base}/{endpoint}"]))
        except (ValueError, UnicodeError) as exc:
            raise RefreshError("invalid GitHub JSON") from exc

    def pages(self, endpoint: str, *, key: str | None = None) -> list[Any]:
        try:
            pages = json.loads(
                command(["gh", "api", "--paginate", "--slurp", f"{self.base}/{endpoint}"])
            )
            if key is not None:
                if not isinstance(pages, list) or not all(isinstance(p, dict) for p in pages):
                    raise ValueError("expected objects")
                pages = [p.get(key) for p in pages]
            if not isinstance(pages, list) or not all(isinstance(p, list) for p in pages):
                raise ValueError("expected arrays")
            return [row for page in pages for row in page]
        except (ValueError, UnicodeError) as exc:
            raise RefreshError("invalid paginated GitHub JSON") from exc

    def artifact(self, artifact_id: int) -> bytes:
        return command(["gh", "api", f"{self.base}/actions/artifacts/{artifact_id}/zip"])


def coverage_values(archive: bytes, skill_ids: set[str]) -> dict[str, float]:
    """Read one whitelisted member without extracting any archive paths."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            members = [m for m in zf.infolist() if m.filename == "per-skill-coverage.json"]
            if len(members) != 1 or members[0].file_size > 5_000_000:
                raise RefreshError("coverage artifact requires one bounded per-skill-coverage.json")
            data = json.loads(zf.read(members[0]))
        if data.get("schema_version") != 1 or isinstance(data.get("schema_version"), bool):
            raise RefreshError("unsupported coverage schema")
        if not isinstance(data.get("skills"), list):
            raise RefreshError("coverage skills must be an array")
        values = {}
        seen = set()
        for row in data["skills"]:
            sid, value = row["id"], row["actual"]
            if sid in seen or sid not in skill_ids | {"repo-scripts"}:
                raise RefreshError("duplicate or unknown coverage skill")
            seen.add(sid)
            if value is None:
                continue
            if (
                isinstance(value, bool)
                or not isinstance(value, (float, int))
                or not math.isfinite(value)
                or not 0 <= value <= 100
            ):
                raise RefreshError("coverage must be a finite percentage")
            if sid in skill_ids:
                values[sid] = value
        return values
    except (ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile) as exc:
        raise RefreshError(f"invalid coverage artifact: {exc}") from exc


def dual_axis_distribution(
    archive: bytes, skill_ids: set[str], *, expected_commit: str
) -> dict[str, Any] | None:
    """Read the deterministic auto-axis report; None means stale/unavailable."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            members = [m for m in zf.infolist() if m.filename == "dual-axis-score-report.json"]
            if len(members) != 1 or members[0].file_size > 1_000_000:
                raise RefreshError(
                    "dual-axis artifact requires one bounded dual-axis-score-report.json"
                )
            data = json.loads(zf.read(members[0]))
        if not isinstance(data, dict):
            raise RefreshError("dual-axis report must be an object")
        if data.get("schema_version") != 1 or isinstance(data.get("schema_version"), bool):
            raise RefreshError("unsupported dual-axis schema")
        if data.get("method") != DUAL_AXIS_METHOD:
            raise RefreshError("unsupported dual-axis method")
        generated_at = data.get("generated_at")
        if not isinstance(generated_at, str):
            raise RefreshError("invalid dual-axis generated_at")
        try:
            parsed_generated_at = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise RefreshError("invalid dual-axis generated_at") from exc
        if parsed_generated_at.tzinfo is None:
            raise RefreshError("dual-axis generated_at must include a timezone")
        report_commit = data.get("commit")
        if (
            not isinstance(report_commit, str)
            or not re.fullmatch(r"[0-9a-f]{40}", report_commit)
            or report_commit != expected_commit
        ):
            raise RefreshError("dual-axis commit does not match the workflow run")
        scores = data.get("scores")
        if not isinstance(scores, list):
            raise RefreshError("dual-axis scores must be an array")
        bands = {key: 0 for key in DUAL_AXIS_BANDS}
        seen: set[str] = set()
        for row in scores:
            if not isinstance(row, dict):
                raise RefreshError("dual-axis score row must be an object")
            skill_id, score = row.get("id"), row.get("score")
            if not isinstance(skill_id, str) or not skill_id or skill_id in seen:
                raise RefreshError("dual-axis score row has an invalid or duplicate skill id")
            seen.add(skill_id)
            if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
                raise RefreshError("dual-axis score must be an integer 0..100")
            if score >= 90:
                bands["90-100"] += 1
            elif score >= 80:
                bands["80-89"] += 1
            elif score >= 70:
                bands["70-79"] += 1
            else:
                bands["below-70"] += 1
        if seen != skill_ids:
            return None
        return {"method": DUAL_AXIS_METHOD, "total": len(seen), "bands": bands}
    except RefreshError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile) as exc:
        raise RefreshError(f"invalid dual-axis artifact: {exc}") from exc


def dual_axis_evidence(
    github: GitHub, skill_ids: set[str]
) -> tuple[dict[str, Any], dict[str, str]] | None:
    run = latest_successful_run(github, DUAL_AXIS_WORKFLOW, ("schedule", "workflow_dispatch"))
    if not run:
        return None
    artifact = report_artifact(github, run, DUAL_AXIS_ARTIFACT)
    if not artifact:
        return None
    distribution = dual_axis_distribution(
        github.artifact(artifact["id"]), skill_ids, expected_commit=run["head_sha"]
    )
    if distribution is None:
        return None
    return distribution, {
        **run_source(run),
        "source": f"{run['html_url']}/artifacts/{artifact['id']}",
    }


def _validate_run_identity(run: dict, workflow: str, event: str, status: str) -> None:
    if (
        run.get("head_branch") != "main"
        or run.get("event") != event
        or run.get("status") != "completed"
        or (status == "success" and run.get("conclusion") != "success")
        or not re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha", ""))
        or type(run.get("id")) is not int
    ):
        raise RefreshError(f"unexpected {workflow} run identity")


def latest_run(github: GitHub, workflow: str, event: str, status: str) -> dict | None:
    runs = github.get(
        f"actions/workflows/{workflow}/runs?branch=main&event={event}&status={status}&per_page=1"
    )["workflow_runs"]
    if not runs:
        return None
    run = runs[0]
    _validate_run_identity(run, workflow, event, status)
    return run


def _run_timestamp(run: dict) -> datetime:
    value = run.get("updated_at")
    if not isinstance(value, str):
        raise RefreshError("run updated_at is missing")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RefreshError("run updated_at is not ISO-8601") from exc


def latest_successful_run(github: GitHub, workflow: str, events: tuple[str, ...]) -> dict | None:
    candidates: list[dict] = []
    for event in events:
        runs = github.get(
            f"actions/workflows/{workflow}/runs?branch=main&event={event}"
            "&status=success&per_page=20"
        )["workflow_runs"]
        for run in runs:
            _validate_run_identity(run, workflow, event, "success")
            candidates.append(run)
    if not candidates:
        return None
    return max(candidates, key=lambda run: (_run_timestamp(run), run["id"]))


def run_source(run: dict) -> dict[str, str]:
    return {"commit": run["head_sha"], "measured_at": run["updated_at"], "source": run["html_url"]}


def report_artifact(github: GitHub, run: dict, name: str) -> dict | None:
    # Filter by name on the server. Additional test matrix rows must not hide the report.
    listing = github.get(f"actions/runs/{run['id']}/artifacts?name={name}&per_page=100")
    if listing["total_count"] != len(listing["artifacts"]):
        raise RefreshError("artifact list is truncated")
    candidates = [
        a for a in listing["artifacts"] if a["name"] == name and a.get("expired") is False
    ]
    if not candidates:
        return None
    if len(candidates) != 1:
        raise RefreshError(f"ambiguous artifacts for {name}")
    artifact = candidates[0]
    identity = artifact.get("workflow_run") or {}
    if identity.get("id") != run["id"] or identity.get("head_sha") != run["head_sha"]:
        raise RefreshError("artifact run identity mismatch")
    return artifact


DRIFT_STEPS = {
    "package": ("Skill package drift check (all skills)",),
    "docs": (
        "Skillset docs drift check",
        "Skill docs drift check",
        "Workflow docs drift check",
        "README catalog drift check",
        "Quality dashboard drift check",
    ),
    "navigator": ("Navigator snapshot drift check",),
}


def drift_checks(github: GitHub, run: dict) -> dict[str, str]:
    jobs = github.pages(f"actions/runs/{run['id']}/jobs?filter=latest&per_page=100", key="jobs")
    metadata = [j for j in jobs if j["name"] == "Metadata + Workflow checks"]
    if not metadata:
        return {}
    if len(metadata) != 1:
        raise RefreshError("ambiguous metadata jobs")
    job = metadata[0]
    if job.get("run_id") != run["id"] or job.get("head_sha") != run["head_sha"]:
        raise RefreshError("metadata job run identity mismatch")
    checks = {}
    expected = {name for group in DRIFT_STEPS.values() for name in group}
    for step in job.get("steps") or []:
        name = step["name"]
        if name not in expected:
            continue
        if name in checks:
            raise RefreshError("ambiguous CI step name")
        checks[name] = step.get("conclusion") if step.get("status") == "completed" else None
    result = {}
    for key, names in DRIFT_STEPS.items():
        outcomes = {checks.get(name) for name in names}
        if "failure" in outcomes:
            result[key] = "check failed"
        elif outcomes == {"success"}:
            result[key] = "clean"
    return result


def _valid_replay_steps(steps: object) -> bool:
    if not isinstance(steps, list) or not steps:
        return False
    previous = 0
    for step in steps:
        if not isinstance(step, dict) or type(step.get("step")) is not int:
            return False
        if step["step"] <= previous or not step.get("executor"):
            return False
        previous = step["step"]
    return True


def _replay_passed(row: dict) -> bool:
    if row.get("status") in ("error", "drift"):
        return False
    execution = row.get("execution")
    if (
        row.get("status") != "pass"
        or row.get("differences") != []
        or not isinstance(execution, dict)
        or execution.get("workflow_id") != row["workflow_id"]
        or execution.get("variant") != row["variant"]
        or execution.get("status") not in ("completed", "halted")
        or not _valid_replay_steps(execution.get("steps"))
    ):
        raise RefreshError("invalid replay execution evidence")
    return execution["status"] == "completed"


def replay_results(archive: bytes) -> dict[str, int] | None:
    """Count completed workflows, using the inventory from the measured run."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            entries = [m for m in zf.infolist() if m.filename == "workflow-replay-report.json"]
            if len(entries) != 1 or entries[0].file_size > 5_000_000:
                raise RefreshError("expected one bounded workflow replay report")
            report = json.loads(zf.read(entries[0]))
    except (ValueError, zipfile.BadZipFile) as exc:
        raise RefreshError("invalid replay artifact") from exc
    if (
        not isinstance(report, dict)
        or type(report.get("schema_version")) is not int
        or report["schema_version"] != 1
    ):
        raise RefreshError("unsupported replay schema")
    coverage, rows = report.get("coverage"), report.get("rows")
    if not isinstance(coverage, dict) or not isinstance(rows, list):
        raise RefreshError("invalid replay report")
    covered, total = coverage.get("covered"), coverage.get("total")
    if type(covered) is not int or type(total) is not int or not 0 <= covered <= total:
        raise RefreshError("invalid replay coverage counts")

    results: dict[str, dict[str, bool]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise RefreshError("invalid workflow replay row")
        if row.get("stage") == "validation" and row.get("status") == "error":
            return None
        workflow, variant = row.get("workflow_id"), row.get("variant")
        if not isinstance(workflow, str) or not workflow.strip() or variant not in VARIANTS:
            raise RefreshError("invalid replay workflow or variant")
        variants = results.setdefault(workflow, {})
        if variant in variants:
            raise RefreshError("duplicate workflow replay variant")
        variants[variant] = _replay_passed(row)

    if (
        not covered
        or len(results) != covered
        or any(len(v) != len(VARIANTS) for v in results.values())
    ):
        return None
    return {"passed": sum(all(v.values()) for v in results.values()), "covered": covered}


def smoke_count(archive: bytes) -> int | None:
    """Count observed commands only. A declaration report alone proves no execution."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            entries = [m for m in zf.infolist() if m.filename == "deps-nightly-smoke.json"]
            if not entries:
                return None
            if len(entries) != 1 or entries[0].file_size > 5_000_000:
                raise RefreshError("expected one bounded smoke report")
            report = json.loads(zf.read(entries[0]))
    except (ValueError, zipfile.BadZipFile) as exc:
        raise RefreshError(f"invalid nightly artifact: {exc}") from exc
    if not isinstance(report, dict) or not isinstance(report.get("skills"), list):
        raise RefreshError("expected a nightly skill array")
    if report.get("table_problems"):
        return None
    count = 0
    seen = set()
    for row in report["skills"]:
        if not isinstance(row, dict) or not isinstance(row.get("contracts"), list):
            raise RefreshError("invalid nightly skill")
        sid = row.get("id")
        if not isinstance(sid, str) or not sid or sid in seen:
            raise RefreshError("invalid or duplicate nightly skill ID")
        seen.add(sid)
        # A harness error (e.g. command timeout) can lose earlier results for that skill.
        if row.get("contracts_status") == "not_run":
            return None
        for entry in row["contracts"]:
            if not isinstance(entry, dict) or type(entry.get("skipped")) is not bool:
                raise RefreshError("invalid smoke contract")
            if entry["skipped"]:
                continue
            if not entry.get("script") or not all(
                type(entry.get(field)) is bool
                for field in ("expect_exit_match", "expect_out_match")
            ):
                raise RefreshError("incomplete smoke command evidence")
            count += 1
    return count


def collect(root: Path, github: GitHub, measured_at: str, commit: str) -> dict[str, Any]:
    index = load_index(root)
    skills = index.get("skills", [])
    skill_ids = {s["id"] for s in skills}
    snapshot: dict[str, Any] = {
        "schema_version": 3,
        "as_of": measured_at,
        "per_skill_coverage_pct": {},
        "beta_since": {},
        "dual_axis_score_distribution": NOT_YET_MEASURED,
        "open_high_severity_issues": NOT_YET_MEASURED,
        "last_successful_ci_timestamp": NOT_YET_MEASURED,
        "executed_smoke_count": NOT_YET_MEASURED,
        "workflow_replay": NOT_YET_MEASURED,
        "latest_successful_live_sample": NOT_YET_MEASURED,
        "drift_status": {},
        "input_provenance": {},
    }
    provenance = snapshot["input_provenance"]
    provenance["catalog"] = {
        "content_sha256": catalog_fingerprint(root),
        "commit": commit,
        "measured_at": measured_at,
        "source": "skills-index.yaml; config/ci-test-policy.yaml; examples/workflows/replay-coverage.yaml",
    }
    axes = {}
    for axis in sorted(VERIFICATION_AXES):
        axes[axis] = {
            status: sum(
                s.get("verification", {}).get(axis, "not_verified") == status
                for s in skills
                if s.get("status") == "production"
            )
            for status in ("passed", "not_verified", "not_applicable")
        }
    snapshot["production_verification_declarations"] = axes
    provenance["production_verification_declarations"] = dict(provenance["catalog"])

    issues = github.pages("issues?state=open&per_page=100")
    snapshot["open_high_severity_issues"] = sum(
        "pull_request" not in issue
        and (
            re.search(r"\[P[01]\]", issue.get("title", ""), flags=re.IGNORECASE) is not None
            or any(
                label.get("name", "").lower() in {"p0", "p1", "priority:p0", "priority:p1"}
                for label in issue.get("labels", [])
            )
        )
        for issue in issues
    )
    provenance["open_high_severity_issues"] = {
        "commit": "not applicable (live issue state)",
        "measured_at": measured_at,
        "source": f"https://github.com/{github.base.removeprefix('repos/')}/issues",
    }
    beta_ids = {s["id"] for s in skills if s.get("status") == "beta"}
    dates = beta_since(root, commit, beta_ids)
    if beta_ids and not dates:
        raise RefreshError("No beta dates measured. Check full Git history and skills-index.yaml.")
    if dates:
        snapshot["beta_since"] = dates
        provenance["beta_since"] = {
            "commit": commit,
            "measured_at": measured_at,
            "source": "skills-index.yaml (first-parent Git history)",
        }

    dual_axis = dual_axis_evidence(github, skill_ids)
    if dual_axis is not None:
        snapshot["dual_axis_score_distribution"], provenance["dual_axis_score_distribution"] = (
            dual_axis
        )

    nightly = latest_run(github, "packaged-deps-nightly.yml", "schedule", "completed")
    if nightly:
        artifact = report_artifact(github, nightly, "packaged-deps-nightly-report")
        if artifact:
            count = smoke_count(github.artifact(artifact["id"]))
            if count is not None:
                snapshot["executed_smoke_count"] = count
                provenance["executed_smoke_count"] = {
                    **run_source(nightly),
                    "source": f"{nightly['html_url']}/artifacts/{artifact['id']}",
                }

    # A failed push may have the newest drift evidence. Never substitute an older green run.
    latest = latest_run(github, "ci.yml", "push", "completed")
    if latest:
        checks = drift_checks(github, latest)
        if checks:
            snapshot["drift_status"] = checks
            provenance["drift_status"] = run_source(latest)
        artifact = report_artifact(github, latest, "workflow-replay-report")
        if artifact:
            replay = replay_results(github.artifact(artifact["id"]))
            if replay is not None:
                snapshot["workflow_replay"] = replay
                provenance["workflow_replay"] = {
                    **run_source(latest),
                    "source": f"{latest['html_url']}/artifacts/{artifact['id']}",
                }

    run = latest_run(github, "ci.yml", "push", "success")
    if not run:
        return snapshot
    snapshot["last_successful_ci_timestamp"] = run["updated_at"]
    provenance["last_successful_ci_timestamp"] = run_source(run)
    artifact = report_artifact(github, run, "executable-code-coverage-report")
    if artifact:
        snapshot["per_skill_coverage_pct"] = coverage_values(
            github.artifact(artifact["id"]), skill_ids
        )
        provenance["per_skill_coverage_pct"] = {
            **run_source(run),
            "source": f"{run['html_url']}/artifacts/{artifact['id']}",
        }
    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="tradermonty/claude-trading-skills")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    try:
        commit = (
            command(["git", "-C", str(args.project_root), "rev-parse", "HEAD"]).decode().strip()
        )
        measured_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        snapshot = collect(args.project_root, GitHub(args.repo), measured_at, commit)
        path = args.project_root / DEFAULT_SNAPSHOT_PATH
        payload = json.dumps(snapshot, indent=2, sort_keys=True, allow_nan=False) + "\n"
        path.with_suffix(".tmp").write_text(payload, encoding="utf-8")
        path.with_suffix(".tmp").replace(path)
    except (RefreshError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
