"""Issue #1000 must work without source-tree imports in both installable forms."""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("skill", ["value-dividend-screener", "dividend-growth-pullback-screener"])
@pytest.mark.parametrize("artifact", ["plugin", "archive"])
def test_installed_missing_evidence(tmp_path, skill, artifact):
    if artifact == "plugin":
        shutil.copytree(ROOT / "plugins/screeners/skills" / skill, tmp_path / skill)
    else:
        with zipfile.ZipFile(ROOT / "skill-packages" / f"{skill}.skill") as archive:
            archive.extractall(tmp_path)
    code = r"""
import sys
from datetime import date, timedelta
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
value = sys.argv[2] == 'value-dividend-screener'
if value:
    import screen_dividend_stocks as screen
else:
    import screen_dividend_growth_rsi as screen
stock = {'symbol': 'AAA', 'price': 20, 'sector': 'Utilities'}
history = {'historical': [
    {'date': (date.today()-timedelta(days=30+91*n)).isoformat(),
     'dividend': 0.6*(1.3**(-n/4))} for n in range(24)]}
income = [{'revenue': 130-i*10, 'eps': 4-i/4} for i in range(4)]
healthy = [{'totalStockholdersEquity': 100, 'totalDebt': 10}]
client = SimpleNamespace(
    rate_limit_reached=False, _last_error=None,
    screen_stocks=lambda **kw: [dict(stock)],
    get_income_statement=lambda *a, **kw: income,
    get_balance_sheet=lambda *a, **kw: healthy,
    get_cash_flow=lambda *a, **kw: [],
    get_key_metrics=lambda *a, **kw: [],
    get_dividend_history=lambda *a, **kw: history,
    get_historical_prices=lambda *a, **kw: [{'close': 100-i} for i in range(30)],
)
original = screen.FMPClient
screen.FMPClient = lambda _: client
screen.RSICalculator.calculate_rsi = staticmethod(lambda *a, **kw: 20)
run = screen.screen_value_dividend_stocks if value else screen.screen_dividend_growth_pullbacks
assert len(run('offline-fixture')) == 1
client.get_dividend_history = lambda *a, **kw: {'historical': [{'date':'2025-01-01','dividend':None}]}
stats = {}
assert run('offline-fixture', stats=stats) == []
assert stats['zero_result_reason'] == 'incomplete_evaluation'
client.get_dividend_history = lambda *a, **kw: history
if value:
    client.get_income_statement = lambda *a, **kw: [{} for _ in range(4)]
else:
    client.get_balance_sheet = lambda *a, **kw: [{'totalStockholdersEquity':100}]
stats = {}
assert run('offline-fixture', stats=stats) == []
assert stats['zero_result_reason'] == 'incomplete_evaluation'
if value:
    gate = original('offline-fixture')
    gate._get = lambda *a, **kw: [dict(stock, lastAnnualDividend=None), dict(stock, symbol='BBB', lastAnnualDividend=0)]
    assert gate.screen_stocks(3, 20, 2) == []
    assert gate.screen_incomplete
"""
    # Inherited provider credentials must never reach child-process diagnostics.
    env = {key: os.environ[key] for key in ("PATH", "TMPDIR", "SYSTEMROOT") if key in os.environ}
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(tmp_path / skill / "scripts"), skill],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
