"""scan --fmp-universe ZERO_RESULT_REASON codes (Issue #969): stderr line and exit code."""

import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "run_20pct_study.py"
spec = importlib.util.spec_from_file_location("run_20pct_study", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class _Response:
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.text = "body"

    def json(self):
        return self._payload


class _Session:
    """Routes the screener call and per-symbol EOD calls; a non-list body is a failure."""

    def __init__(self, universe, histories):
        self.universe = universe
        self.histories = histories
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        if url.endswith("/company-screener"):
            return _Response(self.universe)
        return _Response(self.histories.get((params or {}).get("symbol"), {"Error Message": "x"}))


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda _: None)


def _bars(closes, symbol="AAA"):
    return [
        {
            "symbol": symbol,
            "date": f"2026-01-{i:02d}",
            "open": c,
            "high": c * 1.05,
            "low": c * 0.95,
            "close": c,
            "volume": 5_000_000,
        }
        for i, c in enumerate(closes, start=1)
    ]


FLAT = [10, 10.1, 10.2, 10.1, 10.3, 10.4]
JUMP = [10, 10.1, 10.2, 10.1, 10.3, 13.0]
FAILED = {"Error Message": "boom"}


def _scan(monkeypatch, tmp_path, universe, histories, capsys, *extra):
    session = _Session(universe, histories)
    real = mod.FMPClient

    def factory(**kw):
        client = real(**kw)
        client.session = session
        return client

    monkeypatch.setattr(mod, "FMPClient", factory)
    rc = mod.main(
        [
            "scan",
            "--fmp-universe",
            "--api-key",
            "test",  # pragma: allowlist secret
            "--as-of",
            "2026-01-06",
            "--min-price",
            "1",
            "--min-dollar-volume",
            "0",
            "--state-file",
            str(tmp_path / "state.jsonl"),
            "--output-dir",
            str(tmp_path / "out"),
            *extra,
        ]
    )
    return rc, [
        line
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("ZERO_RESULT_REASON=")
    ]


def _row(symbol="AAA", **kw):
    return {"symbol": symbol, "exchangeShortName": "NASDAQ", "price": 10.0, **kw}


def test_universe_fetch_failed_exits_1(monkeypatch, tmp_path, capsys):
    rc, lines = _scan(monkeypatch, tmp_path, FAILED, {}, capsys)
    assert (rc, lines) == (1, ["ZERO_RESULT_REASON=universe_fetch_failed"])
    assert list((tmp_path / "out").glob("stockbee_20pct_events_*.json"))


def test_universe_empty_exits_1(monkeypatch, tmp_path, capsys):
    rc, lines = _scan(monkeypatch, tmp_path, [], {}, capsys)
    assert (rc, lines) == (1, ["ZERO_RESULT_REASON=universe_empty"])


def test_universe_missing_symbol_exits_1(monkeypatch, tmp_path, capsys):
    rows = [{"ticker": "AAA", "price": 10.0}, {"symbol": " ", "price": 10.0}]
    rc, lines = _scan(monkeypatch, tmp_path, rows, {}, capsys)
    assert (rc, lines) == (1, ["ZERO_RESULT_REASON=universe_missing_required_field:symbol"])


def test_universe_missing_price_exits_1(monkeypatch, tmp_path, capsys):
    rows = [{"symbol": "AAA", "exchangeShortName": "NASDAQ"}, {"symbol": "BBB", "price": None}]
    rc, lines = _scan(monkeypatch, tmp_path, rows, {}, capsys)
    assert (rc, lines) == (1, ["ZERO_RESULT_REASON=universe_missing_required_field:price"])


def test_universe_all_filtered_exits_1(monkeypatch, tmp_path, capsys):
    rows = [_row("ETF1", isEtf=True), _row("OTC1", exchangeShortName="OTC")]
    rc, lines = _scan(monkeypatch, tmp_path, rows, {}, capsys)
    assert (rc, lines) == (1, ["ZERO_RESULT_REASON=universe_all_filtered"])


def test_history_failure_makes_run_incomplete(monkeypatch, tmp_path, capsys):
    histories = {"AAA": _bars(FLAT, "AAA"), "BBB": FAILED}
    rc, lines = _scan(monkeypatch, tmp_path, [_row("AAA"), _row("BBB")], histories, capsys)
    assert (rc, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


def test_quiet_day_complete_evaluation_exits_0(monkeypatch, tmp_path, capsys):
    histories = {"AAA": _bars(FLAT, "AAA")}
    rc, lines = _scan(monkeypatch, tmp_path, [_row("AAA")], histories, capsys)
    assert (rc, lines) == (0, ["ZERO_RESULT_REASON=no_20pct_events"])


def test_event_found_emits_no_reason_line_and_no_diagnostics_in_metadata(
    monkeypatch, tmp_path, capsys
):
    histories = {"AAA": _bars(JUMP, "AAA")}
    rc, lines = _scan(monkeypatch, tmp_path, [_row("AAA")], histories, capsys)
    assert (rc, lines) == (0, [])
    (report,) = (tmp_path / "out").glob("stockbee_20pct_events_*.json")
    data_source = json.loads(report.read_text())["metadata"]["data_source"]
    assert mod.ZERO_RESULT_DIAGNOSTICS_KEY not in data_source
    assert [e["symbol"] for e in json.loads(report.read_text())["events"]] == ["AAA"]


def test_prices_json_empty_result_emits_no_reason_line(tmp_path, capsys):
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"prices": {"AAA": _bars(FLAT, "AAA")}}), encoding="utf-8")
    rc = mod.main(
        [
            "scan",
            "--prices-json",
            str(prices),
            "--as-of",
            "2026-01-06",
            "--min-price",
            "1",
            "--min-dollar-volume",
            "0",
            "--state-file",
            str(tmp_path / "state.jsonl"),
            "--output-dir",
            str(tmp_path / "out"),
        ]
    )
    assert rc == 0
    assert "ZERO_RESULT_REASON" not in capsys.readouterr().err


def test_prices_json_wins_over_fmp_universe_flag(tmp_path, capsys):
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"prices": {"AAA": _bars(FLAT, "AAA")}}), encoding="utf-8")
    argv = ["scan", "--prices-json", str(prices), "--fmp-universe", "--as-of", "2026-01-06"]
    argv += ["--min-price", "1", "--min-dollar-volume", "0"]
    argv += ["--state-file", str(tmp_path / "s.jsonl"), "--output-dir", str(tmp_path / "o")]
    assert mod.main(argv) == 0
    assert "ZERO_RESULT_REASON" not in capsys.readouterr().err


def test_update_outcomes_fmp_universe_output_has_no_private_diagnostics(
    monkeypatch, tmp_path, capsys
):
    state = tmp_path / "state.jsonl"
    record = {"symbol": "AAA", "event_date": "2026-01-04", "direction": "UP"}
    state.write_text(json.dumps(record) + "\n", encoding="utf-8")
    session = _Session([_row("AAA")], {"AAA": _bars(FLAT, "AAA")})
    real = mod.FMPClient

    def factory(**kw):
        client = real(**kw)
        client.session = session
        return client

    monkeypatch.setattr(mod, "FMPClient", factory)
    rc = mod.main(
        ["update-outcomes", "--fmp-universe", "--api-key", "test"]  # pragma: allowlist secret
        + ["--horizons", "1", "--state-file", str(state), "--output-dir", str(tmp_path / "o")]
    )
    assert rc == 0
    (report,) = (tmp_path / "o").glob("stockbee_20pct_outcome_update_*.json")
    data_source = json.loads(report.read_text())["metadata"]["data_source"]
    assert mod.ZERO_RESULT_DIAGNOSTICS_KEY not in data_source
    assert "ZERO_RESULT_REASON" not in capsys.readouterr().err


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert mod._emit_zero_result("something_new") == 1
    assert "ZERO_RESULT_REASON=something_new" in capsys.readouterr().err
