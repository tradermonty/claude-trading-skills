"""Coverage is additive evidence; legacy ranking and empty-run policy stay intact."""

import copy
import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import screen_dividend_stocks as mod


def _row(symbol, **extra):
    return {
        "symbol": symbol,
        "price": 20.0,
        "lastAnnualDividend": 1.0,
        "marketCap": 5e10,
        "sector": "Utilities",
        "industry": "Regulated Electric",
        **extra,
    }


def _income():
    return [
        {"revenue": r, "eps": e, "netIncome": r / 10}
        for r, e in zip((1300, 1200, 1100, 1000), (4.0, 3.6, 3.3, 3.0))
    ]


def _dividends(growth=1.08):
    return {
        "historical": [
            {
                "date": (date.today() - timedelta(days=30 + 91 * n)).isoformat(),
                "dividend": round(0.30 * growth ** (-(n * 91 / 365)), 5),
            }
            for n in range(22)
        ]
    }


@pytest.fixture
def market(monkeypatch):
    state = {
        "rows": [_row("AAA"), _row("BBB")],
        "overrides": {},
        "errors": {},
        "rate_at": None,
        "calls": [],
    }

    def get(client, endpoint, params=None):
        family, symbol = endpoint.split("/")[0], endpoint.rsplit("/", 1)[-1]
        state["calls"].append((family, symbol))
        client._last_error = None
        client._last_failure_kind = None
        if (family, symbol) == state["rate_at"]:
            client.rate_limit_reached = True
            client._last_error = "HTTP 429 daily rate limit"
            client._last_failure_kind = "http_429"
            return None
        error = state["errors"].get((family, symbol))
        if error:
            client._last_error, client._last_failure_kind = error
            return None
        defaults = {
            "stock-screener": state["rows"],
            "quote": [_row(symbol)],
            "profile": [{"sector": "Utilities", "industry": "Regulated Electric"}],
            "ratios": [{"priceToEarningsRatio": 12.0, "priceToBookRatio": 1.4}],
            "income-statement": _income(),
            "balance-sheet-statement": [
                {
                    "totalDebt": 50,
                    "totalStockholdersEquity": 100,
                    "totalCurrentAssets": 200,
                    "totalCurrentLiabilities": 100,
                }
            ],
            "cash-flow-statement": [
                {
                    "dividendsPaid": -40,
                    "operatingCashFlow": 300,
                    "capitalExpenditure": -100,
                    "netIncome": 60,
                    "depreciationAndAmortization": 40,
                }
            ],
            "key-metrics": [{"roe": 0.15}],
            "historical-price-full": _dividends(),
            "prices": [{"close": 70 + i} for i in range(30)],
        }
        value = state["overrides"].get((family, symbol), defaults.get(family))
        return copy.deepcopy(value(client) if callable(value) else value)

    monkeypatch.setattr(mod.FMPClient, "_get", get)
    monkeypatch.setattr(
        mod.FMPClient,
        "get_historical_prices",
        lambda self, symbol, days=30: get(self, "prices/" + symbol),
    )
    return state


def _run(**kwargs):
    stats = {}
    result = mod.screen_value_dividend_stocks("fixture-only", stats=stats, **kwargs)
    assert "evaluation_coverage" in stats
    return result, stats["evaluation_coverage"]


def _assert(block, size, evaluated, reasons):
    path = Path(__file__).resolve().parents[4] / "scripts/evaluation_coverage.py"
    spec = importlib.util.spec_from_file_location("coverage_contract", path)
    contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contract)
    assert contract.validate_evaluation_coverage(block) == []
    assert block["universe_size"] == size
    assert block["evaluated"] == evaluated
    assert block["not_evaluated_reasons"] == reasons


def test_shared_helper_is_byte_identical():
    root = Path(__file__).resolve().parents[4]
    assert (root / "scripts/evaluation_coverage.py").read_bytes() == (
        root / "skills/value-dividend-screener/scripts/evaluation_coverage.py"
    ).read_bytes()


@pytest.mark.parametrize("finviz", [False, True])
def test_complete_and_top_independent(market, finviz):
    results, block = _run(top_n=1, finviz_symbols={"AAA", "BBB"} if finviz else None)
    assert len(results) == 1
    _assert(block, 2, 2, {})
    assert "evaluation_unavailable" not in results[0]


def test_raw_unique_universe_includes_cap_and_rejection(market):
    market["rows"] = [
        _row("AAA", marketCap=1000),
        _row("BBB", lastAnnualDividend=0),
        _row("CCC", marketCap=500),
        _row("AAA", marketCap=1),
    ]
    results, block = _run(max_candidates=1)
    assert [r["symbol"] for r in results] == ["AAA"]
    _assert(block, 3, 2, {"candidate_limit": 1})


def test_duplicate_cap_does_not_overwrite_measured_rejection(market):
    market["rows"] = [
        _row("AAA", lastAnnualDividend=0, marketCap=1),
        _row("BBB", marketCap=1000),
        _row("AAA", marketCap=500),
    ]
    _, block = _run(max_candidates=1)
    _assert(block, 2, 2, {})


@pytest.mark.parametrize("finviz,family", [(False, "ratios"), (False, "prices"), (True, "quote")])
def test_all_fetches_fail_keeps_declared_members(market, finviz, family):
    for symbol in ("AAA", "BBB"):
        market["errors"][(family, symbol)] = ("HTTP 500 fixture", "http_5xx")
    results, block = _run(finviz_symbols={"AAA", "BBB"} if finviz else None)
    assert results == []
    _assert(block, 2, 0, {"provider_error": 2})


def test_partial_history_failure(market):
    market["errors"][("prices", "BBB")] = ("transport fixture", "transport")
    results, block = _run()
    assert [r["symbol"] for r in results] == ["AAA"]
    _assert(block, 2, 1, {"provider_error": 1})


@pytest.mark.parametrize("finviz", [False, True])
def test_nonfinite_derived_yield_keeps_row_but_is_not_evaluated(market, finviz):
    market["rows"] = [_row("AAA", price=1e-308)]
    market["overrides"][("quote", "AAA")] = [_row("AAA", price=1e-308)]
    result, block = _run(finviz_symbols={"AAA"} if finviz else None)
    assert len(result) == 1
    assert result[0]["evaluation_unavailable"]["dividend_yield"] == "invalid_data"
    _assert(block, 1, 0, {"invalid_data": 1})


@pytest.mark.parametrize(
    "field,missing", [("revenue", True), ("revenue", False), ("eps", True), ("eps", False)]
)
def test_missing_growth_is_not_a_measured_rejection(market, field, missing):
    market["rows"] = [_row("AAA")]
    rows = _income()
    for index, row in enumerate(rows):
        if missing:
            row.pop(field)
        else:
            row[field] = index + 1
    market["overrides"][("income-statement", "AAA")] = rows
    results, block = _run()
    assert results == []
    _assert(block, 1, 0 if missing else 1, {"missing_data": 1} if missing else {})


@pytest.mark.parametrize("field,component", [("revenue", "revenue_growth"), ("eps", "eps_growth")])
@pytest.mark.parametrize("value", [0.0, float("nan")])
def test_retained_growth_fallback_needs_usable_cagr(market, field, component, value):
    market["rows"] = [_row("AAA")]
    rows = _income()
    rows[3][field] = value
    market["overrides"][("income-statement", "AAA")] = rows
    result, block = _run()
    if result:
        assert result[0]["evaluation_unavailable"][component] == "invalid_data"
    _assert(block, 1, 0, {"invalid_data": 1})


def test_finite_dividend_rejection_overrides_irrelevant_failure(market):
    market["rows"] = [_row("AAA")]
    market["overrides"][("historical-price-full", "AAA")] = _dividends(1.02)
    market["errors"][("cash-flow-statement", "AAA")] = ("HTTP 500 fixture", "http_5xx")
    results, block = _run()
    assert results == []
    _assert(block, 1, 1, {})


@pytest.mark.parametrize(
    "family,body,component,reason",
    [
        ("key-metrics", [{"roe": None}], "quality", "missing_data"),
        ("key-metrics", [{"roe": float("nan")}], "quality", "invalid_data"),
        ("balance-sheet-statement", [], "financial_health", "missing_data"),
        ("cash-flow-statement", [], "sustainability", "missing_data"),
    ],
)
def test_ranked_fallback_rows_are_kept_but_unavailable(market, family, body, component, reason):
    market["rows"] = [_row("AAA")]
    market["overrides"][(family, "AAA")] = body
    results, block = _run()
    assert len(results) == 1
    assert results[0]["evaluation_unavailable"][component] == reason
    _assert(block, 1, 0, {reason: 1})


def test_earlier_failure_survives_later_successes(market):
    market["rows"] = [_row("AAA")]
    market["errors"][("cash-flow-statement", "AAA")] = ("HTTP 500 secret-fixture", "http_5xx")
    results, block = _run()
    assert results[0]["evaluation_unavailable"]["sustainability"] == "provider_error"
    _assert(block, 1, 0, {"provider_error": 1})
    assert "secret-fixture" not in json.dumps(block)


def test_history_breaker_skip_does_not_reuse_unrelated_error(market):
    market["rows"] = [_row("AAA")]

    def skipped(client):
        client._skipped_symbols = ["https://provider/history:AAA"]
        client._last_error, client._last_failure_kind = "unrelated invalid JSON", "invalid_json"
        return None

    market["overrides"][("prices", "AAA")] = skipped
    result, block = _run()
    assert result == []
    _assert(block, 1, 0, {"provider_error": 1})


@pytest.mark.parametrize("ratio", [None, float("nan")])
def test_finviz_valuation_is_required_without_becoming_a_filter(market, ratio):
    market["overrides"][("ratios", "AAA")] = [
        {"priceToEarningsRatio": ratio, "priceToBookRatio": 1.4}
    ]
    results, block = _run(finviz_symbols={"AAA"})
    assert len(results) == 1
    reason = "missing_data" if ratio is None else "invalid_data"
    assert results[0]["evaluation_unavailable"]["valuation"] == reason
    _assert(block, 1, 0, {reason: 1})


def test_finviz_observed_high_ratios_keep_existing_row(market):
    market["overrides"][("ratios", "AAA")] = [
        {"priceToEarningsRatio": 99.0, "priceToBookRatio": 9.0}
    ]
    results, block = _run(finviz_symbols={"AAA"})
    assert len(results) == 1 and results[0]["pe_ratio"] == 99.0
    _assert(block, 1, 1, {})


def test_missing_profile_is_not_evidence_of_non_reit(market):
    market["rows"] = [_row("AAA", industry="")]
    results, block = _run()
    assert results[0]["evaluation_unavailable"]["reit_classification"] == "missing_data"
    _assert(block, 1, 0, {"missing_data": 1})


def test_reit_ffo_does_not_require_fcf_inputs(market):
    market["rows"] = [_row("AAA", industry="REIT - Retail")]
    market["overrides"][("cash-flow-statement", "AAA")] = [
        {"dividendsPaid": -40, "netIncome": 60, "depreciationAndAmortization": 40}
    ]
    results, block = _run()
    assert results[0]["sustainability_basis"] == "FFO"
    _assert(block, 1, 1, {})


def test_rate_stop_classifies_current_and_unstarted(market):
    market["rate_at"] = ("income-statement", "AAA")
    results, block = _run()
    assert results == []
    _assert(block, 2, 0, {"not_requested": 1, "rate_limited": 1})
    assert ("income-statement", "BBB") not in market["calls"]


def test_ratios_rate_stop_does_not_relabel_unstarted_survivor(market):
    market["rows"] = [
        _row(s, marketCap=1000 - i) for i, s in enumerate(("AAA", "BBB", "CCC", "DDD"))
    ]
    market["rate_at"] = ("ratios", "BBB")
    results, block = _run(max_candidates=3)
    assert results == []
    _assert(block, 4, 0, {"candidate_limit": 1, "not_requested": 2, "rate_limited": 1})
    assert ("income-statement", "AAA") not in market["calls"]


def test_finviz_enrichment_stop_keeps_survivor_unstarted(market):
    market["rate_at"] = ("quote", "BBB")
    results, block = _run(finviz_symbols=("AAA", "BBB"))
    assert results == []
    _assert(block, 2, 0, {"not_requested": 1, "rate_limited": 1})


@pytest.mark.parametrize("family", ["stock-screener", "ratios", "income-statement"])
def test_plan_restricted_exception_still_exports_coverage(market, family):
    symbols = ("stock-screener",) if family == "stock-screener" else ("AAA", "BBB")
    for symbol in symbols:
        market["errors"][(family, symbol)] = (
            "HTTP 402 not available under your current subscription",
            "http_4xx",
        )
    stats = {}
    with pytest.raises(mod.FMPPlanRestrictedError):
        mod.screen_value_dividend_stocks("fixture-only", stats=stats)
    _assert(
        stats["evaluation_coverage"],
        0 if family == "stock-screener" else 2,
        0,
        {} if family == "stock-screener" else {"plan_gated": 2},
    )


@pytest.mark.parametrize("universe", [None, []])
def test_empty_or_failed_universe_does_not_invent_a_member(market, universe):
    market["rows"] = universe
    result, block = _run()
    assert result == []
    _assert(block, 0, 0, {})


@pytest.mark.parametrize("identity", [None, "OTHER", " ", 123])
def test_finviz_quote_identity_uses_requested_members(market, identity):
    row = _row(identity)
    if identity is None:
        row.pop("symbol")
    market["overrides"][("quote", "AAA")] = [row]
    results, block = _run(finviz_symbols={"AAA"})
    _assert(block, 1, 0, {"invalid_data": 1})
    assert not results
    assert market["calls"] == [("quote", "AAA")]


@pytest.mark.parametrize("top_n", [1, 5])
@pytest.mark.parametrize("symbols", [("AAA", "BBB"), ("BBB", "AAA")])
def test_wrong_quote_cannot_displace_genuine_match(market, symbols, top_n):
    market["overrides"][("quote", "AAA")] = [_row("BBB", name="wrong")]
    results, block = _run(finviz_symbols=symbols, top_n=top_n)
    _assert(block, 2, 1, {"invalid_data": 1})
    assert [row["symbol"] for row in results] == ["BBB"]
    assert market["calls"].count(("income-statement", "BBB")) == 1
    assert ("profile", "AAA") not in market["calls"]
    assert ("ratios", "AAA") not in market["calls"]


def test_normalized_quote_uses_requested_ticker(market):
    market["overrides"][("quote", "AAA")] = [_row(" aaa ")]
    results, block = _run(finviz_symbols={"AAA"})
    _assert(block, 1, 1, {})
    assert results[0]["symbol"] == "AAA"


def test_profile_success_only_resolves_its_own_prior_failure(market):
    market["overrides"][("quote", "AAA")] = [_row("AAA", sector=None, industry="")]
    attempts = []

    def profile(client):
        attempts.append(1)
        if len(attempts) == 1:
            client._last_error, client._last_failure_kind = "HTTP 500", "http_5xx"
            return None
        return [{"sector": "Utilities", "industry": "Regulated Electric"}]

    market["overrides"][("profile", "AAA")] = profile
    result, block = _run(finviz_symbols={"AAA"})
    assert len(attempts) == 2 and len(result) == 1
    _assert(block, 1, 1, {})


def test_ratios_success_does_not_resolve_profile_failure(market):
    market["overrides"][("quote", "AAA")] = [_row("AAA", sector=None, industry="")]
    market["errors"][("profile", "AAA")] = ("HTTP 500", "http_5xx")
    result, block = _run(finviz_symbols={"AAA"})
    assert result[0]["evaluation_unavailable"]["reit_classification"] == "provider_error"
    _assert(block, 1, 0, {"provider_error": 1})


@pytest.mark.parametrize("industry", ["N/A", " unknown ", "UNKNOWN", "n/a"])
def test_industry_placeholder_does_not_prove_non_reit(market, industry):
    market["rows"] = [_row("AAA", industry=industry)]
    result, block = _run()
    assert result[0]["evaluation_unavailable"]["reit_classification"] == "missing_data"
    _assert(block, 1, 0, {"missing_data": 1})


@pytest.mark.parametrize(
    "cash",
    [
        {"dividendsPaid": 0},
        {
            "dividendsPaid": -40,
            "netIncome": 60,
            "depreciationAndAmortization": 40,
            "operatingCashFlow": 1,
            "capitalExpenditure": -100,
        },
    ],
)
def test_reit_does_not_require_unused_cashflow_inputs(market, cash):
    market["rows"] = [_row("AAA", industry="REIT - Retail")]
    market["overrides"][("cash-flow-statement", "AAA")] = [cash]
    result, block = _run()
    assert len(result) == 1
    _assert(block, 1, 1, {})


def test_measured_high_payout_proves_zero_bonus_without_fcf(market):
    market["rows"] = [_row("AAA")]
    market["overrides"][("cash-flow-statement", "AAA")] = [{"dividendsPaid": -400}]
    result, block = _run()
    assert result[0]["payout_ratio"] >= 80 and result[0]["sustainability_bonus"] == 0
    _assert(block, 1, 1, {})


def test_main_json_preserves_provenance_and_prints_coverage(market, monkeypatch, tmp_path, capsys):
    out = tmp_path / "coverage.json"
    monkeypatch.setattr(
        "sys.argv",
        ["screen_dividend_stocks.py", "--fmp-api-key", "fixture-only", "--output", str(out)],
    )
    mod.main()
    payload = json.loads(out.read_text())
    _assert(payload["evaluation_coverage"], 2, 2, {})
    assert "data_provenance" in payload
    assert "2 / 2" in capsys.readouterr().err


def test_empty_legacy_quiet_day_keeps_no_report_but_is_undetermined(
    market, monkeypatch, tmp_path, capsys
):
    for symbol in ("AAA", "BBB"):
        market["overrides"][("income-statement", symbol)] = [{"revenue": 100.0}]
    out = tmp_path / "none.json"
    monkeypatch.setattr(
        "sys.argv",
        ["screen_dividend_stocks.py", "--fmp-api-key", "fixture-only", "--output", str(out)],
    )
    mod.main()
    assert not out.exists()
    err = capsys.readouterr().err
    assert "ZERO_RESULT_REASON=all_candidates_rejected" in err
    assert "undetermined" in err and "0 / 2" in err
