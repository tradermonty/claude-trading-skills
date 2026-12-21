"""ZERO_RESULT_REASON lines for runs that end with no stocks (Issue #969, slice 2b).

Each test drives main() with a faked FMP transport (no network) and asserts the exact stderr
line plus the exit code.
"""

from datetime import date, timedelta

import pytest
import screen_dividend_stocks as mod

GOOD_ROW = {
    "symbol": "AAA",
    "companyName": "AAA Corp",
    "price": 20.0,
    "lastAnnualDividend": 1.0,  # 5% estimated yield: passes gate 1
    "marketCap": 5e10,
}
BARS = [{"close": 20.0 + i % 3} for i in range(30)]
GOOD_RATIOS = [{"priceToEarningsRatio": 10.0, "priceToBookRatio": 1.0}]


def _flat_dividends():
    """Four completed annual payments, flat: a measured 0% CAGR rejection."""
    today = date.today()
    return [
        {"date": (today - timedelta(days=30 + 365 * n)).isoformat(), "dividend": 1.0}
        for n in range(4)
    ]


def _fake_get(universe, ratios=GOOD_RATIOS, error=None, fetch_error=None, quote=None):
    """Build a replacement FMPClient._get keyed on the endpoint family.

    ``error`` is the failure recorded for the universe call, ``fetch_error`` for the ratios and
    per-symbol calls, mirroring the real client (clears _last_error on success).
    """

    def _get(self, endpoint, params=None):
        self._last_error = None
        family = endpoint.split("/")[0]
        if family == "stock-screener":
            self._last_error = error
            return universe
        if family == "quote":
            self._last_error = fetch_error
            return quote
        if family == "ratios":
            self._last_error = fetch_error if ratios is None else None
            return ratios
        self._last_error = fetch_error
        if fetch_error:
            return None
        # Well-formed, clean answers: enough statements and a measured 0% dividend CAGR.
        if family == "income-statement":
            return [{"revenue": 1}] * 5
        return {"historical": _flat_dividends()} if family == "historical-price-full" else None

    return _get


def _run(monkeypatch, tmp_path, capsys, get, argv=(), finviz=None, transport=None):
    monkeypatch.setenv("FMP_API_KEY", "fake")
    if get is not None:
        monkeypatch.setattr(mod.FMPClient, "_get", get)
    if transport is not None:
        monkeypatch.setattr(mod.FMPClient, "_rate_limited_get", transport)
    monkeypatch.setattr(mod.FMPClient, "get_historical_prices", lambda self, s, days=30: BARS)
    if finviz is not None:
        monkeypatch.setattr(mod.FINVIZClient, "screen_stocks", lambda self: finviz)
    out = tmp_path / "res.json"
    monkeypatch.setattr("sys.argv", ["screen_dividend_stocks.py", "--output", str(out), *argv])
    code = 0
    try:
        mod.main()
    except SystemExit as exc:
        code = exc.code
    assert not out.exists()
    err = capsys.readouterr().err
    lines = [ln for ln in err.splitlines() if ln.startswith("ZERO_RESULT_REASON=")]
    return code, lines


def _no_price(row):
    return {**row, "price": None}


@pytest.mark.parametrize(
    ("universe", "error", "reason"),
    [
        (None, "HTTP 500", "universe_fetch_failed"),
        ({"Error Message": "bad"}, None, "universe_fetch_failed"),
        ([], None, "universe_empty"),
        ([{**GOOD_ROW, "symbol": None}], None, "universe_missing_required_field:symbol"),
        ([_no_price(GOOD_ROW)], None, "universe_missing_required_field:price"),
        (
            [{**GOOD_ROW, "lastAnnualDividend": None}],
            None,
            "universe_missing_required_field:lastAnnualDividend",
        ),
    ],
)
def test_universe_codes_exit_1(monkeypatch, tmp_path, capsys, universe, error, reason):
    get = _fake_get(universe, error=error)
    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == [f"ZERO_RESULT_REASON={reason}"]


def test_plan_restricted_universe_emits_universe_fetch_failed(monkeypatch, tmp_path, capsys):
    get = _fake_get(None, error="HTTP 402 - not available under your current subscription")
    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=universe_fetch_failed"]


def test_every_row_below_yield_gate_is_quiet_day_exit_0(monkeypatch, tmp_path, capsys):
    rows = [{**GOOD_ROW, "lastAnnualDividend": 0.0}]
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get(rows))
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]


def test_ratios_fetch_failure_is_incomplete_evaluation(monkeypatch, tmp_path, capsys):
    get = _fake_get([GOOD_ROW], ratios=None, fetch_error="HTTP 500")
    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_per_symbol_fetch_failure_is_incomplete_evaluation(monkeypatch, tmp_path, capsys):
    # The ratios gate passes, then every per-symbol analysis call fails.
    get = _fake_get([GOOD_ROW], fetch_error="HTTP 500")
    code, lines = _run(monkeypatch, tmp_path, capsys, get)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_complete_evaluation_with_every_candidate_rejected_is_exit_0(monkeypatch, tmp_path, capsys):
    # Per-symbol calls succeed and measure a flat 0% dividend CAGR: rejected, not failed.
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get([GOOD_ROW]))
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]


def test_empty_dividend_history_is_not_a_decision(monkeypatch, tmp_path, capsys):
    # #1198: an empty eligible dividend history has no measured CAGR.
    get = _fake_get([GOOD_ROW])

    def empty(self, endpoint, params=None):
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            return {"historical": []}
        return get(self, endpoint, params)

    code, lines = _run(monkeypatch, tmp_path, capsys, empty)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


def test_short_dividend_history_is_not_a_decision(monkeypatch, tmp_path, capsys):
    get = _fake_get([GOOD_ROW])
    rows = _flat_dividends()[:2]

    def short(self, endpoint, params=None):
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            return {"historical": rows}
        return get(self, endpoint, params)

    code, lines = _run(monkeypatch, tmp_path, capsys, short)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


def test_non_consecutive_dividend_history_is_not_a_decision(monkeypatch, tmp_path, capsys):
    get = _fake_get([GOOD_ROW])
    rows = _flat_dividends()
    rows[1]["date"] = (date.today() - timedelta(days=30 + 365 * 2 + 200)).isoformat()

    def gapped(self, endpoint, params=None):
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            return {"historical": rows}
        return get(self, endpoint, params)

    code, lines = _run(monkeypatch, tmp_path, capsys, gapped)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


def test_flat_finite_dividend_cagr_is_a_measured_rejection(monkeypatch, tmp_path, capsys):
    # A finite 0.0% CAGR is a measured threshold rejection, not missing data.
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get([GOOD_ROW]))
    assert (code, lines) == (0, ["ZERO_RESULT_REASON=all_candidates_rejected"])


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

    return _transport(
        {
            "quote": quote,
            "income-statement": lambda sym: ([{"revenue": 1}] * 5, None),
            "dividends": lambda sym: (_flat_dividends(), None),
        }
    )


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
    "ratios_body",
    [
        {"Error Message": "upstream service unavailable"},
        {"priceToEarningsRatio": 10, "priceToBookRatio": 1},
        [],
        [{"priceToEarningsRatio": None, "priceToBookRatio": 1}],
    ],
)
def test_unusable_ratios_body_is_incomplete_not_quiet(monkeypatch, tmp_path, capsys, ratios_body):
    # HTTP 200 with an error object, a dict instead of a list, an empty list or null values:
    # no explicit P/E and P/B comparison happened for AAA.
    transport = _transport(
        {
            "company-screener": lambda sym: ([GOOD_ROW], None),
            "ratios": lambda sym: (ratios_body, None),
        }
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, None, transport=transport)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_ratios_threshold_rejection_is_a_decision(monkeypatch, tmp_path, capsys):
    # A usable P/E above the cap is a real rejection: nothing is left to evaluate.
    transport = _transport(
        {
            "company-screener": lambda sym: ([GOOD_ROW], None),
            "ratios": lambda sym: ([{"priceToEarningsRatio": 99, "priceToBookRatio": 1}], None),
        }
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, None, transport=transport)
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]


@pytest.mark.parametrize("amount", [None, "bad", True, float("nan")])
def test_issue1000_unusable_dividend_is_incomplete(monkeypatch, tmp_path, capsys, amount):
    get = _fake_get([GOOD_ROW])

    def missing(self, endpoint, params=None):
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            return {"historical": [{"date": "2025-01-01", "dividend": amount}]}
        return get(self, endpoint, params)

    code, lines = _run(monkeypatch, tmp_path, capsys, missing)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


@pytest.mark.parametrize("amount", [None, 10**400])
def test_issue1000_mixed_universe_null_dividend_is_incomplete(
    monkeypatch, tmp_path, capsys, amount
):
    rows = [
        {**GOOD_ROW, "lastAnnualDividend": amount},
        {**GOOD_ROW, "symbol": "BBB", "lastAnnualDividend": 0},
    ]
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get(rows))
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


@pytest.mark.parametrize("revenue", [{}, {"revenue": None}, {"revenue": True}])
def test_issue1000_missing_revenue_is_incomplete(monkeypatch, tmp_path, capsys, revenue):
    get = _fake_get([GOOD_ROW])

    def missing(self, endpoint, params=None):
        if endpoint.startswith("income-statement/"):
            return [dict(revenue) for _ in range(4)]
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            from test_clients_and_pipeline import _dividend_history

            return _dividend_history()
        return get(self, endpoint, params)

    code, lines = _run(monkeypatch, tmp_path, capsys, missing)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


def _income_run(monkeypatch, tmp_path, capsys, statements):
    get = _fake_get([GOOD_ROW])

    def patched(self, endpoint, params=None):
        if endpoint.startswith("income-statement/"):
            return [dict(stmt) for stmt in statements]
        if endpoint.startswith("historical-price-full/stock_dividend/"):
            from test_clients_and_pipeline import _dividend_history

            return _dividend_history()
        return get(self, endpoint, params)

    return _run(monkeypatch, tmp_path, capsys, patched)


@pytest.mark.parametrize(
    "statements",
    [[{}], [{}, {}], [{"revenue": None}] * 3, [{"revenue": 100.0}, {}]],
)
def test_short_income_statement_without_measured_revenue_is_incomplete(
    monkeypatch, tmp_path, capsys, statements
):
    # Fewer than 4 periods with unmeasured revenue is no evidence, like the 4-empty case.
    code, lines = _income_run(monkeypatch, tmp_path, capsys, statements)
    assert (code, lines) == (1, ["ZERO_RESULT_REASON=incomplete_evaluation"])


@pytest.mark.parametrize("periods", [1, 3])
def test_short_income_statement_with_valid_revenue_is_a_decision(
    monkeypatch, tmp_path, capsys, periods
):
    # A company that genuinely reports only 1-3 valid periods is rejected on history length.
    statements = [{"revenue": 100.0 + i} for i in range(periods)]
    code, lines = _income_run(monkeypatch, tmp_path, capsys, statements)
    assert (code, lines) == (0, ["ZERO_RESULT_REASON=all_candidates_rejected"])
