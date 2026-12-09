"""--fmp-universe ZERO_RESULT_REASON codes (Issue #969): stderr line and exit code per code."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

import screen_momentum_burst as smb  # noqa: E402


def _rows(n=30, c=100.0, **last):
    rows = [
        {
            "date": (date(2026, 3, 30) - timedelta(days=i)).isoformat(),
            "open": c,
            "high": c + 1,
            "low": c - 1,
            "close": c,
            "volume": 1000,
        }
        for i in range(n)
    ]
    rows[0].update(last)
    return rows


class _Inner:
    """Stands in for the generated FMP client: screener rows and per-symbol EOD rows."""

    def __init__(self, universe_rows, histories, last_error=None):
        self.universe_rows = universe_rows
        self.histories = histories
        self._last_error = last_error
        self.api_calls_made = 0
        self.max_api_calls = 100
        self.rate_limit_reached = False

    def fetch_screener_rows(self, params, quiet=False):
        return self.universe_rows

    def fetch_eod_rows(self, symbol, days, pad_days=10, quiet=False):
        return self.histories.get(symbol, [])


def _Client(universe_rows, histories, last_fetch_error=None):  # noqa: N802
    """A real adapter FMPClient over the stub, so the universe filter is the shipped one."""
    client = smb.FMPClient(api_key="test-key")  # pragma: allowlist secret
    client._client = _Inner(universe_rows, histories, last_fetch_error)
    return client


def _run(monkeypatch, tmp_path, client, extra=("--fmp-universe",)):
    monkeypatch.setattr(smb, "FMPClient", lambda **kw: client)
    argv = ["prog", "--as-of", "2026-03-30", *extra, "--output-dir", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc:
        smb.main()
    return exc.value.code


def _run_ok(monkeypatch, tmp_path, client, extra=("--fmp-universe",)):
    monkeypatch.setattr(smb, "FMPClient", lambda **kw: client)
    argv = ["prog", "--as-of", "2026-03-30", *extra, "--output-dir", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", argv)
    smb.main()


def _reason_lines(err):
    return [line for line in err.splitlines() if line.startswith("ZERO_RESULT_REASON=")]


def test_universe_fetch_failed_exits_1(monkeypatch, tmp_path, capsys):
    assert _run(monkeypatch, tmp_path, _Client(None, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_universe_http_failure_is_fetch_failed_with_plan_message(monkeypatch, tmp_path, capsys):
    client = _Client(None, {}, last_fetch_error="HTTP 402: Restricted Endpoint")
    assert _run(monkeypatch, tmp_path, client) == 1
    err = capsys.readouterr().err
    assert "plan does not include" in err
    assert _reason_lines(err) == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_universe_empty_exits_1(monkeypatch, tmp_path, capsys):
    assert _run(monkeypatch, tmp_path, _Client([], {})) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=universe_empty"]


def test_universe_missing_symbol_field_exits_1(monkeypatch, tmp_path, capsys):
    rows = [{"ticker": "AAA", "marketCap": 5}, {"symbol": "  "}]
    assert _run(monkeypatch, tmp_path, _Client(rows, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == [
        "ZERO_RESULT_REASON=universe_missing_required_field:symbol"
    ]


def test_universe_symbol_rejected_by_normalizer_counts_as_missing(monkeypatch, tmp_path, capsys):
    rows = [{"symbol": "NULL", "marketCap": 1_000_000}]
    assert _run(monkeypatch, tmp_path, _Client(rows, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == [
        "ZERO_RESULT_REASON=universe_missing_required_field:symbol"
    ]


def test_universe_all_filtered_exits_1(monkeypatch, tmp_path, capsys):
    rows = [{"symbol": "ETF1", "isEtf": True}, {"symbol": "DEAD", "isActivelyTrading": False}]
    assert _run(monkeypatch, tmp_path, _Client(rows, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=universe_all_filtered"]


def test_incomplete_evaluation_exits_1_and_keeps_reports(monkeypatch, tmp_path, capsys):
    client = _Client([{"symbol": "AAA"}, {"symbol": "BBB"}], {"AAA": _rows()})
    assert _run(monkeypatch, tmp_path, client) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    (report,) = tmp_path.glob("stockbee_momentum_burst_*.json")
    assert json.loads(report.read_text())["evaluation_coverage"]["verdict"] == "partial"


def test_quiet_day_complete_evaluation_exits_0(monkeypatch, tmp_path, capsys):
    client = _Client([{"symbol": "AAA"}], {"AAA": _rows()})
    _run_ok(monkeypatch, tmp_path, client)
    assert _reason_lines(capsys.readouterr().err) == [
        "ZERO_RESULT_REASON=no_momentum_burst_candidates"
    ]


def test_candidate_found_emits_no_reason_line(monkeypatch, tmp_path, capsys):
    breakout = _rows(open=100.0, high=105.0, low=100.0, close=105.0, volume=500_000)
    for row in breakout[1:]:
        row["volume"] = 200_000
    client = _Client([{"symbol": "WIN"}], {"WIN": breakout})
    _run_ok(monkeypatch, tmp_path, client)
    assert _reason_lines(capsys.readouterr().err) == []


def test_symbols_mode_empty_result_emits_no_reason_line(monkeypatch, tmp_path, capsys):
    client = _Client(None, {"AAA": _rows()})
    _run_ok(monkeypatch, tmp_path, client, extra=("--symbols", "AAA"))
    assert _reason_lines(capsys.readouterr().err) == []


def test_prices_json_wins_over_fmp_universe_flag(monkeypatch, tmp_path, capsys):
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"AAA": []}))
    argv = ["prog", "--as-of", "2026-03-30", "--prices-json", str(prices), "--fmp-universe"]
    monkeypatch.setattr(sys, "argv", [*argv, "--output-dir", str(tmp_path)])
    smb.main()
    assert _reason_lines(capsys.readouterr().err) == []


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert smb._emit_zero_result("something_new") == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=something_new"]
