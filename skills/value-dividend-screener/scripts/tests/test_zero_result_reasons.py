"""ZERO_RESULT_REASON lines for runs that end with no stocks (Issue #969, slice 2b).

Each test drives main() with a faked FMP transport (no network) and asserts the exact stderr
line plus the exit code.
"""

import pytest
import screen_dividend_stocks as mod

GOOD_ROW = {
    "symbol": "AAA",
    "companyName": "AAA Corp",
    "price": 20.0,
    "lastAnnualDividend": 1.0,  # 5% estimated yield: passes gate 1
    "marketCap": 5e10,
}
GOOD_RATIOS = [{"priceToEarningsRatio": 10.0, "priceToBookRatio": 1.0}]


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
        return None

    return _get


def _run(monkeypatch, tmp_path, capsys, get, argv=(), finviz=None, transport=None):
    monkeypatch.setenv("FMP_API_KEY", "fake")
    if get is not None:
        monkeypatch.setattr(mod.FMPClient, "_get", get)
    if transport is not None:
        monkeypatch.setattr(mod.FMPClient, "_rate_limited_get", transport)
    monkeypatch.setattr(mod.FMPClient, "get_historical_prices", lambda self, s, days=30: [])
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
    # Per-symbol calls succeed but return no data (clean empty bodies): rejected, not failed.
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get([GOOD_ROW]))
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]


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


def test_partial_finviz_quote_failure_is_incomplete_not_quiet(monkeypatch, tmp_path, capsys):
    # AAA is enriched and then rejected; BBB's quote fails (HTTP 500) and is never evaluated.
    transport = _transport(
        {
            "quote": lambda sym: (
                ([{"symbol": "AAA", "price": 20.0}], None) if sym == "AAA" else (None, "HTTP 500")
            )
        }
    )
    code, lines = _run(
        monkeypatch,
        tmp_path,
        capsys,
        None,
        argv=["--use-finviz", "--finviz-api-key", "fv"],
        finviz={"AAA", "BBB"},
        transport=transport,
    )
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]


def test_json_error_body_on_ratios_is_incomplete_not_quiet(monkeypatch, tmp_path, capsys):
    # HTTP 200 with an error object: no transport failure flag is set by the shared client.
    transport = _transport(
        {
            "company-screener": lambda sym: ([GOOD_ROW], None),
            "ratios": lambda sym: ({"Error Message": "upstream service unavailable"}, None),
        }
    )
    code, lines = _run(monkeypatch, tmp_path, capsys, None, transport=transport)
    assert code == 1
    assert lines == ["ZERO_RESULT_REASON=incomplete_evaluation"]
