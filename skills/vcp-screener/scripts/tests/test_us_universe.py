"""--universe-us: US-listed common stocks (NYSE, NASDAQ, AMEX incl. ADRs) from the FMP company screener."""

import json
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
import screen_vcp
from us_universe import US_SCREENER_PARAMS, fetch_us_universe, select_us_universe


def _row(symbol, exchange="NASDAQ", price=50.0, volume=1_000_000, **kw):
    row = {
        "symbol": symbol,
        "companyName": f"{symbol} Inc",
        "sector": "Technology",
        "exchangeShortName": exchange,
        "price": price,
        "volume": volume,
        "isEtf": False,
        "isFund": False,
        "isActivelyTrading": True,
        "country": "US",
    }
    row.update(kw)
    return row


def test_screener_params_match_the_agreed_universe():
    assert US_SCREENER_PARAMS["exchange"] == "NASDAQ,NYSE,AMEX"
    assert US_SCREENER_PARAMS["isEtf"] == "false"
    assert US_SCREENER_PARAMS["isFund"] == "false"
    assert US_SCREENER_PARAMS["priceMoreThan"] == "10"
    assert US_SCREENER_PARAMS["volumeMoreThan"] == "200000"
    assert "country" not in US_SCREENER_PARAMS  # ADRs are included


def test_select_keeps_common_stocks_and_adrs_and_drops_the_rest():
    rows = [
        _row("AAA"),
        _row("ADR", exchange="NYSE", country="GB"),
        _row("AMX", exchange="AMEX"),
        _row("ETF1", isEtf=True),
        _row("FND", isFund=True),
        _row("OTC", exchange="OTC"),
        _row("CHEAP", price=9.99),
        _row("THIN", volume=150_000),
        _row("DEAD", isActivelyTrading=False),
        _row("", exchange="NYSE"),
        _row("AAA"),  # duplicate
        "not a dict",
    ]
    out = select_us_universe(rows)
    assert [r["symbol"] for r in out] == ["AAA", "ADR", "AMX"]
    assert out[0] == {"symbol": "AAA", "name": "AAA Inc", "sector": "Technology"}


def test_select_falls_back_to_exchange_field_and_unknown_sector():
    row = _row("BBB", sector=None)
    del row["exchangeShortName"]
    row["exchange"] = "NYSE"
    assert select_us_universe([row]) == [{"symbol": "BBB", "name": "BBB Inc", "sector": "Unknown"}]


def test_fetch_returns_none_on_failure_or_bad_shape():
    calls = []

    def get(url, params):
        calls.append((url, params))
        return None

    assert fetch_us_universe(SimpleNamespace(_rate_limited_get=get)) is None
    assert calls[0][0].endswith("/stable/company-screener")
    assert "apikey" not in calls[0][1]
    assert fetch_us_universe(SimpleNamespace(_rate_limited_get=lambda u, p: {"x": 1})) is None
    assert fetch_us_universe(SimpleNamespace(_rate_limited_get=lambda u, p: [_row("A")])) == [
        _row("A")
    ]


def _client(rows, quotes, requested):
    def batch(symbols):
        requested.extend(symbols)
        return {s: quotes[s] for s in symbols if quotes.get(s)}

    return SimpleNamespace(
        _rate_limited_get=lambda url, params: rows,
        get_batch_quotes=batch,
        get_historical_prices=lambda symbol, days: {"historical": []},
        get_sp500_constituents=lambda: pytest.fail("S&P 500 list must not be fetched"),
        get_api_stats=lambda: {"api_calls_made": 0, "cache_entries": 0},
        coverage_failures={},
    )


def test_main_universe_us_screens_the_selected_symbols(monkeypatch, tmp_path):
    rows = [_row("AAA"), _row("ADR", exchange="NYSE", country="IL"), _row("ETF1", isEtf=True)]
    requested = []
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kw: _client(rows, {}, requested))
    monkeypatch.setattr(
        sys, "argv", ["screen_vcp.py", "--universe-us", "--output-dir", str(tmp_path)]
    )
    with pytest.raises(SystemExit) as exc:  # no quotes came back: reports written, exit 1
        screen_vcp.main()
    assert exc.value.code == 1
    report = json.loads(next(tmp_path.glob("vcp_screener_*.json")).read_text())
    assert requested == ["AAA", "ADR"]
    assert report["metadata"]["universe_description"] == "US listed (2 stocks)"
    assert report["metadata"]["funnel"]["universe"] == 2
    assert report["evaluation_coverage"]["universe_size"] == 2


def test_main_universe_us_exits_with_message_when_list_unavailable(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kw: _client(None, {}, []))
    monkeypatch.setattr(
        sys, "argv", ["screen_vcp.py", "--universe-us", "--output-dir", str(tmp_path)]
    )
    with pytest.raises(SystemExit) as exc:
        screen_vcp.main()
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "company-screener" in err
    assert "apikey" not in err.lower()


def test_universe_us_and_custom_universe_are_exclusive(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys,
        "argv",
        ["screen_vcp.py", "--universe-us", "--universe", "AAA", "--output-dir", str(tmp_path)],
    )
    with pytest.raises(SystemExit) as exc:
        screen_vcp.main()
    assert exc.value.code == 2


def test_main_universe_us_analyzes_every_prefilter_pass(monkeypatch, tmp_path):
    rows = [_row("AAA"), _row("BBB"), _row("CCC")]
    quote = {"price": 126, "yearHigh": 140, "yearLow": 70, "avgVolume": 1000000}
    fetched = []
    client = _client(rows, {s: dict(quote) for s in ("AAA", "BBB", "CCC")}, [])

    def history(symbol, days):
        fetched.append(symbol)
        return {"historical": []}

    client.get_historical_prices = history
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kw: client)
    argv = [
        "screen_vcp.py",
        "--universe-us",
        "--max-candidates",
        "1",
        "--output-dir",
        str(tmp_path),
    ]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc:  # every history came back empty: exit 1
        screen_vcp.main()
    assert exc.value.code == 1
    assert sorted(s for s in fetched if s != "SPY") == ["AAA", "BBB", "CCC"]


# --- ZERO_RESULT_REASON codes (Issue #969) -------------------------------------------------

_GOOD_QUOTE = {"price": 126, "yearHigh": 140, "yearLow": 70, "avgVolume": 1000000}


def _flat_history(n=260):
    """Valid, flat OHLCV bars (newest first): passes data checks, fails the Trend Template."""
    return [
        {
            "date": (date(2026, 12, 1) - timedelta(days=i)).isoformat(),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "adjClose": 100.0,
            "volume": 1_000_000,
        }
        for i in range(n)
    ]


def _run(monkeypatch, tmp_path, capsys, client):
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kw: client)
    monkeypatch.setattr(
        sys, "argv", ["screen_vcp.py", "--universe-us", "--output-dir", str(tmp_path)]
    )
    code = 0
    try:
        screen_vcp.main()
    except SystemExit as exc:
        code = exc.code or 0
    err = capsys.readouterr().err
    return code, [ln for ln in err.splitlines() if ln.startswith("ZERO_RESULT_REASON=")]


@pytest.mark.parametrize(
    "rows, reason",
    [
        (None, "universe_fetch_failed"),
        ([], "universe_empty"),
        ([{"foo": 1}], "universe_missing_required_field:symbol"),
        (
            [{"symbol": "A", "price": 50, "volume": 900000}],
            "universe_missing_required_field:exchange",
        ),
        (
            [{"symbol": "A", "exchangeShortName": "NYSE", "price": None, "volume": 900000}],
            "universe_missing_required_field:price",
        ),
        (
            [{"symbol": "A", "exchangeShortName": "NYSE", "price": 50, "volume": "n/a"}],
            "universe_missing_required_field:volume",
        ),
        ([_row("ETF1", isEtf=True), _row("LOW", price=5.0)], "universe_all_filtered"),
    ],
)
def test_empty_universe_reason_codes(monkeypatch, tmp_path, capsys, rows, reason):
    code, lines = _run(monkeypatch, tmp_path, capsys, _client(rows, {}, []))
    assert lines == [f"ZERO_RESULT_REASON={reason}"]
    assert code == 1
    assert not list(tmp_path.glob("vcp_screener_*.json"))


def test_no_quotes_returned_exits_1_after_writing_reports(monkeypatch, tmp_path, capsys):
    code, lines = _run(monkeypatch, tmp_path, capsys, _client([_row("AAA")], {}, []))
    assert lines == ["ZERO_RESULT_REASON=no_quotes_returned"]
    assert code == 1
    assert list(tmp_path.glob("vcp_screener_*.json"))


def test_quotes_unusable_exits_1(monkeypatch, tmp_path, capsys):
    client = _client([_row("AAA")], {"AAA": {"price": None}}, [])
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert code == 1


def test_all_rejected_by_prefilter_is_a_quiet_day(monkeypatch, tmp_path, capsys):
    quote = dict(_GOOD_QUOTE, yearHigh=400)  # more than 30% below the 52-week high
    code, lines = _run(monkeypatch, tmp_path, capsys, _client([_row("AAA")], {"AAA": quote}, []))
    assert lines == ["ZERO_RESULT_REASON=all_rejected_by_prefilter"]
    assert code == 0
    assert list(tmp_path.glob("vcp_screener_*.json"))


def test_no_histories_returned_exits_1(monkeypatch, tmp_path, capsys):
    client = _client([_row("AAA")], {"AAA": dict(_GOOD_QUOTE)}, [])
    client.get_historical_prices = lambda symbol, days: (
        {"historical": _flat_history()} if symbol == "SPY" else {"historical": []}
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert code == 1


def test_benchmark_unavailable_exits_1(monkeypatch, tmp_path, capsys):
    client = _client([_row("AAA")], {"AAA": dict(_GOOD_QUOTE)}, [])
    client.get_historical_prices = lambda symbol, days: (
        {"historical": []} if symbol == "SPY" else {"historical": _flat_history()}
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert code == 1


def test_no_vcp_candidates_is_a_quiet_day_and_still_writes_reports(monkeypatch, tmp_path, capsys):
    client = _client([_row("AAA")], {"AAA": dict(_GOOD_QUOTE)}, [])
    client.get_historical_prices = lambda symbol, days: {"historical": _flat_history()}
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=no_vcp_candidates"]
    assert code == 0
    assert list(tmp_path.glob("vcp_screener_*.json"))
    assert list(tmp_path.glob("vcp_screener_*.md"))


def test_other_universe_modes_emit_no_reason_line(monkeypatch, tmp_path, capsys):
    client = _client([], {}, [])
    client.get_sp500_constituents = lambda: [{"symbol": "AAA", "name": "AAA", "sector": "Tech"}]
    client.get_batch_quotes = lambda symbols: {}
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kw: client)
    monkeypatch.setattr(sys, "argv", ["screen_vcp.py", "--output-dir", str(tmp_path)])
    screen_vcp.main()
    assert "ZERO_RESULT_REASON" not in capsys.readouterr().err


def _bars_with_null_latest_high():
    bars = _flat_history()
    bars[0] = dict(bars[0], high=None)
    return bars


def test_unusable_latest_bar_is_incomplete_not_a_quiet_day(monkeypatch, tmp_path, capsys):
    client = _client([_row("AAA")], {"AAA": dict(_GOOD_QUOTE)}, [])
    client.get_historical_prices = lambda symbol, days: {
        "historical": _flat_history() if symbol == "SPY" else _bars_with_null_latest_high()
    }
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert code == 1


def test_null_benchmark_close_is_incomplete_not_a_quiet_day(monkeypatch, tmp_path, capsys):
    client = _client([_row("AAA")], {"AAA": dict(_GOOD_QUOTE)}, [])
    spy = _flat_history()
    spy[0] = dict(spy[0], close=None, adjClose=None)
    client.get_historical_prices = lambda symbol, days: {
        "historical": spy if symbol == "SPY" else _flat_history()
    }
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert code == 1


def test_one_rejection_does_not_hide_a_missing_quote(monkeypatch, tmp_path, capsys):
    quotes = {"AAA": {"price": 15, "yearHigh": 100, "yearLow": 10, "avgVolume": 1000000}}
    client = _client([_row("AAA"), _row("BBB")], quotes, [])
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
    assert code == 1


def test_irrelevant_missing_benchmark_is_still_a_quiet_day(monkeypatch, tmp_path, capsys):
    quote = {"price": 50, "yearHigh": 55, "yearLow": 49, "avgVolume": 1000000}
    client = _client([_row("AAA")], {"AAA": quote}, [])
    client.get_historical_prices = lambda symbol, days: {
        "historical": [] if symbol == "SPY" else _flat_history()
    }
    code, lines = _run(monkeypatch, tmp_path, capsys, client)
    assert lines == ["ZERO_RESULT_REASON=no_vcp_candidates"]
    assert code == 0
