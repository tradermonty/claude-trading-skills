"""--fmp-universe ZERO_RESULT_REASON codes (Issue #969): stderr line and exit code per code."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import screen_exhaustion_hammer as mod  # noqa: E402
from test_screen_exhaustion_hammer import _good_bars  # noqa: E402


def _flat_rows(n=130, c=100.0):
    """Valid, fully evidenced history with no hammer: the run reaches a decision (REJECTED)."""
    return [
        {
            "date": (date(2026, 6, 26) - timedelta(days=i)).isoformat(),
            "open": c,
            "high": c + 1,
            "low": c - 1,
            "close": c,
            "volume": 1_000_000,
        }
        for i in range(n)
    ]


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


def _client(universe_rows, histories, last_error=None):
    """A real adapter FMPClient over the stub, so the universe filter is the shipped one."""
    client = mod.FMPClient(api_key="test-key")  # pragma: allowlist secret
    client._client = _Inner(universe_rows, histories, last_error)
    return client


def _argv(monkeypatch, tmp_path, client, extra):
    monkeypatch.setattr(mod, "FMPClient", lambda **kw: client)
    monkeypatch.setattr(sys, "argv", ["prog", *extra, "--output-dir", str(tmp_path)])


def _run_exit(monkeypatch, tmp_path, client, extra=("--fmp-universe",)):
    _argv(monkeypatch, tmp_path, client, extra)
    with pytest.raises(SystemExit) as exc:
        mod.main()
    return exc.value.code


def _run_ok(monkeypatch, tmp_path, client, extra=("--fmp-universe",)):
    _argv(monkeypatch, tmp_path, client, extra)
    mod.main()


def _reason_lines(err):
    return [line for line in err.splitlines() if line.startswith("ZERO_RESULT_REASON=")]


def test_universe_fetch_failed_exits_1(monkeypatch, tmp_path, capsys):
    assert _run_exit(monkeypatch, tmp_path, _client(None, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_universe_http_failure_is_fetch_failed_with_plan_message(monkeypatch, tmp_path, capsys):
    client = _client(None, {}, last_error="HTTP 402: Restricted Endpoint")
    assert _run_exit(monkeypatch, tmp_path, client) == 1
    err = capsys.readouterr().err
    assert "plan does not include" in err
    assert _reason_lines(err) == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_universe_empty_exits_1(monkeypatch, tmp_path, capsys):
    assert _run_exit(monkeypatch, tmp_path, _client([], {})) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=universe_empty"]


def test_universe_missing_symbol_field_exits_1(monkeypatch, tmp_path, capsys):
    rows = [{"ticker": "AAA", "marketCap": 5}, {"symbol": "  "}]
    assert _run_exit(monkeypatch, tmp_path, _client(rows, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == [
        "ZERO_RESULT_REASON=universe_missing_required_field:symbol"
    ]


def test_universe_symbol_rejected_by_normalizer_counts_as_missing(monkeypatch, tmp_path, capsys):
    rows = [{"symbol": "NULL", "marketCap": 1_000_000}]
    assert _run_exit(monkeypatch, tmp_path, _client(rows, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == [
        "ZERO_RESULT_REASON=universe_missing_required_field:symbol"
    ]


def test_universe_all_filtered_exits_1(monkeypatch, tmp_path, capsys):
    rows = [{"symbol": "ETF1", "isEtf": True}, {"symbol": "FUND", "isFund": True}]
    assert _run_exit(monkeypatch, tmp_path, _client(rows, {})) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=universe_all_filtered"]


def test_incomplete_evaluation_exits_1_and_keeps_reports(monkeypatch, tmp_path, capsys):
    client = _client([{"symbol": "AAA"}, {"symbol": "BBB"}], {"AAA": _flat_rows()})
    assert _run_exit(monkeypatch, tmp_path, client) == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    (report,) = tmp_path.glob("stockbee_exhaustion_hammer_*.json")
    assert json.loads(report.read_text())["evaluation_coverage"]["verdict"] == "partial"


def test_quiet_day_complete_evaluation_exits_0(monkeypatch, tmp_path, capsys):
    client = _client([{"symbol": "AAA"}], {"AAA": _flat_rows()})
    _run_ok(monkeypatch, tmp_path, client)
    assert _reason_lines(capsys.readouterr().err) == [
        "ZERO_RESULT_REASON=no_exhaustion_hammer_candidates"  # pragma: allowlist secret
    ]


def test_candidate_found_emits_no_reason_line(monkeypatch, tmp_path, capsys):
    rows = [dict(b, symbol="APP") for b in _good_bars_rows()]
    client = _client([{"symbol": "APP", "marketCap": 135_000_000_000}], {"APP": rows})
    _run_ok(monkeypatch, tmp_path, client, extra=("--fmp-universe", "--market-gate", "allowed"))
    captured = capsys.readouterr()
    assert "Top candidates:" in captured.out
    assert _reason_lines(captured.err) == []


def test_symbols_mode_empty_result_emits_no_reason_line(monkeypatch, tmp_path, capsys):
    client = _client(None, {"AAA": _flat_rows()})
    _run_ok(monkeypatch, tmp_path, client, extra=("--symbols", "AAA"))
    assert _reason_lines(capsys.readouterr().err) == []


def test_prices_json_wins_over_fmp_universe_flag(monkeypatch, tmp_path, capsys):
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"AAA": []}))
    argv = ["prog", "--prices-json", str(prices), "--fmp-universe", "--output-dir", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", argv)
    mod.main()
    assert _reason_lines(capsys.readouterr().err) == []


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert mod._emit_zero_result("something_new") == 1
    assert _reason_lines(capsys.readouterr().err) == ["ZERO_RESULT_REASON=something_new"]


def _good_bars_rows():
    bars = _good_bars()
    return bars if isinstance(bars[0], dict) else [vars(b) for b in bars]
