"""Installed CANSLIM copies must retain the N/A evidence fix."""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from test_canslim_coverage import strong_stock

ROOT = Path(__file__).resolve().parents[4]


@pytest.mark.parametrize("distribution", ["plugin", "archive"])
def test_isolated_distribution_keeps_measured_breakout_and_unknown_revenue(tmp_path, distribution):
    install = tmp_path / "install"
    if distribution == "plugin":
        skill = install / "canslim-screener"
        shutil.copytree(ROOT / "plugins/screeners/skills/canslim-screener", skill)
    else:
        with zipfile.ZipFile(ROOT / "skill-packages/canslim-screener.skill") as archive:
            archive.extractall(install)
        skill = install / "canslim-screener"
    fixture = strong_stock("TEST")
    fixture["quote"][0].pop("avgVolume")
    fixture["quote"][0].update(price=110, yearHigh=110, volume=2_000_000)
    for row in fixture["prices_90"]["historical"]:
        row["volume"] = 900_000
    fixture["prices_90"]["historical"][0]["volume"] = 9e9
    for row in fixture["annual"]:
        row.pop("revenue")
    fixture_path = tmp_path / "fixture.json"
    fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
    code = """
import json
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import screen_canslim
from calculators import institutional_calculator
institutional_calculator.FINVIZ_AVAILABLE = False
f = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
client = SimpleNamespace(
    get_profile=lambda *a: f['profile'],
    get_quote=lambda *a: f['quote'],
    get_income_statement=lambda *a, period, **kw: f['quarterly' if period == 'quarter' else 'annual'],
    get_historical_prices=lambda *a, days: f['prices_90' if days == 90 else 'prices_365'],
    get_institutional_holders=lambda *a: f['institutional'],
)
row = screen_canslim.analyze_stock('TEST', client, {'score': 80},
                                 rs_benchmark_historical=f['prices_365'])
assert row is not None
assert row['n_component']['score'] == 100
assert row['n_component']['breakout_detected'] is True
assert row['a_component']['score'] == 100
assert row['a_component']['revenue_cagr_3yr'] is None
assert row['evaluation_unavailable'] == {'A': 'missing_data'}
json.dumps(row, allow_nan=False)
"""
    # The subprocess needs only installed libraries, never provider credentials.
    env = {
        key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TMP", "TEMP") if key in os.environ
    }
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(skill / "scripts"), str(fixture_path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("calculator", ["new_highs_calculator.py", "growth_calculator.py"])
def test_calculator_demo_remains_runnable_in_isolation(tmp_path, calculator):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "skills/canslim-screener/scripts/calculators" / calculator),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
