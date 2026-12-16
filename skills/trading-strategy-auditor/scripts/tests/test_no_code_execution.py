"""Submissions are data: the auditor never runs, imports or installs anything from them."""

import ast
import os
import socket
import subprocess
import sys
from pathlib import Path

import fixture_builder as fb

SCRIPTS = Path(__file__).resolve().parents[1]
FORBIDDEN_IMPORTS = {
    "subprocess",
    "socket",
    "urllib",
    "http",
    "requests",
    "importlib",
    "pickle",
    "marshal",
    "ctypes",
    "runpy",
    "shlex",
    "pty",
    "multiprocessing",
    "ftplib",
    "smtplib",
    "yaml",
}
FORBIDDEN_NAME_CALLS = {"eval", "exec", "compile", "__import__"}
FORBIDDEN_ATTR_CALLS = {"system", "popen", "Popen", "spawn", "run", "check_output"}


def test_scripts_have_no_dangerous_imports():
    problems = []
    for path in sorted(SCRIPTS.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "").split(".")[0]]
            else:
                names = []
            problems += [f"{path.name}: import {n}" for n in names if n in FORBIDDEN_IMPORTS]
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name) and fn.id in FORBIDDEN_NAME_CALLS:
                    problems.append(f"{path.name}:{node.lineno} call {fn.id}")
                if isinstance(fn, ast.Attribute) and fn.attr in FORBIDDEN_ATTR_CALLS:
                    problems.append(f"{path.name}:{node.lineno} call {fn.attr}")
    assert problems == []


def test_audit_never_spawns_or_imports(tmp_path, monkeypatch):
    case = fb.standard_case(tmp_path / "c")
    marker = tmp_path / "c" / "pwned.marker"
    evil = f"import os\nopen({str(marker)!r}, 'w').write('x')\nos.system('echo pwned')\n"
    case.add_file("evil", "code_snapshot", "evil_module.py", evil)
    case.add_file("req", "environment_record", "requirements.txt", "evil-package==1.0\n")
    case.add_file("mk", "other", "Makefile", "all:\n\techo pwned\n")
    case.add_file("pyp", "other", "setup.py", evil)

    def boom(*_a, **_k):
        raise AssertionError("process or network access attempted")

    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(os, "system", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    before = set(sys.modules)
    code, report, _out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    assert not marker.exists()
    assert "evil_module" not in set(sys.modules) - before
    by_id = {a["id"]: a for a in report["artifacts"]}
    for aid in ("evil", "req", "mk", "pyp"):
        assert by_id[aid]["status"] == "hash_checked_unprocessed"
