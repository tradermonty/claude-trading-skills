"""Isolated plugin/archive copies must retain the yfinance ETF volume fix."""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("artifact", ["plugin", "archive"])
def test_installed_theme_volume_multiindex(tmp_path, artifact):
    skill = "theme-detector"
    if artifact == "plugin":
        shutil.copytree(ROOT / "plugins/screeners/skills" / skill, tmp_path / skill)
    else:
        with zipfile.ZipFile(ROOT / "skill-packages" / f"{skill}.skill") as archive:
            archive.extractall(tmp_path)
    code = r"""
import sys
from types import SimpleNamespace
import pandas as pd
sys.path.insert(0, sys.argv[1])
import etf_scanner as screen
frame = pd.DataFrame({'Volume': [100]*40 + [200]*20})
frame.columns = pd.MultiIndex.from_product([frame.columns, ['SPY']], names=['Price','Ticker'])
before = frame.copy(deep=True)
screen.HAS_YFINANCE = True
screen.yf = SimpleNamespace(download=lambda *a, **kw: frame)
scanner = screen.ETFScanner()
result = scanner.batch_etf_volume_ratios(['SPY'])['SPY']
assert result['vol_20d'] == 200
assert abs(result['vol_60d'] - 400/3) < 1e-9
assert abs(result['vol_ratio'] - 1.5) < 1e-9
pd.testing.assert_frame_equal(frame, before)
assert scanner._cache['SPY_6mo_live'] is frame
"""
    env = {key: os.environ[key] for key in ("PATH", "TMPDIR", "SYSTEMROOT") if key in os.environ}
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(tmp_path / skill / "scripts")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
