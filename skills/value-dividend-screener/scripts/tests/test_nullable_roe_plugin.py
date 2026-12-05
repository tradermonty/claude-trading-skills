"""The installable marketplace copy must carry the nullable-ROE fix too."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from test_clients_and_pipeline import (
    _dividend_history,
    _falling_prices,
    _good_candidate,
    _income,
)


def test_isolated_marketplace_screener_keeps_null_roe_candidate(tmp_path):
    root = Path(__file__).resolve().parents[4]
    copied = tmp_path / "value-dividend-screener"
    shutil.copytree(root / "plugins/screeners/skills/value-dividend-screener", copied)
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps(
            {
                "stocks": [_good_candidate(s, sector="Utilities") for s in ("GOOD", "ALSO")],
                "income": _income(),
                "dividends": _dividend_history(),
                "prices": _falling_prices(),
            }
        ),
        encoding="utf-8",
    )
    code = """
import json
from pathlib import Path
import sys
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import screen_dividend_stocks as screen
data = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
client = SimpleNamespace(
    rate_limit_reached=False, _last_error=None,
    screen_stocks=lambda **kw: data['stocks'],
    get_income_statement=lambda *a, **kw: data['income'],
    get_balance_sheet=lambda *a, **kw: [],
    get_cash_flow=lambda *a, **kw: [],
    get_key_metrics=lambda symbol, **kw: [{'roe': None if symbol == 'GOOD' else 0.15}],
    get_dividend_history=lambda *a, **kw: data['dividends'],
    get_historical_prices=lambda *a, **kw: data['prices'],
)
screen.FMPClient = lambda _: client
rows = screen.screen_value_dividend_stocks('offline-fixture')
assert {r['symbol']: r['roe'] for r in rows} == {'GOOD': None, 'ALSO': 15.0}
json.dumps(rows, allow_nan=False)
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(copied / "scripts"), str(fixture)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
