"""Offline evaluation_coverage checks for the 20% study scan (#923)."""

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

coverage_spec = importlib.util.spec_from_file_location(
    "study_evaluation_coverage", Path(__file__).resolve().parents[1] / "evaluation_coverage.py"
)
coverage_mod = importlib.util.module_from_spec(coverage_spec)
coverage_spec.loader.exec_module(coverage_mod)


def _bars(closes, symbol="AAA", start_day=1):
    return [
        {
            "symbol": symbol,
            "date": f"2026-01-{start_day + i:02d}",
            "open": c,
            "high": c * 1.05,
            "low": c * 0.95,
            "close": c,
            "volume": 5_000_000,
        }
        for i, c in enumerate(closes)
    ]


FLAT = [10, 10.1, 10.2, 10.1, 10.3, 10.4]
JUMP = [10, 10.1, 10.2, 10.1, 10.3, 13.0]


def _scan(tmp_path, prices_payload, capsys=None, *extra):
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps(prices_payload), encoding="utf-8")
    rc = mod.main(
        [
            "scan",
            "--prices-json",
            str(prices),
            "--as-of",
            "2026-01-06",
            "--lookback-days",
            "5",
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
    report = json.loads(next((tmp_path / "out").glob("stockbee_20pct_events_*.json")).read_text())
    markdown = next((tmp_path / "out").glob("stockbee_20pct_daily_report_*.md")).read_text()
    return rc, report, markdown


def _assert_coverage(report, size, evaluated, reasons, verdict):
    block = report["evaluation_coverage"]
    assert coverage_mod.validate_evaluation_coverage(block) == []
    assert block["universe_size"] == size
    assert block["evaluated"] == evaluated
    assert block["not_evaluated_reasons"] == reasons
    assert block["verdict"] == verdict


def test_all_unusable_symbols_are_not_evaluable_not_zero_candidates(tmp_path, capsys):
    payload = {
        "prices": {
            "EMPTY": [],
            "BAD": [{"date": "not-a-date", "open": 1, "high": 1, "low": 1, "close": 1}],
        }
    }
    rc, report, markdown = _scan(tmp_path, payload)
    assert rc == 0
    _assert_coverage(report, 2, 0, {"invalid_data": 1, "missing_data": 1}, "not_evaluable")
    assert report["events"] == []
    assert "Result undetermined: incomplete evaluation coverage." in markdown
    assert "Evaluation coverage: 0/2 evaluated (not_evaluable)" in capsys.readouterr().out


def test_partial_coverage_reports_reasons_and_undetermined_zero(tmp_path, capsys):
    payload = {"prices": {"AAA": _bars(FLAT), "GONE": []}}
    rc, report, markdown = _scan(tmp_path, payload)
    assert rc == 0
    _assert_coverage(report, 2, 1, {"missing_data": 1}, "partial")
    assert report["events"] == []
    assert "- Evaluation coverage: 1/2 evaluated (partial)" in markdown
    assert "- Not evaluated: missing_data: 1" in markdown
    assert "Result undetermined: incomplete evaluation coverage." in markdown
    assert "Evaluation coverage: 1/2 evaluated (partial)" in capsys.readouterr().out


def test_complete_quiet_day_is_not_undetermined(tmp_path, capsys):
    rc, report, markdown = _scan(tmp_path, {"prices": {"AAA": _bars(FLAT)}})
    assert rc == 0
    _assert_coverage(report, 1, 1, {}, "complete")
    assert report["events"] == []
    assert "Result undetermined" not in markdown
    assert "- Evaluation coverage: 1/1 evaluated (complete)" in markdown
    assert "- Not evaluated:" not in markdown


def test_symbol_without_bar_on_or_before_as_of_is_not_evaluated(tmp_path):
    late = _bars(FLAT, symbol="LATE", start_day=10)
    rc, report, markdown = _scan(tmp_path, {"prices": {"LATE": late}})
    assert rc == 0
    _assert_coverage(report, 1, 0, {"no_completed_price_data": 1}, "not_evaluable")
    assert "Result undetermined: incomplete evaluation coverage." in markdown


def test_event_detected_with_complete_coverage(tmp_path):
    rc, report, markdown = _scan(tmp_path, {"prices": {"AAA": _bars(JUMP)}})
    assert rc == 0
    _assert_coverage(report, 1, 1, {}, "complete")
    assert [event["symbol"] for event in report["events"]] == ["AAA"]
    assert "Result undetermined" not in markdown


class _Response:
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.text = "body"

    def json(self):
        return self._payload


class _Session:
    def __init__(self, universe, histories):
        self.universe = universe
        self.histories = histories
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        if url.endswith("/company-screener"):
            return _Response(self.universe)
        return _Response(self.histories.get((params or {}).get("symbol"), {"Error Message": "x"}))


def test_fmp_all_history_fetches_fail_is_not_evaluable(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(time, "sleep", lambda _: None)
    session = _Session(
        [
            {"symbol": "AAA", "exchangeShortName": "NASDAQ", "price": 10.0},
            {"symbol": "BBB", "exchangeShortName": "NASDAQ", "price": 10.0},
        ],
        {},
    )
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
        ]
    )
    assert rc == 1
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in capsys.readouterr().err
    report = json.loads(next((tmp_path / "out").glob("stockbee_20pct_events_*.json")).read_text())
    _assert_coverage(report, 2, 0, {"provider_error": 2}, "not_evaluable")
    markdown = next((tmp_path / "out").glob("stockbee_20pct_daily_report_*.md")).read_text()
    assert "Result undetermined: incomplete evaluation coverage." in markdown


@pytest.mark.parametrize("wrapper", [None, "prices", "data", "ohlcv"])
def test_malformed_symbol_stays_in_universe(tmp_path, wrapper, capsys):
    symbols = {"AAA": _bars(FLAT), "BAD": {"error": "no data"}, "WRONG": "bad"}
    rc, report, markdown = _scan(tmp_path, {wrapper: symbols} if wrapper else symbols)
    assert rc == 0
    _assert_coverage(report, 3, 1, {"invalid_data": 2}, "partial")
    assert "Result undetermined" in markdown
    output = capsys.readouterr()
    assert "Not evaluated: invalid_data: 2" in output.out
    assert "ZERO_RESULT_REASON" not in output.err


@pytest.mark.parametrize("wrapper", ["prices", "data", "ohlcv"])
def test_empty_wrapper_is_not_a_symbol(tmp_path, wrapper):
    rc, report, _ = _scan(tmp_path, {wrapper: []})
    assert rc == 0
    _assert_coverage(report, 0, 0, {}, "not_evaluable")


def test_explicit_symbols_preserve_fmp_failure_reasons_on_cache_hit(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(time, "sleep", lambda _: None)
    client = mod.FMPClient(api_key="test")  # pragma: allowlist secret
    client.session = _Session([], {"BAD": [{"date": "invalid", "close": 5}], "EMPTY": []})
    monkeypatch.setattr(mod, "FMPClient", lambda **kw: client)
    rc = mod.main(
        [
            "scan",
            "--symbols",
            "BAD",
            "EMPTY",
            "FAILED",
            "BAD",
            "FAILED",
            "--state-file",
            str(tmp_path / "state.jsonl"),
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert rc == 0
    report = json.loads(next(tmp_path.glob("stockbee_20pct_events_*.json")).read_text())
    _assert_coverage(
        report, 3, 0, {"invalid_data": 1, "missing_data": 1, "provider_error": 1}, "not_evaluable"
    )
    output = capsys.readouterr()
    assert "Not evaluated: invalid_data: 1, missing_data: 1, provider_error: 1" in output.out
    assert "ZERO_RESULT_REASON" not in output.err


def test_populated_wrapper_after_empty_wrapper(tmp_path):
    rc, report, _ = _scan(tmp_path, {"prices": [], "data": {"AAA": _bars(FLAT)}})
    assert rc == 0
    _assert_coverage(report, 1, 1, {}, "complete")
