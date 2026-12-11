"""#969: ZERO_RESULT_REASON codes and exit codes for runs that end with no result."""

import importlib
import sys

import analyze_downtrends as adt
import pandas as pd
import pytest
from test_generated_transport import Response, Session

KEY = "fictional-key"  # pragma: allowlist secret
STOCKS = [
    {"symbol": "AAA", "sector": "Energy", "marketCap": 5e9},
    {"symbol": "BBB", "sector": "Technology", "marketCap": 3e11},
]


def flat_prices():
    return pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=100, freq="D"),
            "open": [100] * 100,
            "high": [100] * 100,
            "low": [100] * 100,
            "close": [100] * 100,
            "volume": [1000] * 100,
        }
    )


def run_main(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys, "argv", ["analyze_downtrends.py", "--api-key", KEY, "--output-dir", str(tmp_path)]
    )
    adt.main()


def run_with_screener(monkeypatch, tmp_path, payload, status=200):
    module = importlib.import_module(adt.FMPClient.__module__)
    session = Session(Response(payload, status=status))
    monkeypatch.setattr(module.requests, "Session", lambda: session)
    run_main(monkeypatch, tmp_path)


def zero_result_lines(capsys):
    return [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("ZERO_RESULT")]


@pytest.mark.parametrize(
    ("payload", "status", "code"),
    [
        (None, 500, "universe_fetch_failed"),
        ("bad", 200, "universe_fetch_failed"),
        ([], 200, "universe_empty"),
        ([{"sector": "Energy"}], 200, "universe_missing_required_field:symbol"),
        ([{"symbol": " "}], 200, "universe_missing_required_field:symbol"),
    ],
)
def test_universe_codes_exit_1(monkeypatch, tmp_path, capsys, payload, status, code):
    with pytest.raises(SystemExit) as exc:
        run_with_screener(monkeypatch, tmp_path, payload, status)
    assert exc.value.code == 1
    assert zero_result_lines(capsys) == [f"ZERO_RESULT_REASON={code}"]
    assert not list(tmp_path.glob("*.json"))


def test_plan_gated_screener_is_a_fetch_failure(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        run_with_screener(monkeypatch, tmp_path, {"error": "plan"}, status=402)
    assert exc.value.code == 1
    assert zero_result_lines(capsys) == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_all_histories_unusable_is_incomplete_evaluation(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(adt, "fetch_stock_list", lambda key, sector=None, **kw: STOCKS)
    monkeypatch.setattr(adt, "fetch_historical_prices", lambda *a, **k: pd.DataFrame())
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path)
    assert exc.value.code == 1
    assert zero_result_lines(capsys) == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert len(list(tmp_path.glob("*.json"))) == 1  # the report is still written


def test_partial_coverage_without_downtrends_is_incomplete(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(adt, "fetch_stock_list", lambda key, sector=None, **kw: STOCKS)

    def fake_prices(api_key, symbol, *args, **kwargs):
        return flat_prices() if symbol == "BBB" else pd.DataFrame()

    monkeypatch.setattr(adt, "fetch_historical_prices", fake_prices)
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path)
    assert exc.value.code == 1
    assert zero_result_lines(capsys) == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_stopping_failure_with_nothing_evaluated_is_incomplete(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(adt, "fetch_stock_list", lambda key, sector=None, **kw: STOCKS)

    def fake_analyze(*args, on_error=None, **kwargs):
        on_error("HTTP 429 - limit")
        return []

    monkeypatch.setattr(adt, "analyze_symbol", fake_analyze)
    with pytest.raises(SystemExit) as exc:
        run_main(monkeypatch, tmp_path)
    assert exc.value.code == 1
    assert zero_result_lines(capsys) == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_complete_evaluation_without_downtrends_is_a_quiet_result(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(adt, "fetch_stock_list", lambda key, sector=None, **kw: STOCKS)
    monkeypatch.setattr(adt, "fetch_historical_prices", lambda *a, **k: flat_prices())
    run_main(monkeypatch, tmp_path)  # exit 0: no SystemExit
    assert zero_result_lines(capsys) == ["ZERO_RESULT_REASON=no_downtrends_found"]
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_non_empty_run_emits_no_code(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(adt, "fetch_stock_list", lambda key, sector=None, **kw: STOCKS)
    monkeypatch.setattr(
        adt, "analyze_symbol", lambda *a, **k: [{"symbol": "AAA", "duration_days": 4}]
    )
    monkeypatch.setattr(adt, "compute_statistics", lambda d: {})
    monkeypatch.setattr(adt, "group_statistics", lambda d, k: {})
    monkeypatch.setattr(adt, "generate_markdown_report", lambda r, p: p.write_text("x"))
    run_main(monkeypatch, tmp_path)
    assert zero_result_lines(capsys) == []


def test_unknown_reason_falls_back_to_exit_1(capsys):
    assert adt._emit_zero_result("something_new") == 1
    assert zero_result_lines(capsys) == ["ZERO_RESULT_REASON=something_new"]
