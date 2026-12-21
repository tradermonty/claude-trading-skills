"""evaluation_coverage for the dividend growth pullback screener (#923, after #959).

A symbol is evaluated when it reached a threshold decision on usable data, or
qualified with its revenue/EPS growth measured. Every other requested symbol
carries one terminal reason, so an empty or short report cannot read like a
quiet day when the data never arrived.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]

GOOD_DIVIDENDS = {
    "historical": [
        {"date": "2018-06-01", "dividend": 1.0},
        {"date": "2019-06-01", "dividend": 1.3},
        {"date": "2020-06-01", "dividend": 1.7},
        {"date": "2021-06-01", "dividend": 2.2},
    ]
}
HEALTHY = [
    {
        "totalDebt": 40,
        "totalStockholdersEquity": 100,
        "totalCurrentAssets": 200,
        "totalCurrentLiabilities": 100,
    }
]
HTTP_402 = ("HTTP 402 - Restricted Endpoint", "http_4xx")
HTTP_503 = ("HTTP 503 - unavailable", "http_5xx")
HTTP_429 = ("HTTP 429 (daily rate limit)", "http_429")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    return _load("screen_dgp_coverage", SCRIPTS / "screen_dividend_growth_rsi.py")


@pytest.fixture(scope="module")
def contract():
    return _load("dgp_coverage_contract", SCRIPTS / "evaluation_coverage.py")


def _oversold(n=30):
    # Most-recent-first and rising, so oldest-first is falling: RSI 0.
    return [{"close": 70.0 + i} for i in range(n)]


def _overbought(n=30):
    return [{"close": 100.0 - i} for i in range(n)]


def _income(n=5):
    return [
        {"netIncome": 1000, "revenue": 1000 + 100 * (n - i), "eps": 5 + (n - i)} for i in range(n)
    ]


def _stock(symbol, price=20.0):
    return {"symbol": symbol, "companyName": f"{symbol} Inc", "price": price, "sector": "Tech"}


class Fake:
    """Per-symbol FMP stand-in; a configured failure sets the client's failure fields."""

    registry: dict = {}

    def __init__(self, api_key):
        self.rate_limit_reached = False
        self._last_error = None
        self._last_failure_kind = None
        self._skipped_symbols: list[str] = []

    def screen_stocks(self, min_market_cap=0, exchange=None):
        return list(Fake.registry.get("screen", []))

    def _fetch(self, key, symbol, default):
        self._last_error = None
        self._last_failure_kind = None
        failure = Fake.registry.get("fail", {}).get((key, symbol))
        if failure:
            self._last_error, self._last_failure_kind = failure
            if self._last_failure_kind == "http_429":
                self.rate_limit_reached = True
            # The real adapters return None for these and [] for statements.
            return None if key in ("quote", "div", "prices") else []
        return Fake.registry.get(key, {}).get(symbol, default)

    def get_quote_with_profile(self, symbol):
        return self._fetch("quote", symbol, None)

    def get_dividend_history(self, symbol):
        return self._fetch("div", symbol, GOOD_DIVIDENDS)

    def get_historical_prices(self, symbol, days=30):
        return self._fetch("prices", symbol, _oversold())

    def get_income_statement(self, symbol, limit=5):
        return self._fetch("income", symbol, _income())

    def get_balance_sheet(self, symbol, limit=5):
        return self._fetch("balance", symbol, HEALTHY)

    def get_cash_flow(self, symbol, limit=5):
        return self._fetch("cf", symbol, [{"dividendsPaid": -200, "freeCashFlow": 800}])

    def get_key_metrics(self, symbol, limit=1):
        return self._fetch(
            "metrics",
            symbol,
            [{"roe": 0.25, "netProfitMargin": 0.22, "peRatio": 12, "pbRatio": 2}],
        )


@pytest.fixture
def fake(mod, monkeypatch):
    Fake.registry = {}
    monkeypatch.setattr(mod, "FMPClient", Fake)
    return Fake


def _screen(mod, contract, **kwargs):
    stats: dict = {}
    results = mod.screen_dividend_growth_pullbacks("key", stats=stats, **kwargs)
    block = stats["evaluation_coverage"]
    assert contract.validate_evaluation_coverage(block) == []
    return results, block


def test_mixed_run_counts_each_symbol_once(mod, contract, fake):
    fake.registry = {
        "screen": [
            _stock("OK"),
            _stock("RSI"),
            _stock("GATED"),
            _stock("DOWN"),
            _stock("NOPX", price=0),
            _stock("NONEPX", price=None),
            _stock("SHORT"),
            _stock("BADDIV"),
            _stock("THIN"),
            _stock("NOBS"),
            _stock("BSDOWN"),
            _stock("BADRSI"),
        ],
        "prices": {
            "RSI": _overbought(),
            "SHORT": _oversold(10),
            # 25 rows, but a zero close leaves RSI uncomputable.
            "BADRSI": [{"close": 0.0}] + _oversold(24),
        },
        "div": {"BADDIV": {"historical": [{"date": "2021-06-01", "dividend": "x"}]}},
        "income": {"THIN": _income(3)},
        "balance": {"NOBS": []},
        "fail": {
            ("div", "GATED"): HTTP_402,
            ("div", "DOWN"): HTTP_503,
            ("balance", "BSDOWN"): HTTP_503,
        },
    }
    results, block = _screen(mod, contract)

    assert block == {
        "schema_version": "1.0",
        "universe_size": 12,
        "evaluated": 2,
        "not_evaluated": 10,
        "not_evaluated_reasons": {
            "insufficient_history": 2,
            "invalid_data": 3,
            "missing_data": 2,
            "plan_gated": 1,
            "provider_error": 2,
        },
        "verdict": "partial",
    }
    # Ranking is unchanged; the row without measured growth says so.
    rows = {r["symbol"]: r for r in results}
    assert set(rows) == {"OK", "THIN"}
    assert rows["OK"]["evaluation_unavailable"] == {}
    assert rows["THIN"]["evaluation_unavailable"] == {"revenue_eps_growth": "insufficient_history"}


def _dividend_years(amounts):
    year = date.today().year
    return {
        "historical": [
            {"date": f"{year - len(amounts) + i}-06-01", "dividend": amount}
            for i, amount in enumerate(amounts)
        ]
    }


@pytest.mark.parametrize(
    ("history", "reason"),
    [
        ({"historical": []}, "missing_data"),
        (_dividend_years([1.0, 1.1, 1.2]), "insufficient_history"),
    ],
)
def test_short_or_empty_dividend_history_is_not_evaluated(mod, contract, fake, history, reason):
    fake.registry = {"screen": [_stock("AAA")], "div": {"AAA": history}}
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 0
    assert block["not_evaluated_reasons"] == {reason: 1}
    assert block["verdict"] == "not_evaluable"


def test_measured_flat_dividend_cagr_is_evaluated(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("AAA")],
        "div": {"AAA": _dividend_years([1.0, 1.0, 1.0, 1.0])},
    }
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 1
    assert block["not_evaluated_reasons"] == {}
    assert block["verdict"] == "complete"


def _dividends_in_years(pairs):
    return {"historical": [{"date": f"{year}-06-01", "dividend": amount} for year, amount in pairs]}


def test_four_of_five_years_not_consecutive_is_insufficient_history(mod, contract, fake):
    year = date.today().year
    # Completed years year-5, -4, -3 and -1: four years, but year-2 is missing.
    history = _dividends_in_years(
        [(year - 5, 1.0), (year - 4, 1.1), (year - 3, 1.2), (year - 1, 1.3)]
    )
    fake.registry = {"screen": [_stock("AAA")], "div": {"AAA": history}}
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 0
    assert block["not_evaluated_reasons"] == {"insufficient_history": 1}


def test_positive_cagr_below_threshold_is_evaluated(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("AAA")],
        "div": {"AAA": _dividend_years([1.0, 1.05, 1.1, 1.15])},
    }
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 1
    assert block["not_evaluated_reasons"] == {}
    assert block["verdict"] == "complete"


def test_current_year_payments_only_are_missing_data(mod, contract, fake):
    year = date.today().year
    history = _dividends_in_years([(year, 1.0)])
    fake.registry = {"screen": [_stock("AAA")], "div": {"AAA": history}}
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 0
    assert block["not_evaluated_reasons"] == {"missing_data": 1}


def test_zero_min_div_growth_lets_a_flat_cagr_past_the_dividend_gate(mod, contract, fake):
    # origin/main rejected a 0.0% CAGR through `not div_cagr`; with a 0% threshold the
    # stock now reaches the later gates. Overbought prices make the RSI gate decide.
    fake.registry = {
        "screen": [_stock("AAA")],
        "div": {"AAA": _dividend_years([1.0, 1.0, 1.0, 1.0])},
        "prices": {"AAA": _overbought()},
    }
    results, block = _screen(mod, contract, min_div_growth=0.0, min_yield=1.0)
    assert results == []
    assert block["evaluated"] == 1
    assert block["verdict"] == "complete"


def test_zero_min_div_growth_flat_cagr_can_qualify(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("AAA")],
        "div": {"AAA": _dividend_years([1.0, 1.0, 1.0, 1.0])},
    }
    results, _ = _screen(mod, contract, min_div_growth=0.0, min_yield=1.0)
    assert [r["symbol"] for r in results] == ["AAA"]


def test_overflowing_cagr_on_four_valid_years_is_invalid_data(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("AAA")],
        "div": {"AAA": _dividend_years([1e-300, 1.0, 1.0, 1e300])},
    }
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 0
    assert block["not_evaluated_reasons"] == {"invalid_data": 1}


@pytest.mark.parametrize(
    ("income", "reason"),
    [
        ([], "missing_data"),
        ([{**row, "eps": None} for row in _income()], "missing_data"),
        ([{**row, "revenue": "n/a"} for row in _income()], "invalid_data"),
    ],
)
def test_qualified_row_without_growth_evidence_is_not_evaluated(
    mod, contract, fake, income, reason
):
    fake.registry = {"screen": [_stock("AAA")], "income": {"AAA": income}}
    results, block = _screen(mod, contract)
    assert [r["symbol"] for r in results] == ["AAA"]
    assert results[0]["evaluation_unavailable"] == {"revenue_eps_growth": reason}
    assert block["evaluated"] == 0
    assert block["not_evaluated_reasons"] == {reason: 1}
    assert block["verdict"] == "not_evaluable"


def test_failed_income_fetch_keeps_its_reason(mod, contract, fake):
    fake.registry = {"screen": [_stock("AAA")], "fail": {("income", "AAA"): HTTP_402}}
    results, block = _screen(mod, contract)
    assert results[0]["evaluation_unavailable"] == {"revenue_eps_growth": "plan_gated"}
    assert block["not_evaluated_reasons"] == {"plan_gated": 1}


def test_rate_limit_marks_the_current_and_remaining_symbols(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("A"), _stock("B"), _stock("C"), _stock("D")],
        "prices": {"A": _overbought()},
        "fail": {("div", "B"): HTTP_429},
    }
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 1
    assert block["not_evaluated_reasons"] == {"rate_limited": 3}
    assert block["verdict"] == "partial"


def test_finviz_symbols_without_a_quote_need_a_reason(mod, contract, fake):
    fake.registry = {
        "quote": {"X": _stock("X"), "Y": None},
        "fail": {("quote", "Z"): HTTP_503},
    }
    results, block = _screen(mod, contract, finviz_symbols={"X", "Y", "Z"})
    assert [r["symbol"] for r in results] == ["X"]
    assert block["universe_size"] == 3
    assert block["evaluated"] == 1
    assert block["not_evaluated_reasons"] == {"missing_data": 1, "provider_error": 1}


def test_finviz_rate_limit_before_any_candidate_is_not_evaluable(mod, contract, fake):
    fake.registry = {"fail": {("quote", s): HTTP_429 for s in ("X", "Y", "Z")}}
    results, block = _screen(mod, contract, finviz_symbols={"X", "Y", "Z"})
    assert results == []
    assert block["universe_size"] == 3
    assert block["not_evaluated_reasons"] == {"rate_limited": 3}
    assert block["verdict"] == "not_evaluable"


def test_breaker_skipped_price_fetch_is_a_provider_error(mod, contract, fake, monkeypatch):
    fake.registry = {"screen": [_stock("A")]}

    def skipped(self, symbol, days=30):
        # The breaker refuses without a request, so the failure fields are stale.
        self._skipped_symbols.append(f"https://example.test/historical-price-eod/full:{symbol}")
        return None

    monkeypatch.setattr(Fake, "get_historical_prices", skipped)
    _, block = _screen(mod, contract)
    assert block["not_evaluated_reasons"] == {"provider_error": 1}


def test_all_threshold_rejections_are_complete(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("A"), _stock("B", price=1000.0)],
        "prices": {"A": _overbought()},
    }
    results, block = _screen(mod, contract)
    assert results == []
    assert block["evaluated"] == 2
    assert block["not_evaluated_reasons"] == {}
    assert block["verdict"] == "complete"


def test_empty_universe_is_not_evaluable(mod, contract, fake):
    _, block = _screen(mod, contract)
    assert block["universe_size"] == 0
    assert block["verdict"] == "not_evaluable"


# ---------------------------------------------------------------------------
# CLI: the real client on a faked transport, reports on disk
# ---------------------------------------------------------------------------

UNIVERSE = [_stock(s) | {"marketCap": 5e10} for s in ("AAA", "BBB", "CCC")]


def _run_cli(mod, monkeypatch, tmp_path, capsys, get=None):
    fake_script = tmp_path / "skills" / "dividend-growth-pullback-screener" / "scripts" / "x.py"
    fake_script.parent.mkdir(parents=True)
    # Load the vendored contract before __file__ moves the logs dir to tmp_path.
    mod._load_coverage()
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setenv("FMP_API_KEY", "fake")
    if get is not None:
        monkeypatch.setattr(mod.FMPClient, "_get", get)
        monkeypatch.setattr(mod.FMPClient, "get_historical_prices", lambda self, s, days=30: None)
    monkeypatch.setattr("sys.argv", ["screen_dividend_growth_rsi.py"])
    code = 0
    try:
        mod.main()
    except SystemExit as exc:
        code = exc.code
    today = date.today().isoformat()
    logs = tmp_path / "logs"
    payload = json.loads((logs / f"dividend_growth_pullback_results_{today}.json").read_text())
    markdown = (logs / f"dividend_growth_pullback_screening_{today}.md").read_text()
    return code, payload, markdown, capsys.readouterr().err


def test_cli_all_fetches_fail_is_not_evaluable(mod, contract, monkeypatch, tmp_path, capsys):
    def get(self, endpoint, params=None):
        if endpoint == "stock-screener":
            self._last_error = self._last_failure_kind = None
            return [dict(row) for row in UNIVERSE]
        self._last_error, self._last_failure_kind = HTTP_503
        return None

    code, payload, markdown, err = _run_cli(mod, monkeypatch, tmp_path, capsys, get)
    block = payload["evaluation_coverage"]
    assert contract.validate_evaluation_coverage(block) == []
    assert block["verdict"] == "not_evaluable"
    assert block["not_evaluated_reasons"] == {"provider_error": 3}
    assert code == 1
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in err
    assert "Evaluated: 0 / 3 symbols (not_evaluable); not evaluated: provider_error 3" in err
    assert "**Evaluated:** 0 / 3 symbols (not_evaluable)" in markdown
    assert "undetermined" in markdown
    assert "No Stocks Qualified" not in markdown


def test_cli_quiet_day_keeps_no_stocks_qualified(mod, contract, monkeypatch, tmp_path, capsys):
    def get(self, endpoint, params=None):
        self._last_error = self._last_failure_kind = None
        if endpoint == "stock-screener":
            # A high price puts the measured yield below the threshold for every symbol.
            return [dict(row, price=1000.0) for row in UNIVERSE]
        return GOOD_DIVIDENDS if endpoint.startswith("historical-price-full") else None

    code, payload, markdown, err = _run_cli(mod, monkeypatch, tmp_path, capsys, get)
    assert payload["evaluation_coverage"]["verdict"] == "complete"
    assert code == 0
    assert "Evaluated: 3 / 3 symbols (complete)" in err
    assert "**Evaluated:** 3 / 3 symbols (complete)" in markdown
    assert "No Stocks Qualified" in markdown
    assert "undetermined" not in markdown


def test_cli_empty_dividend_history_is_not_evaluable(mod, contract, monkeypatch, tmp_path, capsys):
    def get(self, endpoint, params=None):
        self._last_error = self._last_failure_kind = None
        if endpoint == "stock-screener":
            return [dict(row) for row in UNIVERSE]
        # A clean dividend answer with no payments: no threshold was measured.
        return {"historical": []} if endpoint.startswith("historical-price-full") else None

    code, payload, markdown, err = _run_cli(mod, monkeypatch, tmp_path, capsys, get)
    block = payload["evaluation_coverage"]
    assert contract.validate_evaluation_coverage(block) == []
    assert block["verdict"] == "not_evaluable"
    assert block["not_evaluated_reasons"] == {"missing_data": 3}
    assert code == 1
    assert "ZERO_RESULT_REASON=incomplete_evaluation" in err
    assert "Evaluated: 0 / 3 symbols (not_evaluable); not evaluated: missing_data 3" in err
    assert "undetermined" in markdown
    assert "No Stocks Qualified" not in markdown


@pytest.fixture
def http_data(mod, monkeypatch):
    """Exercise the stable endpoint adapters, including failed HTTP requests."""
    income = [dict(row, date=f"{2025 - i}-12-31") for i, row in enumerate(_income())]
    income[4]["revenue"] = 1600  # Would turn growth negative if 2021 replaced 2022.
    data = {
        "company-screener": UNIVERSE[:1],
        "dividends": GOOD_DIVIDENDS["historical"],
        "historical-price-eod/full": _oversold(),
        "income-statement": income,
        "balance-sheet-statement": HEALTHY,
        "cash-flow-statement": [{"dividendsPaid": -200, "freeCashFlow": 800}],
        "key-metrics": [
            {"returnOnEquity": 0.25, "netProfitMargin": 0.22, "peRatio": 12, "pbRatio": 2}
        ],
    }

    def get(self, url, params=None, timeout=None):
        response = data[url.split("/stable/")[1]]
        status = response if isinstance(response, int) else 200
        return SimpleNamespace(status_code=status, text="fixture", json=lambda: response)

    monkeypatch.setattr(mod.requests.Session, "get", get)
    monkeypatch.setattr(mod.FMPClient, "RATE_LIMIT_DELAY", 0)
    return data


@pytest.mark.parametrize("bad_index", [None, 0, 1, 2, 3, 4])
def test_cli_income_window_keeps_original_positions(
    mod, monkeypatch, tmp_path, capsys, http_data, bad_index
):
    if bad_index is not None:
        http_data["income-statement"][bad_index] = None
    code, payload, markdown, err = _run_cli(mod, monkeypatch, tmp_path, capsys)
    assert code == 0
    assert "ZERO_RESULT_REASON" not in err
    assert "No Stocks Qualified" not in markdown
    (row,) = payload["stocks"]
    block = payload["evaluation_coverage"]
    if bad_index in (None, 4):
        assert row["revenue_cagr_3y"] == 7.72
        assert row["composite_score"] == 100
        assert block["verdict"] == "complete"
    else:
        assert row["revenue_cagr_3y"] is None and row["eps_cagr_3y"] is None
        assert row["evaluation_unavailable"] == {"revenue_eps_growth": "invalid_data"}
        assert block["not_evaluated_reasons"] == {"invalid_data": 1}
        assert block["verdict"] == "not_evaluable"
        assert "**Growth:** *not measured* (invalid_data)" in markdown


@pytest.mark.parametrize(("status", "reason"), [(503, "provider_error"), (402, "plan_gated")])
def test_cli_key_metrics_failure_keeps_score_and_reports_reason(
    mod, monkeypatch, tmp_path, capsys, http_data, status, reason
):
    http_data["key-metrics"] = status
    code, payload, markdown, err = _run_cli(mod, monkeypatch, tmp_path, capsys)
    assert code == 0
    assert "ZERO_RESULT_REASON" not in err
    (row,) = payload["stocks"]
    assert row["composite_score"] == 79
    assert row["evaluation_unavailable"] == {"key_metrics": reason}
    block = payload["evaluation_coverage"]
    assert block["verdict"] == "not_evaluable"
    assert block["not_evaluated_reasons"] == {reason: 1}
    assert f"**Key metrics:** *incomplete* ({reason})" in markdown
    assert "**Evaluated:** 0 / 1 symbols (not_evaluable)" in markdown


def test_unavailable_components_count_once_and_measured_rejection_still_counts(mod, contract, fake):
    fake.registry = {
        "screen": [_stock("BOTH"), _stock("REJECT")],
        "income": {
            "BOTH": {"error": "invalid statement"},
            "REJECT": [{"revenue": 1, "eps": 1}, *_income()[1:]],
        },
        "fail": {("metrics", symbol): HTTP_503 for symbol in ("BOTH", "REJECT")},
    }
    rows, block = _screen(mod, contract)
    assert [row["symbol"] for row in rows] == ["BOTH"]
    assert rows[0]["evaluation_unavailable"] == {
        "revenue_eps_growth": "invalid_data",
        "key_metrics": "provider_error",
    }
    assert block["verdict"] == "partial"
    assert block["not_evaluated_reasons"] == {"invalid_data": 1}


@pytest.mark.parametrize(
    ("metrics", "reason"),
    [
        ([], "missing_data"),
        ({"error": "unusable"}, "invalid_data"),
        ([None, {"roe": 0.25}], "invalid_data"),
        ([{"roe": 0, "netProfitMargin": 0, "peRatio": 12}], "missing_data"),
        ([{"roe": 0, "netProfitMargin": 0, "peRatio": 12, "pbRatio": "n/a"}], "invalid_data"),
    ],
)
def test_missing_or_invalid_score_inputs(mod, contract, fake, metrics, reason):
    fake.registry = {"screen": [_stock("A")], "metrics": {"A": metrics}}
    rows, block = _screen(mod, contract)
    assert rows[0]["evaluation_unavailable"] == {"key_metrics": reason}
    assert block["not_evaluated_reasons"] == {reason: 1}
