#!/usr/bin/env python3
"""Nightly clean-room smoke runner for per-skill smoke contracts (issue #349).

Consumes the declarative SMOKE_CONTRACTS table from check_skill_deps.py and
executes, per third-party-required executable skill, against its committed
``skill-packages/<id>.skill`` archive (issue #507):

1. a fresh venv installing ONLY the requirements declared in the archive, plus
2. a reverse-import probe for every required distribution, plus
3. each recorded contract command (args, expected exit, expected output
   substrings), or records a pending/skip row when no contract exists yet.

Writes machine-readable evidence JSON: exit 0 for complete success, 1 for
failure, and 2 for incomplete coverage (pending, skipped, or empty).
The nightly was promoted to fail-closed in #349 (checklist item 4), relying
on these exit codes; flipping `continue-on-error` alone would do nothing.

PRs exercise the entry point with an invalid local manifest, stopping before
installation. Only the nightly runs the full clean-room checks.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess  # runner-only; check_skill_deps.py must never import this
import sys
import tempfile
import venv
import zipfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

import check_skill_deps as deps  # noqa: E402

REPO_ROOT = deps.ROOT


def create_venv(path: Path) -> Path:
    """Isolated behind a module function for unit-test substitution."""
    # Under uv's isolated Python 3.9, copying the outer venv executable can
    # lose the base stdlib before ensurepip runs. Follow the interpreter link
    # on POSIX, matching the default of "python -m venv".
    venv.create(path, with_pip=True, symlinks=os.name == "posix")
    return path


def reset_venv_dir(path: Path) -> None:
    """Remove a stale smoke venv so (re-)runs never hit dirty state.

    Isolated behind a module function for unit-test substitution; a
    half-created venv from a crashed run would otherwise surface as harness
    errors for every subsequent nightly."""
    if path.exists():
        shutil.rmtree(path)


def unpack_archive(skill_id: str, root: Path, dest: Path) -> Path:
    """Unpack the committed archive so that repo-relative contract paths
    (``skills/<id>/...``) resolve inside ``dest`` instead of the checkout."""
    with zipfile.ZipFile(root / "skill-packages" / f"{skill_id}.skill") as bundle:
        bundle.extractall(dest / "skills")
    return dest


def run_command(cmd: list[str], timeout: int = 120, cwd: Path | None = None) -> tuple[int, str]:
    """Isolated behind a module function for unit-test substitution."""
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    return proc.returncode, proc.stdout + proc.stderr


def _contract_rows(
    python: Path, skill_id: str, root: Path, unpacked: Path
) -> tuple[list[dict], list[str]]:
    contracts = deps.SMOKE_CONTRACTS.get(skill_id) or []
    if not contracts and skill_id in deps.PENDING_SMOKE_CONTRACTS:
        return [{"contracts_status": "pending_wave2"}], []
    rows: list[dict] = []
    errors: list[str] = []
    for contract in contracts:
        if contract.skip_reason:
            rows.append({"script": "", "skipped": True, "skip_reason": contract.skip_reason})
            continue
        cmd = [str(python), str(unpacked / contract.script), *contract.args]
        code, out = run_command(cmd, cwd=unpacked)
        matched = all(token in out for token in contract.expect_out)
        row = {
            "script": contract.script,
            "args": list(contract.args),
            "expect_exit": contract.expect_exit,
            "expect_exit_match": code == contract.expect_exit,
            "expect_out_match": matched,
            "skipped": False,
        }
        if contract.fixture:
            row["fixture"] = contract.fixture
            row["fixture_present"] = (root / contract.fixture).is_file()
        rows.append(row)
        if code != contract.expect_exit:
            errors.append(f"{contract.script}: expect_exit {contract.expect_exit} got {code}")
        if not matched:
            errors.append(f"{contract.script}: missing expected output {contract.expect_out!r}")
        if contract.fixture and row["fixture_present"] is False:
            errors.append(f"{contract.script}: fixture missing: {contract.fixture}")
    return rows, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="deps-nightly-smoke.json")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    root = (args.root or REPO_ROOT).resolve()

    table_problems = deps.validate_smoke_contracts(root)
    table_problems += deps.pending_contract_gaps(root)
    manifests = sorted((root / "skills").glob("*/requirements.txt"))
    eligible = []
    for manifest in manifests:
        entries, errors = deps.parse_requirements(manifest)
        table_problems.extend(f"{manifest.parent.name}: {error}" for error in errors)
        if any(not entry.optional for entry in entries.values()):
            eligible.append((manifest, entries))
    if table_problems:
        Path(args.output).write_text(
            json.dumps(
                {**_evidence([], table_problems), "table_problems": table_problems}, indent=2
            )
            + "\n"
        )
        for problem in table_problems:
            print(f"TABLE PROBLEM: {problem}")
        print("smoke contract table failed validation")
        return 1

    reverse = {}
    for top, dist in deps.IMPORT_TO_DIST.items():
        reverse.setdefault(dist.lower(), top)

    results = []
    for manifest, entries in eligible:
        skill_id = manifest.parent.name
        required = [e for e in entries.values() if not e.optional]
        venv_dir = root / f".venv-smoke-{skill_id}"
        row = {
            "id": skill_id,
            "ok": True,
            "errors": [],
            "contracts_status": "not_run",
            "contracts": [],
        }
        try:
            with tempfile.TemporaryDirectory(prefix="skill-smoke-") as tmp:
                unpacked = unpack_archive(skill_id, root, Path(tmp).resolve())
                reset_venv_dir(venv_dir)
                python = create_venv(venv_dir) / "bin" / "python"
                code, out = run_command(
                    [
                        str(python),
                        "-m",
                        "pip",
                        "install",
                        "-q",
                        "-r",
                        str(unpacked / "skills" / skill_id / "requirements.txt"),
                    ],
                    timeout=600,
                )
                if code != 0:
                    raise RuntimeError(f"pip install failed: {out.strip()[:400]}")
                for entry in required:
                    top = reverse.get(entry.dist.lower(), entry.dist)
                    code, out = run_command([str(python), "-c", f"import {top}"], cwd=unpacked)
                    if code != 0:
                        row["ok"] = False
                        row["errors"].append(f"cannot import {top}: {out.strip()[-400:]}")
                contract_rows, contract_errors = _contract_rows(python, skill_id, root, unpacked)
                if contract_errors:
                    row["ok"] = False
                    row["errors"].extend(contract_errors)
                if contract_rows == [{"contracts_status": "pending_wave2"}]:
                    row["contracts_status"] = "pending_wave2"
                else:
                    row["contracts"] = contract_rows
                    executed = sum(not contract["skipped"] for contract in contract_rows)
                    if not contract_rows:
                        row["contracts_status"] = "missing"
                    elif executed == len(contract_rows):
                        row["contracts_status"] = "executed"
                    else:
                        row["contracts_status"] = "partial" if executed else "skipped"
        except Exception as exc:  # noqa: BLE001 - evidence harness must record
            row["ok"] = False
            row["errors"].append(f"harness error: {exc}")
        if not row["ok"]:
            row["outcome"] = "fail"
        elif row["contracts_status"] != "executed":
            row["outcome"] = "incomplete"
            row["ok"] = None
        else:
            row["outcome"] = "pass"
        if row["outcome"] == "incomplete":
            print(f"::warning::Smoke coverage incomplete for {skill_id}: {row['contracts_status']}")
        results.append(row)
        print(row["outcome"].upper() + " " + skill_id + _status_suffix(row))

    evidence = _evidence(results)
    Path(args.output).write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    failed = [row["id"] for row in results if row["outcome"] == "fail"]
    if failed:
        print(f"clean-room failures: {', '.join(failed)}")
        return 1
    if evidence["outcome"] == "incomplete":
        print("::warning::Clean-room smoke incomplete; pending, skipped, or no eligible skills")
        return 2
    print("all clean-room smoke rows passed")
    return 0


def _evidence(rows: list[dict], table_problems: list[str] | None = None) -> dict:
    summary = {
        outcome: sum(row["outcome"] == outcome for row in rows)
        for outcome in ("pass", "fail", "incomplete")
    }
    if table_problems or summary["fail"]:
        outcome = "fail"
    elif not rows or summary["incomplete"]:
        outcome = "incomplete"
    else:
        outcome = "pass"
    return {"skills": rows, "summary": summary, "outcome": outcome}


def _status_suffix(row: dict) -> str:
    if row.get("contracts_status") == "pending_wave2":
        return " (contracts pending wave2)"
    return ""


if __name__ == "__main__":
    raise SystemExit(main())
