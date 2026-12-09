"""ZERO_RESULT_REASON lines for runs that end with no stocks (Issue #969, slice 2b).

Each test drives main() with a faked FMP transport (no network) and asserts the exact stderr
line plus the exit code.
"""

import pytest
import screen_dividend_growth_rsi as mod

GOOD_ROW = {"symbol": "AAA", "companyName": "AAA Inc", "price": 20.0, "marketCap": 5e10}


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
        return quote if family == "quote" else None

    return _get


def _run(monkeypatch, tmp_path, capsys, get, argv=(), finviz=None):
    fake_script = tmp_path / "skills" / "dividend-growth-pullback-screener" / "scripts" / "x.py"
    fake_script.parent.mkdir(parents=True)
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setenv("FMP_API_KEY", "fake")
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr(mod.FMPClient, "_get", get)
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
    # Per-symbol calls succeed but return no dividend history: rejected, not failed.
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


def test_null_price_row_is_rejected_not_a_crash(monkeypatch, tmp_path, capsys):
    # One usable row keeps the universe valid; the null-price row must not raise TypeError.
    rows = [GOOD_ROW, {**GOOD_ROW, "symbol": "BBB", "price": None}]
    code, lines = _run(monkeypatch, tmp_path, capsys, _fake_get(rows))
    assert code == 0
    assert lines == ["ZERO_RESULT_REASON=all_candidates_rejected"]
