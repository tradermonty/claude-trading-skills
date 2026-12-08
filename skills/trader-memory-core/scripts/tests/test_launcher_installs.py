"""Exercise the actual installable CLI outside a repository (Issue #977)."""

from __future__ import annotations

import builtins
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "skills/trader-memory-core/scripts/trader_memory_cli.py"


def _launcher():
    spec = importlib.util.spec_from_file_location("installed_memory_launcher", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=["plugin", "archive", "archive_under_project", "archive_under_skills"])
def installed(request, tmp_path):
    home = tmp_path / "foreign project"
    home.mkdir()
    if request.param == "plugin":
        skill = home / "portfolio/0.1.0/skills/trader-memory-core"
        shutil.copytree(ROOT / "plugins/portfolio/skills/trader-memory-core", skill)
    else:
        if request.param.startswith("archive_under_"):
            (home / "pyproject.toml").write_text(
                '[project]\nname="unrelated-project"\nversion="1.0.0"\ndependencies=[]\n',
                encoding="utf-8",
            )
        install_root = home / ("skills" if request.param == "archive_under_skills" else "installed")
        with zipfile.ZipFile(ROOT / "skill-packages/trader-memory-core.skill") as archive:
            archive.extractall(install_root)
        skill = install_root / "trader-memory-core"

    # A real, discoverable executable makes accidental uv routing observable.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "uv-called"
    if os.name == "nt":
        uv = bin_dir / "uv.cmd"
        uv.write_text(f'@echo invoked>"{marker}"\n@exit /b 91\n', encoding="utf-8")
    else:
        uv = bin_dir / "uv"
        uv.write_text(
            f"#!{sys.executable}\nfrom pathlib import Path\n"
            f"Path({str(marker)!r}).touch()\nraise SystemExit(91)\n",
            encoding="utf-8",
        )
        uv.chmod(0o755)
    env = {
        key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ
    }
    env["HOME"] = str(home)
    env["PATH"] = str(bin_dir)
    assert shutil.which("uv", path=env["PATH"]) is not None
    return skill / "scripts/trader_memory_cli.py", env, marker


def test_distributed_launcher_runs_store_ingest_review(installed, tmp_path):
    launcher, env, marker = installed
    state = tmp_path / "fictional state"

    def run(*args, expected=0):
        proc = subprocess.run(
            [sys.executable, str(launcher), *map(str, args)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == expected, proc.stderr
        assert not marker.exists(), "An installed skill must not enter an unrelated uv project"
        assert "Traceback" not in proc.stderr
        return proc.stdout

    assert json.loads(run("store", "--state-dir", state, "list")) == []
    manual = tmp_path / "manual.json"
    manual.write_text(
        json.dumps(
            {
                "ticker": "TEST",
                "thesis_statement": "Fictional distribution regression",
                "thesis_type": "growth_momentum",
            }
        ),
        encoding="utf-8",
    )
    assert "Registered" in run(
        "ingest", "--source", "manual", "--input", manual, "--state-dir", state
    )
    assert len(json.loads(run("store", "--state-dir", state, "list"))) == 1
    assert "TEST" in run("review", "--state-dir", state, "summary", "--compact")
    run("store", "--not-a-real-argument", expected=2)


@pytest.mark.parametrize("project", [False, True])
def test_repository_override_preserves_target_and_environment(monkeypatch, tmp_path, project):
    launcher = _launcher()
    root = tmp_path / "explicit repo"
    target = root / "skills/trader-memory-core/scripts/thesis_store.py"
    target.parent.mkdir(parents=True)
    target.touch()
    if project:
        (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    monkeypatch.setenv(launcher.REPO_ENV, str(root))
    monkeypatch.delenv(launcher.RECURSION_GUARD_ENV, raising=False)
    monkeypatch.setattr(launcher.shutil, "which", lambda _: "/fake/uv")
    calls = []
    monkeypatch.setattr(launcher.subprocess, "call", lambda cmd, **kw: calls.append((cmd, kw)) or 7)
    assert launcher.main(["store", "--state-dir", "space path", "list"]) == 7
    command, kwargs = calls[0]
    prefix = ["/fake/uv", "run", "--project", str(root), "python"] if project else [sys.executable]
    assert command == [*prefix, str(target), "--state-dir", "space path", "list"]
    if project:
        assert kwargs["env"][launcher.RECURSION_GUARD_ENV] == "1"


@pytest.mark.parametrize("inner", [False, True])
def test_repository_direct_fallback_forwards_child_contract(monkeypatch, inner):
    launcher = _launcher()
    monkeypatch.delenv(launcher.REPO_ENV, raising=False)
    if inner:
        monkeypatch.setenv(launcher.RECURSION_GUARD_ENV, "1")
        monkeypatch.setattr(launcher.shutil, "which", lambda _: pytest.fail("uv lookup in guard"))
    else:
        monkeypatch.delenv(launcher.RECURSION_GUARD_ENV, raising=False)
        monkeypatch.setattr(launcher.shutil, "which", lambda _: None)
    calls = []
    monkeypatch.setattr(launcher.subprocess, "call", lambda cmd, **kw: calls.append((cmd, kw)) or 9)
    assert launcher.main(["review", "--state-dir", "fictional 日本語", "summary"]) == 9
    command, kwargs = calls[0]
    assert command == [
        sys.executable,
        str(SCRIPT.with_name("thesis_review.py")),
        "--state-dir",
        "fictional 日本語",
        "summary",
    ]
    assert kwargs["env"]["PYTHONIOENCODING"] == "utf-8"


@pytest.mark.parametrize("missing", ["jsonschema", "yaml"])
def test_direct_interpreter_reports_each_required_dependency(monkeypatch, capsys, missing):
    launcher = _launcher()
    monkeypatch.setenv(launcher.RECURSION_GUARD_ENV, "1")
    original_import = builtins.__import__

    def import_without(name, *args, **kwargs):
        if name == missing:
            raise ImportError("fixture-only missing dependency")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without)
    monkeypatch.setattr(launcher.subprocess, "call", lambda *a, **kw: 0)
    assert launcher.main(["store", "list"]) == 3
    err = capsys.readouterr().err
    assert missing in err
    assert "pip install" in err and "PyYAML" in err and "jsonschema" in err
    assert "uv' was not found" not in err
    assert "Traceback" not in err
