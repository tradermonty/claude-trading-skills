"""Static rules: float sums, Python 3.9 syntax, no network, no literal user paths.

Acceptance mapping (PR 1, deterministic offline stdlib-only skill):

| Rule | Test |
|---|---|
| no builtin sum on floats | test_no_builtin_sum_on_floats |
| Python 3.9 compatible syntax | test_py39_syntax |
| no network or process imports | test_no_network_or_process_imports |
| no literal user-home paths in shipped files | test_no_literal_user_paths |
| stdlib-only requirements | test_requirements_is_stdlib_sentinel |
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL = SCRIPTS.parent
MODULES = sorted(p for p in SCRIPTS.glob("*.py"))
TESTS = sorted(Path(__file__).resolve().parent.glob("*.py"))
FORBIDDEN_IMPORTS = {
    "socket",
    "urllib",
    "http",
    "subprocess",
    "requests",
    "ssl",
    "ftplib",
    "smtplib",
}


def test_modules_exist():
    names = {p.name for p in MODULES}
    assert {"portfolio_analyzer.py", "spa_engine.py", "spa_manifest.py"} <= names


def test_no_builtin_sum_on_floats():
    bad = []
    for path in MODULES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        lines = path.read_text(encoding="utf-8").splitlines()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "sum"
            ):
                if "# int-sum" not in lines[node.lineno - 1]:
                    bad.append(f"{path.name}:{node.lineno}")
    assert bad == []


def test_py39_syntax():
    for path in MODULES + TESTS:
        ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))


def test_no_network_or_process_imports():
    bad = []
    for path in MODULES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            bad += [(path.name, n) for n in names if n in FORBIDDEN_IMPORTS]
    assert bad == []


def test_no_literal_user_paths():
    sep = chr(47)
    pattern = re.compile(sep + "(?:" + "Us" + "ers|ho" + "me)" + sep + r"[A-Za-z0-9_.-]+" + sep)
    hits = []
    for path in SKILL.rglob("*"):
        if not path.is_file() or "tests" in path.parts or path.suffix in {".csv", ".pyc"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if pattern.search(text):
            hits.append(str(path.relative_to(SKILL)))
    assert hits == []


def test_requirements_is_stdlib_sentinel():
    text = (SKILL / "requirements.txt").read_text(encoding="utf-8")
    assert text.startswith("# stdlib-only")


def test_scripts_never_use_random_or_wall_clock_in_engine():
    for name in ("spa_engine.py", "spa_metrics.py", "spa_risk.py", "spa_redundancy.py"):
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        assert (
            "import random" not in text and "datetime.now" not in text and "time.time" not in text
        )
