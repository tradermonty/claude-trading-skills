"""The journal is offline: no network, subprocess or dynamic code in the packaged scripts."""

import ast
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
FORBIDDEN = {"socket", "urllib", "http", "requests", "subprocess", "ssl", "ftplib", "smtplib"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__"}


def _imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module.split(".")[0]


def test_no_network_or_subprocess_imports():
    for path in SCRIPTS.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not (set(_imports(tree)) & FORBIDDEN), path.name


def test_no_dynamic_code_execution():
    for path in SCRIPTS.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) in FORBIDDEN_CALLS:
                raise AssertionError(f"{path.name}:{node.lineno}")


def test_scripts_import_only_stdlib_or_journal_modules():
    if not hasattr(sys, "stdlib_module_names"):
        return
    local = {p.stem for p in SCRIPTS.glob("*.py")}
    for path in SCRIPTS.glob("*.py"):
        for name in _imports(ast.parse(path.read_text(encoding="utf-8"))):
            if name in local or name == "__future__":
                continue
            assert name in sys.stdlib_module_names, (path.name, name)
