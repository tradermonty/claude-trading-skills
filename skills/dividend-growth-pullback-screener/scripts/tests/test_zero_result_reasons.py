"""ZERO_RESULT_REASON lines for runs that end with no stocks (Issue #969, slice 2b).

Each test drives main() with a faked FMP transport (no network) and asserts the exact stderr
line plus the exit code.
"""

from datetime import date

import pytest
import screen_dividend_growth_rsi as mod

GOOD_ROW = {"symbol": "AAA", "companyName": "AAA Inc", "price": 20.0, "marketCap": 5e10}


def _flat_dividends():
    """Four completed calendar years of regular cash: a measured 0% CAGR rejection."""
    year = date.today().year
    return [{"date": f"{year - k}-06-01", "dividend": 1.0} for k in (4, 3, 2, 1)]


def _fake_get(universe, error=None, fetch_error=None, quote=None):
    """Replacement FMPClient._get keyed on the endpoint family.

    ``error`` is the failure recorded for the universe call, ``fetch_error`` for every other
    call; the real client clears _last_error at the start of each request.
    """

    def _get(self, endpoint, params=None):
        self._last_error = None
        family = endpoint.split("/")[0]
        if family == "stock-screener":
            self._last_error = error
            return universe
        self._last_error = fetch_error
        if family == "quote":
            return quote
        if fetch_error:
            return None
        # A clean, measured rejection: four flat completed calendar years of regular cash.
        return {"historical": _flat_dividends()} if family == "historical-price-full" else None

    return _get


def _run(monkeypatch, tmp_path, capsys, get, argv=(), finviz=None, transport=None):
    fake_script = tmp_path / "skills" / "dividend-growth-pullback-screener" / "scripts" / "x.py"
    fake_script.parent.mkdir(parents=True)
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setenv("FMP_API_KEY", "fake")
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    if get is not None:
        monkeypatch.setattr(mod.FMPClient, "_get", get)
    if transport is not None:
        monkeypatch.setattr(mod.FMPClient, "_rate_limited_get", transport)
    monkeypatch.setattr(mod.FMPClient, "get_historical_prices", lambda self, s, days=30: [])
    if finviz is not None:
        monkeypatch.setattr(mod.FINVIZClient, "screen_stocks", lambda self: finviz)
    monkeypatch.setattr("sys.argv", ["screen_dividend_growth_rsi.py", *argv])
    code = 0
    try:
        mod.main()
    except SystemExit as exc:
        code = exc.code
    err = capsys.readouterr().err
    lines = [ln for ln in err.splitlines() if ln.startswith("ZERO_RESULT_REASON=")]
    return code, lines


@pytest.mark.parametrize(
    ("universe", "error", "reason"),
    [
        (None, "HTTP 500", "universe_fetch_failed"),
        ({"Error Message": "bad"}, None, "universe_fetch_failed"),
        ([], None, "universe_empty"),
        ([{**GOOD_ROW, "symbol": None}], None, "universe_missing_required_field:symbol"),
        ([{**GOOD_ROW, "price": None}], None, "universe_missing_required_field:price"),
    ],
)
def test_universe_codes_exit_1(monkeypatch, tmp_path, capsys, universe, error, reason):
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get(universe, error=error))
    assert code == 1
    assert lines == [f"ZERO_RESULT_REASON={reason}"]


def test_plan_restricted_universe_emits_universe_fetch_failed(monkeypatch, tmp_path, capsys):
    get = _fake_get(None, error="HTTP 402 - not available under your current subscription")
    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_per_symbol_fetch_failure_is_incomplete_evaluation(monkeypatch, tmp_path, capsys):
    get = _fake_get([GOOD_ROW], fetch_error="HTTP 500")
    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_complete_evaluation_with_every_candidate_rejected_is_exit_0(monkeypatch, tmp_path, capsys):
    # Per-symbol calls succeed and measure a 0% dividend CAGR: rejected, not failed.
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get([GOOD_ROW]))
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]


def test_rate_limit_mid_run_is_incomplete_evaluation(monkeypatch, tmp_path, capsys):
    def get(self, endpoint, params=None):
        self._last_error = None
        if endpoint == "stock-screener":
            return [GOOD_ROW, {**GOOD_ROW, "symbol": "BBB"}]
        self.rate_limit_reached = True
        return None

    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_finviz_mode_with_no_enriched_candidates_is_incomplete(monkeypatch, tmp_path, capsys):
    get = _fake_get([GOOD_ROW], fetch_error="HTTP 500", quote=None)
    code, lines = _run(
        monkeypatch,
        tmp_path,
        capsys,
        get,
        argv=["--use-finviz", "--finviz-api-key", "fv"],
        finviz={"AAA"},
    )
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_finviz_prescreen_failure_keeps_existing_error_without_code(monkeypatch, tmp_path, capsys):
    code, lines = _run(
        monkeypatch,
        tmp_path,
        capsys,
        _fake_get([GOOD_ROW]),
        argv=["--use-finviz", "--finviz-api-key", "fv"],
        finviz=set(),
    )
    assert code == 1
    assert lines == []


def test_null_price_row_is_unevaluated_not_a_crash(monkeypatch, tmp_path, capsys):
    # One usable row keeps the universe valid; the null-price row must not raise TypeError.
    # It is skipped without a threshold decision, so the run cannot be called a quiet day.
    rows = [GOOD_ROW, {**GOOD_ROW, "symbol": "BBB", "price": None}]
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get(rows))
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def _transport(routes):
    """Replace the HTTP layer so the real FMPClient._get routing and error handling run.

    ``routes`` maps an endpoint name to ``fn(symbol) -> (data, error)``; unknown endpoints
    answer a clean empty list.
    """

    def _rate_limited_get(self, url, params=None, quiet=False, **kwargs):
        name = url.rstrip("/").rsplit("/", 1)[-1]
        data, error = routes.get(name, lambda sym: ([], None))((params or {}).get("symbol"))
        self._last_error = error
        self._last_failure_kind = "http_5xx" if error else None
        return data

    return _rate_limited_get


def _finviz_transport(bbb_quote, bbb_error=None):
    """AAA enriches and is rejected by the dividend-CAGR criterion; BBB gets ``bbb_quote``."""

    def quote(sym):
        if sym == "AAA":
            return [{"symbol": "AAA", "price": 20.0}], None
        return bbb_quote, bbb_error

    return _transport({"quote": quote, "dividends": lambda sym: (_flat_dividends(), None)})


def _run_finviz(monkeypatch, tmp_path, capsys, transport):
    return _run(
        monkeypatch,
        tmp_path,
        capsys,
        None,
        argv=["--use-finviz", "--finviz-api-key", "fv"],
        finviz={"AAA", "BBB"},
        transport=transport,
    )


def test_finviz_control_all_symbols_decided_is_quiet_day(monkeypatch, tmp_path, capsys):
    transport = _finviz_transport([{"symbol": "BBB", "price": 20.0}])
    code, lines = _run_finviz(monkeypatch, tmp_path, capsys, transport)
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]


@pytest.mark.parametrize(("bbb_quote", "bbb_error"), [(None, "HTTP 500"), ([], None)])
def test_finviz_symbol_without_a_usable_quote_is_incomplete(
    monkeypatch, tmp_path, capsys, bbb_quote, bbb_error
):
    # BBB's quote fails (HTTP 500) or comes back as a clean 200 []: it was never evaluated.
    transport = _finviz_transport(bbb_quote, bbb_error)
    code, lines = _run_finviz(monkeypatch, tmp_path, capsys, transport)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


@pytest.mark.parametrize(
    "dividends_body",
    [
        {"Error Message": "upstream service unavailable"},
        {"data": []},
        None,
    ],
)
def test_unusable_dividends_body_is_incomplete_not_quiet(
    monkeypatch, tmp_path, capsys, dividends_body
):
    # HTTP 200 with an error object or an unexpected shape: AAA's dividend criteria never ran.
    transport = _transport(
        {
            "company-screener": lambda sym: ([GOOD_ROW], None),
            "dividends": lambda sym: (dividends_body, None),
        }
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, None, transport=transport)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_well_formed_empty_dividend_history_is_not_a_decision(monkeypatch, tmp_path, capsys):
    # A non-payer answers {"historical": []}: no dividend CAGR was measured, so the run is
    # not a complete evaluation and cannot be reported as a quiet day.
    transport = _transport(
        {
            "company-screener": lambda sym: ([GOOD_ROW], None),
            "dividends": lambda sym: ([], None),
        }
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, None, transport=transport)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


@pytest.mark.parametrize("amount", [None, "bad", True, float("nan")])
def test_issue1000_unusable_dividend_is_incomplete(monkeypatch, tmp_path, capsys, amount):
    get = _fake_get([GOOD_ROW])

    def missing(self, endpoint, params=None):
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            return {"historical": [{"date": "2025-01-01", "dividend": amount}]}
        return get(self, endpoint, params)

    code, lines = _run(monkeypatch, tmp_path, capsys, missing)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])
