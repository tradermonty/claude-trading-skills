"""Tests for scripts/check_skill_deps.py (issue #330)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

import check_skill_deps as deps  # noqa: E402

REPO_ROOT = SCRIPTS_DIR.parent


def _make_tmp_root(tmp_path: Path, skill_id: str, files: dict[str, str]) -> Path:
    root = tmp_path / "repo"
    skill_dir = root / "skills" / skill_id
    for rel, text in files.items():
        target = skill_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (root / "skills-index.yaml").write_text(
        f"skills:\n- id: {skill_id}\n  status: production\n", encoding="utf-8"
    )
    return root


def test_requirement_grammar_rejects_url_marker_duplicate(tmp_path: Path) -> None:
    manifest = tmp_path / "requirements.txt"
    manifest.write_text(
        "requests>=2.31.0\n"
        "pkg @ https://example.com/pkg.zip\n"
        "other>=1.0; python_version<'3.9'\n"
        "requests>=2.0\n"
        "bare-optional>=1.0  # optional:\n",
        encoding="utf-8",
    )
    entries, errors = deps.parse_requirements(manifest)
    # Rejected lines (URL, marker, duplicate) never become entries.
    assert set(entries) == {"requests", "bare-optional"}
    assert any("URL" in error for error in errors)
    assert any("markers" in error for error in errors)
    assert any("duplicate" in error for error in errors)
    assert any("needs a reason" in error for error in errors)


def test_requirement_extras_accepted(tmp_path: Path) -> None:
    manifest = tmp_path / "requirements.txt"
    manifest.write_text("somepkg[extra]>=1.0\n", encoding="utf-8")
    entries, errors = deps.parse_requirements(manifest)
    assert not errors
    assert entries["somepkg"].spec == "somepkg[extra]>=1.0"


def test_missing_manifest_fails_closed(tmp_path: Path) -> None:
    root = _make_tmp_root(tmp_path, "demo", {"scripts/run.py": "print('ok')\n"})
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("missing requirements.txt" in e for e in report.errors)


def test_test_only_import_does_not_require_declaration(tmp_path: Path) -> None:
    """Scan root is packaged scripts/: tests/ imports are invisible (B2)."""
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "# stdlib-only\n",
            "scripts/run.py": "import json\nprint(json.dumps({}))\n",
            "scripts/tests/test_run.py": "import requests\ndef test_x(): pass\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert report.ok, report.errors


def test_top_level_import_requires_declaration(tmp_path: Path) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "# stdlib-only\n",
            "scripts/run.py": "import requests\nprint('ok')\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("undeclared" in e and "requests" in e for e in report.errors)


@pytest.mark.parametrize(
    ("skill", "module", "installed", "allowed"),
    [
        ("portfolio-complement-search", "spa_report", True, True),
        ("portfolio-complement-search", "portfolio_analyzer", True, True),
        ("portfolio-complement-search", "spa_report", False, False),
        ("portfolio-complement-search", "spa_unknown", True, False),
        ("other-skill", "spa_report", True, False),
    ],
)
def test_sibling_import_requires_declared_pair_and_installed_module(
    tmp_path: Path, skill: str, module: str, installed: bool, allowed: bool
) -> None:
    root = _make_tmp_root(
        tmp_path,
        skill,
        {"requirements.txt": "# stdlib-only\n", "scripts/run.py": f"import {module}\n"},
    )
    if installed:
        sibling = root / "skills" / "strategy-portfolio-analyzer" / "scripts"
        sibling.mkdir(parents=True)
        (sibling / f"{module}.py").write_text("pass\n", encoding="utf-8")
    report = deps.check_skill(skill, root, {})
    assert report.ok is allowed, report.errors
    if not allowed:
        assert any(f"unmapped third-party import: {module}" in e for e in report.errors)


def test_nested_function_import_is_detected(tmp_path: Path) -> None:
    """Function-level lazy imports (fmp_client.py shape) are detected."""
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "requests>=2.31.0\n",
            "scripts/client.py": ("def fetch():\n    import yfinance as yf\n    return yf\n"),
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("yfinance" in e for e in report.errors)


def test_stale_entry_fails(tmp_path: Path) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "requests>=2.31.0\npandas>=2.0\n",
            "scripts/run.py": "import requests\nprint('ok')\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("stale" in e and "pandas" in e for e in report.errors)


def test_optional_without_fallback_fails(tmp_path: Path) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "requests>=2.31.0  # optional: test reason\n",
            "scripts/run.py": "import requests\nprint('ok')\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("fallback" in e for e in report.errors)


def test_optional_without_absence_test_fails(tmp_path: Path) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "requests>=2.31.0  # optional: test reason\n",
            "scripts/run.py": (
                "try:\n    import requests\n    HAS = True\nexcept ImportError:\n    HAS = False\n"
            ),
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("absence test" in e for e in report.errors)


def test_optional_with_fallback_and_test_passes(tmp_path: Path) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "requests>=2.31.0  # optional: test reason\n",
            "scripts/run.py": (
                "try:\n    import requests\n    HAS = True\nexcept ImportError:\n    HAS = False\n"
            ),
            "scripts/tests/test_run.py": "# absence path for requests\ndef test_x(): pass\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert report.ok, report.errors
    assert report.optional == ["requests"]


def test_unmapped_third_party_import_fails_closed(tmp_path: Path) -> None:
    """Imports outside IMPORT_TO_DIST are errors, never silent passes."""
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "# stdlib-only\n",
            "scripts/run.py": "import sklearn\nprint('ok')\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("unmapped" in e and "sklearn" in e for e in report.errors)


def test_probe_dynamic_import_is_allowlisted() -> None:
    """The golden skill's startup probe warns nowhere (context allowlist)."""
    report = deps.check_skill("macro-regime-detector", REPO_ROOT)
    assert report.ok, report.errors
    assert report.warnings == []


def test_dynamic_import_warns_but_passes(tmp_path: Path) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "# stdlib-only\n",
            "scripts/run.py": "mod = __import__('json')\nprint(mod)\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert report.ok, report.errors
    assert any("dynamic import" in w for w in report.warnings)


def test_vendored_stdlib_has_no_modern_attribute_reference() -> None:
    source = (SCRIPTS_DIR / "check_skill_deps.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert not any(
        isinstance(node, ast.Attribute) and node.attr == "stdlib_module_names"
        for node in ast.walk(tree)
    )
    for module in (
        "zoneinfo",
        "urllib",
        "http",
        "email",
        "importlib",
        "ast",
        "json",
        "subprocess",
        "shlex",
        "webbrowser",
        "msvcrt",
        "fcntl",
        "zoneinfo",
    ):
        assert module in deps.STDLIB_39
    # Guard against transcription drops in the vendored snapshot
    # (267 entries at authoring; private interpreter details omitted).
    assert len(deps.STDLIB_39) >= 267


def test_check_module_has_no_network_surface() -> None:
    """The PR-path check must not import networking/process modules."""
    source = (SCRIPTS_DIR / "check_skill_deps.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint({"subprocess", "socket", "urllib", "requests", "http", "ssl"})


def test_executable_inventory_reuses_ci_matrix() -> None:
    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from ci_test_matrix import executable_test_inventory

        assert set(deps.executable_skill_ids()) == set(executable_test_inventory(REPO_ROOT))
    finally:
        sys.path.remove(str(SCRIPTS_DIR))


def test_pair_trade_statsmodels_bound_preserved() -> None:
    text = (REPO_ROOT / "skills" / "pair-trade-screener" / "requirements.txt").read_text(
        encoding="utf-8"
    )
    assert "statsmodels>=0.14,<0.15" in text


def test_real_tree_theme_detector_optionals_pass() -> None:
    report = deps.check_skill("theme-detector", REPO_ROOT)
    assert report.ok, report.errors
    assert set(report.optional) == {"finvizfinance", "yfinance", "curl-cffi"}


def test_real_tree_all_executable_skills_pass() -> None:
    for skill_id in deps.executable_skill_ids():
        report = deps.check_skill(skill_id, REPO_ROOT)
        assert report.ok, f"{skill_id}: {report.errors}"


def test_smoke_verifies_packaged_manifest(tmp_path: Path) -> None:
    skill_id = "macro-regime-detector"
    assert deps.run_smoke(skill_id, REPO_ROOT) == 0
    assert deps.run_smoke("no-such-skill", REPO_ROOT) == 1


def test_smoke_rejects_unsafe_skill_id() -> None:
    assert deps.run_smoke("../evil", REPO_ROOT) == 1
    assert deps.run_smoke("", REPO_ROOT) == 1


def _skill_root(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "repo"
    skill_dir = root / "skills" / "demo"
    (skill_dir / "scripts").mkdir(parents=True)
    return root, skill_dir


def test_required_integration_declared_but_missing_fails_closed(tmp_path: Path) -> None:
    """skills-index required integration absent from requirements.txt is a hard error."""
    root, skill_dir = _skill_root(tmp_path)
    (skill_dir / "requirements.txt").write_text("# stdlib-only\n", encoding="utf-8")
    (skill_dir / "scripts" / "run.py").write_text("import json\n", encoding="utf-8")
    integrations = {"demo": [("yfinance", "required")]}
    report = deps.check_skill("demo", root, integrations)
    assert not report.ok
    assert any("required integration" in e and "yfinance" in e for e in report.errors)


def test_required_integration_satisfied_passes(tmp_path: Path) -> None:
    """A declared, imported, and listed required integration still passes."""
    root, skill_dir = _skill_root(tmp_path)
    (skill_dir / "requirements.txt").write_text("yfinance>=0.2.30\n", encoding="utf-8")
    (skill_dir / "scripts" / "run.py").write_text(
        "import yfinance\nprint(yfinance)\n", encoding="utf-8"
    )
    integrations = {"demo": [("yfinance", "required")]}
    report = deps.check_skill("demo", root, integrations)
    assert report.ok, report.errors


def test_theme_public_python_marker_is_the_only_allowed_exception(tmp_path):
    from packaging.requirements import Requirement

    folder = tmp_path / "theme-detector"
    folder.mkdir()
    manifest = folder / "requirements.txt"
    spec = 'finvizfinance>=1.5.0; python_version >= "3.10"'
    manifest.write_text(
        spec + "  # optional: Public fallback needs Python3.10; Elite uses requests\n"
    )
    entries, errors = deps.parse_requirements(manifest)
    assert errors == []
    assert set(entries) == {"finvizfinance"}
    marker = Requirement(entries["finvizfinance"].spec).marker
    assert not marker.evaluate({"python_version": "3.9"})
    assert marker.evaluate({"python_version": "3.10"})
    for line in [
        spec,
        spec.replace("3.10", "3.11") + "  # optional: test",
        spec.replace("1.5.0", "1.0.0") + "  # optional: test",
        spec.replace("finvizfinance", "requests") + "  # optional: test",
    ]:
        manifest.write_text(line + "\n")
        assert deps.parse_requirements(manifest)[1]
    other = tmp_path / "requirements.txt"
    other.write_text(spec + "  # optional: test\n")
    assert deps.parse_requirements(other)[1]


def _import_node(tree: ast.AST, name: str) -> ast.Import:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name == name for a in node.names):
            return node
    raise AssertionError(f"no import of {name} in tree")


def test_import_in_try_body_is_fallback(tmp_path: Path) -> None:
    """An import in the guarded body keeps the ImportError fallback flag."""
    tree = ast.parse("try:\n    import yfinance\nexcept ImportError:\n    yfinance = None\n")
    assert deps._in_fallback_try(_import_node(tree, "yfinance"), tree) is True


def test_import_in_except_handler_is_not_fallback(tmp_path: Path) -> None:
    """A fallback import in an except handler is not itself protected (issue #1216)."""
    tree = ast.parse("try:\n    import yfinance\nexcept ImportError:\n    import pandas\n")
    assert deps._in_fallback_try(_import_node(tree, "pandas"), tree) is False


def test_import_in_else_and_finalbody_is_not_fallback(tmp_path: Path) -> None:
    """orelse/finalbody run outside the handler's recovery, so they are not fallbacks."""
    tree = ast.parse(
        "try:\n    import a\nexcept ImportError:\n    import b\nelse:\n    import c\nfinally:\n    import d\n"
    )
    assert deps._in_fallback_try(_import_node(tree, "a"), tree) is True
    assert deps._in_fallback_try(_import_node(tree, "b"), tree) is False
    assert deps._in_fallback_try(_import_node(tree, "c"), tree) is False
    assert deps._in_fallback_try(_import_node(tree, "d"), tree) is False


def test_except_handler_import_does_not_satisfy_fallback(tmp_path: Path) -> None:
    """An optional dependency imported only in an except handler must still fail the check."""
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "pandas>=2.0.0  # optional: analytics fallback\n",
            "scripts/run.py": "try:\n    import yfinance\nexcept ImportError:\n    import pandas\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert not report.ok
    assert any("fallback" in e for e in report.errors)


@pytest.mark.parametrize(
    ("inner", "outer", "expected"),
    [
        ("sys.exit(1)", "pass", False),
        ("pass", "sys.exit(1)", True),
        ("pass", "pass", True),
        ("sys.exit(1)", "sys.exit(1)", False),
    ],
)
def test_nested_import_uses_innermost_handler(
    tmp_path: Path, inner: str, outer: str, expected: bool
) -> None:
    root = _make_tmp_root(
        tmp_path,
        "demo",
        {
            "requirements.txt": "requests>=2.31.0  # optional: HTTP support\n",
            "scripts/run.py": (
                "import sys\n"
                "try:\n"
                "    try:\n"
                "        import requests\n"
                "    except ImportError:\n"
                f"        {inner}\n"
                "except ImportError:\n"
                f"    {outer}\n"
            ),
            "scripts/tests/test_run.py": "# absence path for requests\ndef test_x(): pass\n",
        },
    )
    report = deps.check_skill("demo", root, {})
    assert report.ok is expected, report.errors
    if not expected:
        assert any("no ImportError fallback" in e for e in report.errors)
