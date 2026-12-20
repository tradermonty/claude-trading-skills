"""evaluation_coverage for the CANSLIM screener (#923, the #711 rollout's second step).

main() runs on a fake FMP session that serves the market data (^GSPC, ^VIX) and
answers every stock request the same way, so the report must say how many of
the requested symbols were evaluated instead of reading like a quiet day.
"""

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import fmp_client
import pytest
import screen_canslim

SCRIPTS = Path(__file__).resolve().parents[1]
SYMBOLS = [f"S{i:03d}" for i in range(20)]
MARKET = ("^GSPC", "^VIX")


def _contract():
    spec = importlib.util.spec_from_file_location(
        "canslim_cov_contract", SCRIPTS / "evaluation_coverage.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _bars():
    rows, d = [], date.today()
    while len(rows) < 300:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            rows.append(
                {
                    "symbol": "^GSPC",
                    "date": d.isoformat(),
                    "open": 5000,
                    "high": 5010,
                    "low": 4990,
                    "close": 5000 + len(rows) % 7,
                    "volume": 1_000_000,
                }
            )
    return rows


class _Resp:
    def __init__(self, payload=None, status=200, text=""):
        self.payload, self.status_code, self.text = payload, status, text

    def json(self):
        return self.payload


class _Session:
    def __init__(self, stock_answer):
        self.headers = {}
        self.stock_calls = 0
        self._stock_answer = stock_answer
        self._bars = _bars()

    def get(self, url, params=None, timeout=None):
        blob = url + " " + json.dumps(params or {})
        if any(m in blob for m in MARKET):
            if "quote" in url:
                return _Resp(
                    [
                        {
                            "symbol": "^GSPC",
                            "price": 5000.0,
                            "changesPercentage": 0.4,
                            "change": 20,
                            "yearHigh": 5100,
                            "yearLow": 4100,
                            "priceAvg50": 4950,
                            "priceAvg200": 4800,
                            "volume": 1,
                        }
                    ]
                )
            return _Resp(self._bars)
        self.stock_calls += 1
        return self._stock_answer(url, blob)

    def close(self):
        pass


def _run(monkeypatch, tmp_path, stock_answer, extra_args=(), market_answer=None):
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
        code = exc.code or 0
    (js,) = tmp_path.glob("*.json")
    (md,) = tmp_path.glob("*.md")
    report = json.loads(js.read_text())
    # Exit 1 is allowed only for the empty-ranking data failure; its reports are still written.
    assert code == (1 if not report["results"] else 0), f"main() exited {code}"
    return report, md.read_text(), session


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda *_: _Resp(status=402, text="Restricted Endpoint"), "plan_gated"),
        (lambda *_: _Resp([]), "missing_data"),
        (lambda *_: _Resp(status=500, text="boom"), "provider_error"),
    ],
)
def test_all_stock_fetches_fail_is_not_evaluable(monkeypatch, tmp_path, answer, reason):
    payload, md, _ = _run(monkeypatch, tmp_path, answer)
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert coverage["verdict"] == "not_evaluable"
    assert coverage["universe_size"] == len(SYMBOLS)
    assert coverage["not_evaluated_reasons"] == {reason: len(SYMBOLS)}
    assert "**Evaluation coverage:** 0/20 evaluated (not_evaluable)" in md
    assert f"**Not evaluated:** {reason}: 20." in md
    assert "**Result undetermined**" in md


def test_daily_limit_stop_counts_every_unfetched_symbol_as_rate_limited(monkeypatch, tmp_path):
    payload, md, session = _run(monkeypatch, tmp_path, lambda *_: _Resp(status=429))
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert coverage["not_evaluated_reasons"] == {"rate_limited": len(SYMBOLS)}
    assert session.stock_calls < len(SYMBOLS)  # the client stopped asking
    assert "**Not evaluated:** rate_limited: 20." in md


def _analyze_first(n, monkeypatch):
    """The first n symbols reach a ranking; the rest go through the real analysis."""
    from test_canslim_coverage import make_result

    real = screen_canslim.analyze_stock

    def fake(symbol, *args, **kwargs):
        if symbol in SYMBOLS[:n]:
            return make_result(symbol)
        return real(symbol, *args, **kwargs)

    monkeypatch.setattr(screen_canslim, "analyze_stock", fake)


def test_some_stocks_plan_gated_is_partial_and_undetermined(monkeypatch, tmp_path):
    _analyze_first(5, monkeypatch)
    payload, md, _ = _run(monkeypatch, tmp_path, lambda *_: _Resp(status=402, text="Restricted"))
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert (coverage["evaluated"], coverage["verdict"]) == (5, "partial")
    assert coverage["not_evaluated_reasons"] == {"plan_gated": 15}
    assert "**Evaluation coverage:** 5/20 evaluated (partial)" in md
    assert "**Result undetermined**" in md


def test_every_stock_ranked_is_complete_with_no_caveat(monkeypatch, tmp_path):
    _analyze_first(len(SYMBOLS), monkeypatch)
    payload, md, _ = _run(monkeypatch, tmp_path, lambda *_: _Resp(status=402))
    coverage = payload["evaluation_coverage"]
    assert (coverage["evaluated"], coverage["verdict"]) == (20, "complete")
    assert coverage["not_evaluated_reasons"] == {}
    assert "**Evaluation coverage:** 20/20 evaluated (complete)" in md
    assert "Not evaluated" not in md and "undetermined" not in md


def test_a_reason_is_never_carried_over_from_the_previous_symbol(monkeypatch, tmp_path):
    """S001's empty profile must read missing_data, not S000's plan_gated."""

    def answer(url, blob):
        if '"S001"' in blob or "/S001" in url:
            return _Resp([])
        return _Resp(status=402, text="Restricted")

    payload, _, _ = _run(monkeypatch, tmp_path, answer)
    assert payload["evaluation_coverage"]["not_evaluated_reasons"] == {
        "missing_data": 1,
        "plan_gated": 19,
    }


@pytest.fixture(autouse=True)
def no_live_finviz(monkeypatch):
    from calculators import institutional_calculator

    monkeypatch.setattr(institutional_calculator, "FINVIZ_AVAILABLE", False)


def _valid_answer(url, blob):
    """Real client payloads; calculators and scoring stay unpatched."""
    import re

    match = re.search(r"S[0-9]{3}", blob)
    symbol = match.group() if match else "SPY"
    if "profile" in url:
        return _Resp([{"symbol": symbol, "companyName": symbol, "mktCap": 1e9, "price": 100}])
    if "quote" in url:
        return _Resp(
            [
                {
                    "symbol": symbol,
                    "price": 100,
                    "yearHigh": 110,
                    "yearLow": 50,
                    "volume": 1_000_000,
                    "avgVolume": 900_000,
                }
            ]
        )
    if "income-statement" in url:
        return _Resp(
            [
                {"date": f"{2026 - i}-01-01", "eps": 8 - i * 0.5, "revenue": 1e9 - i * 1e7}
                for i in range(8)
            ]
        )
    if "historical" in url:
        bars = [
            dict(row, symbol=symbol, open=100, close=98 if i % 2 else 102)
            for i, row in enumerate(_bars())
        ]
        return _Resp(bars if "/stable/" in url else {"symbol": symbol, "historical": bars})
    if "symbol-positions-summary" in url:
        return _Resp([{"investorsHolding": 200, "ownershipPercent": 65}])
    if "extract-analytics" in url:
        return _Resp([{"investorName": "FUND", "sharesNumber": 1000}])
    return _Resp([])


def _assert_coverage(payload, md, evaluated, reasons):
    coverage = payload["evaluation_coverage"]
    assert _contract().validate_evaluation_coverage(coverage) == []
    assert coverage["evaluated"] == evaluated
    assert coverage["not_evaluated_reasons"] == reasons
    assert ("**Result undetermined**" in md) == (evaluated < len(SYMBOLS))


def _stable_volume_answer(url, blob):
    """Stable quotes omit avgVolume; history supplies the measured reference."""
    response = _valid_answer(url, blob)
    if "quote" in url:
        response.payload[0].pop("avgVolume")
        response.payload[0].update(price=110, yearHigh=110, volume=2_000_000)
    if "historical" in url:
        rows = (
            response.payload
            if isinstance(response.payload, list)
            else response.payload["historical"]
        )
        for row in rows:
            row["volume"] = 900_000
        rows[0]["volume"] = 9e9  # excluded from the reference, not self-confirming
    return response


def test_stable_volume_breakout_uses_existing_history_request(monkeypatch, tmp_path):
    history_calls = []

    def answer(url, blob):
        if "historical" in url:
            history_calls.append(_history_days(url, blob))
        return _stable_volume_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 20, {})
    assert history_calls.count(90) == 20
    assert history_calls.count(365) == 20
    assert len(history_calls) == 40
    for row in payload["results"]:
        assert row["n_component"]["score"] == 100
        assert row["n_component"]["avg_volume"] == 900_000
        assert row["evaluation_unavailable"] == {}


def test_missing_annual_revenue_is_partial_without_a_penalty(monkeypatch, tmp_path):
    def answer(url, blob):
        response = _valid_answer(url, blob)
        if "S000" in blob and "income-statement" in url and '"annual"' in blob:
            for row, eps in zip(response.payload, (8, 4, 2, 1)):
                row.update(eps=eps, revenue=eps * 100)
            response.payload[2].pop("revenue")
        return response

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {"missing_data": 1})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert row["a_component"]["score"] == 100
    assert row["a_component"]["revenue_cagr_3yr"] is None
    assert row["evaluation_unavailable"] == {"A": "missing_data"}
    assert "Revenue validation unavailable" in md


def test_unmeasured_current_volume_is_explicit_in_both_reports(monkeypatch, tmp_path):
    def answer(url, blob):
        response = _stable_volume_answer(url, blob)
        if "S000" in blob and "quote" in url:
            response.payload[0]["volume"] = None
        return response

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {"missing_data": 1})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert row["n_component"]["breakout_detected"] is None
    assert row["evaluation_unavailable"] == {"N": "missing_data"}
    assert "Unavailable: Current volume unavailable; breakout unknown" in md
    json.dumps(payload, allow_nan=False)


def test_short_reference_for_every_stock_is_not_evaluable(monkeypatch, tmp_path):
    def answer(url, blob):
        response = _stable_volume_answer(url, blob)
        if "historical" in url and _history_days(url, blob) == 90:
            response.payload = response.payload[:50]
        return response

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 0, {"missing_data": 20})
    assert payload["evaluation_coverage"]["verdict"] == "not_evaluable"
    assert all(row["n_component"]["breakout_detected"] is None for row in payload["results"])


@pytest.mark.parametrize(
    "status,reason", [(402, "plan_gated"), (429, "rate_limited"), (500, "provider_error")]
)
@pytest.mark.parametrize("quote_average", [False, True])
def test_failed_reference_preserves_its_reason_only_when_required(
    monkeypatch, tmp_path, status, reason, quote_average
):
    def answer(url, blob):
        if "historical" in url and _history_days(url, blob) == 90:
            return _Resp([], status=status)
        response = _stable_volume_answer(url, blob)
        if "quote" in url and quote_average:
            response.payload[0]["avgVolume"] = 900_000
        return response

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 0, {reason: 20})
    first = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert first["evaluation_unavailable"]["S"] == reason
    if quote_average:
        assert "N" not in first["evaluation_unavailable"]
        assert first["n_component"]["score"] == 100
    else:
        assert first["evaluation_unavailable"]["N"] == reason
        assert first["n_component"]["breakout_detected"] is None


def test_bad_current_volume_never_inherits_history_plan_error(monkeypatch, tmp_path):
    def answer(url, blob):
        if "S000" in blob and "historical" in url and _history_days(url, blob) == 90:
            return _Resp([], status=402)
        response = _stable_volume_answer(url, blob)
        if "S000" in blob and "quote" in url:
            response.payload[0]["volume"] = None
        return response

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {"missing_data": 1})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert row["evaluation_unavailable"] == {"N": "missing_data", "S": "plan_gated"}


@pytest.mark.parametrize("extra_args", [(), ("--disable-rs",)])
def test_real_inputs_complete_in_configured_screen(monkeypatch, tmp_path, extra_args):
    payload, md, _ = _run(monkeypatch, tmp_path, _valid_answer, extra_args)
    _assert_coverage(payload, md, 20, {})
    assert all(row["evaluation_unavailable"] == {} for row in payload["results"])


@pytest.mark.parametrize(
    "status,reason", [(402, "plan_gated"), (500, "provider_error"), (200, "missing_data")]
)
def test_all_post_profile_inputs_unavailable_are_not_complete(
    monkeypatch, tmp_path, status, reason
):
    def answer(url, blob):
        if "profile" in url or "quote" in url:
            return _valid_answer(url, blob)
        return _Resp([], status=status)

    payload, md, _ = _run(monkeypatch, tmp_path, answer)
    _assert_coverage(payload, md, 0, {reason: 20})
    assert payload["results"]  # historical score compatibility is preserved
    assert all(
        set(row["evaluation_unavailable"]) == {"C", "A", "S", "L", "I"}
        for row in payload["results"]
    )
    assert "ranked rows may retain fallback scores" in md


@pytest.mark.parametrize("component", ["C", "A", "S", "L", "I", "N"])
def test_one_component_missing_on_one_stock_stays_partial(monkeypatch, tmp_path, component):
    def answer(url, blob):
        if "S000" in blob:
            failed = (
                (component == "C" and "income-statement" in url and '"quarter"' in blob)
                or (component == "A" and "income-statement" in url and '"annual"' in blob)
                or (
                    component in ("S", "L")
                    and "historical" in url
                    and _history_days(url, blob) == (90 if component == "S" else 365)
                )
                or (component == "I" and ("institutional" in url or "extract-analytics" in url))
            )
            if failed:
                return _Resp([], status=402)
            if component == "N" and "quote" in url:
                result = _valid_answer(url, blob)
                result.payload[0].pop("yearHigh")
                return result
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer)
    reason = "missing_data" if component == "N" else "plan_gated"
    _assert_coverage(payload, md, 19, {reason: 1})
    incomplete = [r for r in payload["results"] if r["symbol"] == "S000"]
    # S000 may fall outside default --top; all 20 still participate in coverage.
    if incomplete:
        assert component in incomplete[0]["evaluation_unavailable"]


@pytest.mark.parametrize("eps", [-1, 0.0])
def test_short_earnings_is_unavailable_but_measured_nonpositive_eps_is_evaluated(
    monkeypatch, tmp_path, eps
):
    def answer(url, blob):
        result = _valid_answer(url, blob)
        if "income-statement" in url and '"annual"' in blob:
            if "S000" in blob:
                result.payload = result.payload[:2]
            if "S001" in blob:
                result.payload[0]["eps"] = eps
        return result

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {"missing_data": 1})
    rows = {r["symbol"]: r for r in payload["results"]}
    assert rows["S000"]["evaluation_unavailable"] == {"A": "missing_data"}
    assert rows["S001"]["evaluation_unavailable"] == {}
    assert rows["S001"]["a_component"]["score"] == 0


def test_successful_finviz_recovery_counts_as_evaluated(monkeypatch, tmp_path):
    from calculators import institutional_calculator

    class Finviz:
        def __init__(self, **kwargs):
            pass

        def get_institutional_ownership(self, symbol):
            return {"inst_own_pct": 65}

    monkeypatch.setattr(institutional_calculator, "FINVIZ_AVAILABLE", True)
    monkeypatch.setattr(institutional_calculator, "FinvizStockClient", Finviz)

    def answer(url, blob):
        if "institutional" in url or "extract-analytics" in url:
            return _Resp(status=402)
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer)
    _assert_coverage(payload, md, 20, {})
    assert all(r["i_component"]["data_source"] == "Finviz" for r in payload["results"])


def test_missing_market_history_affects_every_stock(monkeypatch, tmp_path):
    def market(url, params):
        if (params.get("symbol") == "^GSPC" or "^GSPC" in url) and "historical" in url:
            return _Resp(status=402)
        return None

    payload, md, _ = _run(monkeypatch, tmp_path, _valid_answer, ("--disable-rs",), market)
    _assert_coverage(payload, md, 0, {"plan_gated": 20})
    assert all(r["evaluation_unavailable"] == {"M": "plan_gated"} for r in payload["results"])


def test_missing_custom_benchmark_does_not_hide_absolute_fallback(monkeypatch, tmp_path):
    def answer(url, blob):
        if "SPY" in blob and "historical" in url:
            return _Resp(status=402)
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--rs-benchmark", "SPY"))
    _assert_coverage(payload, md, 0, {"plan_gated": 20})
    assert all(r["evaluation_unavailable"] == {"L": "plan_gated"} for r in payload["results"])


def test_short_benchmark_absolute_fallback_is_not_complete(monkeypatch, tmp_path):
    """60 benchmark bars beside 300 stock bars: L is scored on the penalized absolute
    path although the 365-day benchmark return exists (#959 review, 2026-12-08)."""

    def answer(url, blob):
        result = _valid_answer(url, blob)
        if "SPY" in blob and "historical" in url:
            if isinstance(result.payload, dict):
                result.payload["historical"] = result.payload["historical"][:60]
            else:
                result.payload = result.payload[:60]
        return result

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--rs-benchmark", "SPY", "--top", "20"))
    _assert_coverage(payload, md, 0, {"missing_data": 20})
    assert "ranked rows may retain fallback scores" in md
    for row in payload["results"]:
        assert row["evaluation_unavailable"] == {"L": "missing_data"}
        assert row["l_component"]["sp500_52w_performance"] is not None
        assert row["l_component"]["rs_scoring_path"] == "weighted_absolute"


def test_short_stock_history_scored_against_the_benchmark_is_complete(monkeypatch, tmp_path):
    """60 stock bars fill no period window, but the 365-day return is still measured
    against the benchmark (legacy relative path), so L is evaluated."""

    def answer(url, blob):
        result = _valid_answer(url, blob)
        if "historical" in url and "S0" in blob and _history_days(url, blob) == 365:
            if isinstance(result.payload, dict):
                result.payload["historical"] = result.payload["historical"][:60]
            else:
                result.payload = result.payload[:60]
        return result

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 20, {})
    assert all(r["l_component"]["rs_scoring_path"] == "legacy_relative" for r in payload["results"])


def _history_days(url, blob):
    """Recover requested days from stable windows or legacy timeseries."""
    import re

    match = re.search(r'"timeseries": (\d+)', blob)
    if match:
        return int(match.group(1))
    start = re.search(r'"from": "([0-9-]+)"', blob)
    end = re.search(r'"to": "([0-9-]+)"', blob)
    return (date.fromisoformat(end.group(1)) - date.fromisoformat(start.group(1))).days // 2


def test_history_circuit_breaker_preserves_plan_restriction_reason(monkeypatch, tmp_path):
    def answer(url, blob):
        return _Resp(status=402) if "historical" in url else _valid_answer(url, blob)

    payload, md, session = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 0, {"plan_gated": 20})
    assert all(
        r["evaluation_unavailable"] == {"S": "plan_gated", "L": "plan_gated"}
        for r in payload["results"]
    )
    assert (
        session.stock_calls < 20 * 8
    )  # breaker skips calls; later annual successes reset _last_error


def test_missing_holder_count_marks_i_unavailable_and_preserves_names_ownership(
    monkeypatch, tmp_path
):
    def answer(url, blob):
        if "symbol-positions-summary" in url and "S000" in blob:
            return _Resp([{"ownershipPercent": 65}])
        if "extract-analytics" in url and "S000" in blob:
            return _Resp(
                [
                    {
                        "investorName": "Berkshire Hathaway",
                        "sharesNumber": 1000,
                        "changeInSharesNumber": 0,
                    }
                ]
            )
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {"missing_data": 1})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    result = row["i_component"]
    assert result["num_holders"] is None
    assert result["holder_count_error"] == "missing_data"
    assert result["ownership_pct"] == 65
    assert result["superinvestor_present"] is True
    assert result["superinvestors"] == ["Berkshire Hathaway"]
    assert result["total_shares_held"] == 1000
    assert result["score"] == 0
    assert "0 holders" not in result["interpretation"]
    assert "holder count unavailable" in result["interpretation"]
    assert row["evaluation_unavailable"] == {"I": "missing_data"}
    assert "holders unavailable" in md


@pytest.mark.parametrize(
    ("raw_count", "reason"),
    [
        (None, "missing_data"),
        ("200", "invalid_data"),
        (True, "invalid_data"),
        (200.5, "invalid_data"),
        (-1, "invalid_data"),
    ],
)
def test_null_or_malformed_holder_count_is_unavailable(monkeypatch, tmp_path, raw_count, reason):
    def answer(url, blob):
        if "symbol-positions-summary" in url and "S000" in blob:
            return _Resp([{"investorsHolding": raw_count, "ownershipPercent": 65}])
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {reason: 1})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert row["i_component"]["num_holders"] is None
    assert row["i_component"]["holder_count_error"] == reason
    assert row["i_component"]["ownership_pct"] == 65
    assert row["evaluation_unavailable"] == {"I": reason}


def test_malformed_count_reason_wins_over_names_page_reason(monkeypatch, tmp_path):
    def answer(url, blob):
        if "symbol-positions-summary" in url and "S000" in blob:
            return _Resp([{"investorsHolding": "200", "ownershipPercent": 65}])
        if "extract-analytics" in url and "S000" in blob:
            return _Resp([])
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 19, {"invalid_data": 1})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert row["i_component"]["num_holders"] is None
    assert row["i_component"]["holder_count_error"] == "invalid_data"
    assert row["evaluation_unavailable"] == {"I": "invalid_data"}


def test_genuine_zero_holder_count_with_empty_page_is_measured(monkeypatch, tmp_path):
    def answer(url, blob):
        if "symbol-positions-summary" in url and "S000" in blob:
            return _Resp([{"investorsHolding": 0, "ownershipPercent": 65}])
        if "extract-analytics" in url and "S000" in blob:
            return _Resp([])
        return _valid_answer(url, blob)

    payload, md, _ = _run(monkeypatch, tmp_path, answer, ("--top", "20"))
    _assert_coverage(payload, md, 20, {})
    row = next(row for row in payload["results"] if row["symbol"] == "S000")
    assert row["i_component"]["num_holders"] == 0
    assert row["i_component"]["holder_count_error"] is None
    assert row["evaluation_unavailable"] == {}
    assert "0 holders" in row["i_component"]["interpretation"]
