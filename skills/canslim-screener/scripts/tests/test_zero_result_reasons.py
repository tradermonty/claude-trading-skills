"""Machine-readable zero-result reasons for the CANSLIM screener (Issue #969).

An empty ranking is always a data failure here (every analyzed symbol is ranked, nothing
is rejected by a threshold), so every code exits 1 and there is no exit-0 code.
"""

import fmp_client
import pytest
import screen_canslim
from test_canslim_evaluation_coverage import SYMBOLS, _Resp, _Session

PREFIX = "ZERO_RESULT_REASON="


def _main(monkeypatch, tmp_path, stock_answer, market_answer=None, extra_args=()):
    session = _Session(stock_answer)
    if market_answer is not None:
        original_get = session.get

        def get(url, params=None, timeout=None):
            response = market_answer(url, params or {})
            return response if response is not None else original_get(url, params, timeout)

        session.get = get
    monkeypatch.setattr(fmp_client.requests, "Session", lambda: session)
    monkeypatch.setattr(fmp_client.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        "sys.argv",
        [
            "screen_canslim.py",
            "--api-key",
            "k",
            "--output-dir",
            str(tmp_path),
            "--max-candidates",
            str(len(SYMBOLS)),
            "--universe",
            *SYMBOLS,
            *extra_args,
        ],
    )
    code = 0
    try:
        screen_canslim.main()
    except SystemExit as exc:
        code = 0 if exc.code is None else exc.code
    return code


def _reason_lines(capsys):
    err = capsys.readouterr().err
    return [line for line in err.splitlines() if line.startswith(PREFIX)]


def _gspc_quote(payload):
    def answer(url, params):
        if "quote" in url and "^GSPC" in (url + str(params)):
            return _Resp(payload)
        return None

    return answer


def test_table_has_no_exit_zero_code():
    assert set(screen_canslim._ZERO_RESULT_REASONS) == {
        "market_quote_fetch_failed",
        "market_quote_missing_required_field:price",
        "incomplete_evaluation",
    }
    assert set(screen_canslim._ZERO_RESULT_REASONS.values()) == {1}


def test_unknown_code_falls_back_to_exit_1(capsys):
    assert screen_canslim._emit_zero_result("not_a_code") == 1
    assert _reason_lines(capsys) == [PREFIX + "not_a_code"]


def test_empty_market_quote(monkeypatch, tmp_path, capsys):
    code = _main(monkeypatch, tmp_path, lambda *_: _Resp([]), _gspc_quote([]))
    assert code == 1
    err = capsys.readouterr().err
    assert "ERROR: Unable to fetch S&P 500 data" in err
    assert [x for x in err.splitlines() if x.startswith(PREFIX)] == [
        PREFIX + "market_quote_fetch_failed"
    ]
    assert not list(tmp_path.glob("*.json"))


def test_quote_without_usable_price(monkeypatch, tmp_path, capsys):
    quote = _gspc_quote([{"symbol": "^GSPC", "price": None, "priceAvg50": 4950}])
    code = _main(monkeypatch, tmp_path, lambda *_: _Resp([]), quote)
    assert code == 1
    err = capsys.readouterr().err
    assert "ERROR: Unable to determine market direction" in err
    assert [x for x in err.splitlines() if x.startswith(PREFIX)] == [
        PREFIX + "market_quote_missing_required_field:price"
    ]
    assert not list(tmp_path.glob("*.json"))


def test_no_symbol_evaluated_writes_reports_then_exits_1(monkeypatch, tmp_path, capsys):
    code = _main(monkeypatch, tmp_path, lambda *_: _Resp(status=500, text="boom"))
    assert code == 1
    assert _reason_lines(capsys) == [PREFIX + "incomplete_evaluation"]
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert len(list(tmp_path.glob("*.md"))) == 1


def test_rs_price_gap_early_exit_writes_no_reports(monkeypatch, tmp_path, capsys):
    real = screen_canslim.analyze_stock

    def fake(symbol, *args, rs_price_diagnostics=None, **kwargs):
        rs_price_diagnostics.append({"symbol": symbol})
        return None

    monkeypatch.setattr(screen_canslim, "analyze_stock", fake)
    assert real is not fake
    code = _main(monkeypatch, tmp_path, lambda *_: _Resp([]))
    assert code == 1
    err = capsys.readouterr().err
    assert "RS price data gaps prevented evaluation" in err
    assert [x for x in err.splitlines() if x.startswith(PREFIX)] == [
        PREFIX + "incomplete_evaluation"
    ]
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("ranked", [1, 5, len(SYMBOLS)])
def test_non_empty_results_exit_0_without_code(monkeypatch, tmp_path, capsys, ranked):
    from test_canslim_coverage import make_result

    real = screen_canslim.analyze_stock

    def fake(symbol, *args, **kwargs):
        if symbol in SYMBOLS[:ranked]:
            return make_result(symbol)
        return real(symbol, *args, **kwargs)

    monkeypatch.setattr(screen_canslim, "analyze_stock", fake)
    code = _main(monkeypatch, tmp_path, lambda *_: _Resp(status=500, text="boom"))
    assert code == 0
    assert _reason_lines(capsys) == []
    assert len(list(tmp_path.glob("*.json"))) == 1
