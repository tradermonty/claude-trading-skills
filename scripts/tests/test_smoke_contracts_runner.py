"""Tests for scripts/smoke_contracts_runner.py (issue #349).

Execution apparatus is isolated behind `run_command`/`create_venv` so these
unit tests monkeypatch them. The CLI regression stops at table validation,
before any environment creation, installation, or network access.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

import check_skill_deps as deps  # noqa: E402
import smoke_contracts_runner as runner  # noqa: E402


def _fake_cmds(commands):
    """Route fake results by (code, out) when '--help' appears in the cmd;
    anything else (pip install, import probes) succeeds."""
    help_code, help_out = commands.get("help", (0, "usage: demo"))

    def run_command(cmd, timeout=120, cwd=None):
        if "--help" in cmd[2:]:
            return help_code, help_out
        return 0, ""

    return run_command


def _manifest(root: Path, skill_id: str, text: str) -> Path:
    skill_dir = root / "skills" / skill_id
    skill_dir.mkdir(parents=True, exist_ok=True)
    manifest = skill_dir / "requirements.txt"
    manifest.write_text(text, encoding="utf-8")
    _package(root, skill_id)
    return manifest


def _package(root: Path, skill_id: str) -> Path:
    archive = root / "skill-packages" / f"{skill_id}.skill"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in sorted((root / "skills" / skill_id).rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(root / "skills"))
    return archive


def test_nested_venv_uses_interpreter_links_on_posix(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(runner.venv, "create", lambda path, **opts: calls.append((path, opts)))
    assert runner.create_venv(tmp_path) == tmp_path
    assert calls == [(tmp_path, {"with_pip": True, "symlinks": os.name == "posix"})]


def test_cli_writes_failure_evidence_and_exits_nonzero(tmp_path):
    # The nightly invokes the file. Direct main() calls bypass the entry point.
    _manifest(tmp_path, "demo", "invalid requirement!\n")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "smoke_contracts_runner.py"),
            "--root",
            str(tmp_path),
            "--output",
            "deps-nightly-smoke.json",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    evidence = json.loads((tmp_path / "deps-nightly-smoke.json").read_text(encoding="utf-8"))
    assert evidence["outcome"] == "fail"
    assert evidence["skills"] == []
    assert any("demo: line 1: invalid requirement" in p for p in evidence["table_problems"])


def _base(root, monkeypatch, created=None):
    _manifest(root, "demo", "demothirdparty>=1.0\n")
    (root / "scripts").mkdir()
    monkeypatch.setattr(
        runner,
        "create_venv",
        (lambda path: created.append(path) or path) if created is not None else (lambda path: path),
    )
    monkeypatch.setattr(
        runner, "run_command", lambda cmd, timeout=120, cwd=None: (0, "usage: demo")
    )
    # Fake roots must not see the real table; tests install their own subset.
    monkeypatch.setattr(deps, "SMOKE_CONTRACTS", {})
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", ())


def _demo_script(root: Path) -> Path:
    script = root / "skills/demo/scripts/run.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("print('demo')\n", encoding="utf-8")
    _package(root, "demo")
    return script


def test_main_exit_zero_all_ok(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    created = []
    _base(root, monkeypatch, created)
    _demo_script(root)
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {
            "demo": [
                deps.SmokeContract(
                    script="skills/demo/scripts/run.py",
                    args=("--help",),
                    expect_out=("usage:",),
                )
            ]
        },
    )
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 0
    evidence = json.loads(output.read_text())
    (demo_row,) = [row for row in evidence["skills"] if row["id"] == "demo"]
    assert demo_row["ok"] is True
    assert demo_row["outcome"] == "pass"
    assert evidence["outcome"] == "pass"
    assert evidence["summary"] == {"pass": 1, "fail": 0, "incomplete": 0}
    (contract,) = demo_row["contracts"]
    assert contract["expect_out_match"] is True
    assert created == [root / ".venv-smoke-demo"]


def test_main_exit_one_on_contract_expectation_miss(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {"demo": [deps.SmokeContract(script="skills/demo/scripts/run.py", args=("--help",))]},
    )
    monkeypatch.setattr(runner, "run_command", _fake_cmds({"help": (1, "boom")}))
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    evidence = json.loads(output.read_text())
    (demo_row,) = [row for row in evidence["skills"] if row["id"] == "demo"]
    assert demo_row["ok"] is False
    assert any("expect_exit" in err for err in demo_row["errors"])


def test_main_exit_one_on_harness_error(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)

    def broken_create(path):
        raise RuntimeError("venv boom")

    monkeypatch.setattr(runner, "create_venv", broken_create)
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", ("demo",))
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    evidence = json.loads(output.read_text())
    (demo_row,) = [row for row in evidence["skills"] if row["id"] == "demo"]
    assert demo_row["ok"] is False
    assert any("harness error" in err for err in demo_row["errors"])


def test_main_exit_one_on_expect_out_mismatch(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {
            "demo": [
                deps.SmokeContract(
                    script="skills/demo/scripts/run.py",
                    args=("--help",),
                    expect_out=("usage:", "--required-flag-that-is-absent"),
                )
            ]
        },
    )
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    evidence = json.loads(output.read_text())
    (demo_row,) = [row for row in evidence["skills"] if row["id"] == "demo"]
    (contract,) = demo_row["contracts"]
    assert contract["expect_out_match"] is False
    assert any("missing expected output" in err for err in demo_row["errors"])


def test_main_exit_one_on_table_validation_problem(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _manifest(root, "demo", "demothirdparty>=1.0\n")
    (root / "scripts").mkdir()
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {"nosuchskill": [deps.SmokeContract(script="", args=(), skip_reason="x")]},
    )
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    evidence = json.loads(output.read_text())
    assert any("unknown skill" in p for p in evidence["table_problems"])
    assert evidence["outcome"] == "fail"
    assert evidence["summary"] == {"pass": 0, "fail": 0, "incomplete": 0}


def test_pending_skills_are_incomplete(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", ("demo",))
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 2
    evidence = json.loads(output.read_text())
    (demo_row,) = evidence["skills"]
    assert demo_row["contracts_status"] == "pending_wave2"
    assert demo_row["ok"] is None
    assert demo_row["outcome"] == "incomplete"
    assert evidence["outcome"] == "incomplete"


def test_skip_contract_recorded_as_skipped(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {"demo": [deps.SmokeContract(script="", args=(), skip_reason="windows-only MT5 terminal")]},
    )
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 2
    evidence = json.loads(output.read_text())
    (demo_row,) = evidence["skills"]
    assert demo_row["ok"] is None
    assert demo_row["outcome"] == "incomplete"
    (skip,) = demo_row["contracts"]
    assert skip["skipped"] is True and skip["skip_reason"]


def test_mixed_skipped_and_executed_contracts_are_incomplete(tmp_path, monkeypatch, capsys):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {
            "demo": [
                deps.SmokeContract(script="skills/demo/scripts/run.py", args=("--help",)),
                deps.SmokeContract(script="", skip_reason="requires a terminal"),
            ]
        },
    )
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 2
    evidence = json.loads(output.read_text())
    assert evidence["outcome"] == "incomplete"
    assert evidence["summary"] == {"pass": 0, "fail": 0, "incomplete": 1}
    assert evidence["skills"][0]["contracts_status"] == "partial"
    assert evidence["skills"][0]["ok"] is None
    assert "::warning::" in capsys.readouterr().out


def test_failure_dominates_incomplete_coverage(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    _manifest(root, "pending", "demothirdparty>=1.0\n")
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", ("pending",))
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {
            "demo": [
                deps.SmokeContract(script="skills/demo/scripts/run.py", args=("--help",)),
                deps.SmokeContract(script="", skip_reason="requires a terminal"),
            ]
        },
    )
    monkeypatch.setattr(runner, "run_command", _fake_cmds({"help": (1, "boom")}))
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    evidence = json.loads(output.read_text())
    assert evidence["outcome"] == "fail"
    assert evidence["summary"] == {"pass": 0, "fail": 1, "incomplete": 1}
    assert evidence["skills"][0]["ok"] is False


def test_empty_inventory_cannot_pass(tmp_path, monkeypatch, capsys):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setattr(deps, "SMOKE_CONTRACTS", {})
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", ())
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 2
    evidence = json.loads(output.read_text())
    assert evidence["outcome"] == "incomplete"
    assert evidence["summary"] == {"pass": 0, "fail": 0, "incomplete": 0}
    assert "::warning::" in capsys.readouterr().out


def test_empty_contract_list_is_incomplete(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    monkeypatch.setattr(deps, "SMOKE_CONTRACTS", {"demo": []})
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 2
    evidence = json.loads(output.read_text())
    assert evidence["outcome"] == "incomplete"
    assert evidence["skills"][0]["ok"] is None


def test_malformed_manifest_cannot_hide_behind_passing_skill(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    created = []
    _base(root, monkeypatch, created)
    _demo_script(root)
    _manifest(root, "malformed", "requests @ https://example.invalid/pkg.whl\n")
    monkeypatch.setattr(
        deps,
        "SMOKE_CONTRACTS",
        {
            "demo": [
                deps.SmokeContract(script="skills/demo/scripts/run.py", args=("--help",)),
            ]
        },
    )
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    evidence = json.loads(output.read_text())
    assert evidence["outcome"] == "fail"
    assert any("malformed" in problem for problem in evidence["table_problems"])
    assert evidence["skills"] == []
    assert created == []


def _demo_contract(**kwargs):
    return deps.SmokeContract("skills/demo/scripts/run.py", ("--help",), **kwargs)


def test_contract_executes_the_archive_not_the_checkout(tmp_path, monkeypatch):
    """A stale or broken archive must not pass because the checkout works."""
    _manifest(tmp_path, "demo", "demothirdparty>=1.0\n")
    script = _demo_script(tmp_path)
    script.write_text("import os; print('archive', os.getcwd())\n", encoding="utf-8")
    _package(tmp_path, "demo")
    script.write_text("print('checkout')\n", encoding="utf-8")
    monkeypatch.setattr(
        deps, "SMOKE_CONTRACTS", {"demo": [_demo_contract(expect_out=("archive",))]}
    )
    unpacked = runner.unpack_archive("demo", tmp_path, tmp_path / "out")
    rows, errors = runner._contract_rows(Path(sys.executable), "demo", tmp_path, unpacked)
    assert errors == []
    assert rows[0]["expect_out_match"] is True

    with zipfile.ZipFile(tmp_path / "skill-packages/demo.skill", "w") as bundle:
        bundle.writestr("demo/requirements.txt", "demothirdparty>=1.0\n")
    unpacked = runner.unpack_archive("demo", tmp_path, tmp_path / "without-script")
    _, errors = runner._contract_rows(Path(sys.executable), "demo", tmp_path, unpacked)
    assert any("expect_exit 0 got 2" in error for error in errors)


def test_install_and_contract_use_the_unpacked_directory(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    monkeypatch.setattr(deps, "SMOKE_CONTRACTS", {"demo": [_demo_contract()]})
    calls = []

    def run_command(cmd, timeout=120, cwd=None):
        calls.append((cmd, cwd))
        return 0, ""

    monkeypatch.setattr(runner, "run_command", run_command)
    assert runner.main(["--output", str(tmp_path / "e.json"), "--root", str(root)]) == 0
    (install, _), _, (contract, cwd) = calls
    assert Path(install[-1]) == cwd / "skills/demo/requirements.txt"
    assert Path(contract[1]) == cwd / "skills/demo/scripts/run.py"
    assert root not in cwd.parents
    assert not cwd.exists()


def test_missing_archive_fails_the_skill(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    _base(root, monkeypatch)
    _demo_script(root)
    (root / "skill-packages/demo.skill").unlink()
    monkeypatch.setattr(deps, "SMOKE_CONTRACTS", {"demo": [_demo_contract()]})
    output = tmp_path / "evidence.json"
    assert runner.main(["--output", str(output), "--root", str(root)]) == 1
    (row,) = json.loads(output.read_text())["skills"]
    assert row["outcome"] == "fail"
    assert "demo.skill" in row["errors"][0]
