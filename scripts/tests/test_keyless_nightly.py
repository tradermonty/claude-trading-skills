import re
import subprocess
import sys

import pytest
import tomllib
import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from scripts import keyless_nightly as nightly


def test_catalog_paths():
    catalog = yaml.safe_load((nightly.ROOT / "skills-index.yaml").read_text(encoding="utf-8"))
    targets = nightly.selected(catalog["skills"])
    assert {"macro-regime-detector", "theme-detector", "dividend-growth-ranker"} <= set(targets)
    assert "stockbee-20pct-study" not in targets
    project = tomllib.loads((nightly.ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    paths = project["tool"]["pytest"]["ini_options"]["testpaths"]
    for name in targets:
        assert f"skills/{name}/scripts/tests" in paths, name


def test_locked_environment_covers_optional_suite_requirements():
    """A package missing from the lock skips its tests, which fails the nightly run."""
    catalog = yaml.safe_load((nightly.ROOT / "skills-index.yaml").read_text(encoding="utf-8"))
    lock = tomllib.loads((nightly.ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = {package["name"] for package in lock["package"]}
    missing = {}
    for name in nightly.selected(catalog["skills"]):
        path = nightly.ROOT / "skills" / name / "requirements.txt"
        lines = (row.split("#")[0].strip() for row in path.read_text(encoding="utf-8").splitlines())
        needed = {canonicalize_name(Requirement(line).name) for line in lines if line}
        if needed - locked:
            missing[name] = sorted(needed - locked)
    assert not missing


@pytest.mark.parametrize("names", [[], ["../invalid"], ["same", "same"]])
def test_reject_vacuous_or_ambiguous_runs(names):
    with pytest.raises(ValueError):
        nightly.selected(
            [
                {"id": x, "integrations": [{"id": "finviz", "requirement": "optional"}]}
                for x in names
            ]
        )


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("assert True", "pass"),
        ("pytest.skip('no data')", "incomplete"),
        ("assert False", "fail"),
        ("", "fail"),
    ],
)
def test_isolated_suite(tmp_path, monkeypatch, body, expected):
    monkeypatch.setenv("FMP_API_KEY", "fictional")
    monkeypatch.setenv("FINVIZ_API_KEY", "fictional")
    tests = tmp_path / "skills/demo/scripts/tests"
    tests.mkdir(parents=True)
    script = (
        """import os
import pytest
def test_case():
    assert 'FMP_API_KEY' not in os.environ and 'FINVIZ_API_KEY' not in os.environ
    """
        + body
        if body
        else ""
    )
    (tests / "test_demo.py").write_text(script, encoding="utf-8")
    assert nightly.run_suite(tmp_path, "demo")["status"] == expected


def test_manual_pricing_demo_without_provider_keys(tmp_path, monkeypatch):
    script = nightly.ROOT / "skills/options-strategy-advisor/scripts/black_scholes.py"
    monkeypatch.chdir(tmp_path)
    result = subprocess.run(
        [sys.executable, str(script)],
        env={"HOME": str(tmp_path), "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert re.findall(r"^Price: \$(\d+\.\d+)$", result.stdout, re.MULTILINE) == ["3.32", "7.66"]
