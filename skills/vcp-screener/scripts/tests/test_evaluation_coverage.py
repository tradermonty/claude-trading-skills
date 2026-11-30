"""Offline regressions for unknown VCP screening results (issue #711)."""

import json
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
import screen_vcp
from coverage_client import CoverageFMPClient


def quote(price=50):
    return {"price": price, "yearHigh": 60, "yearLow": 20, "volume": 500000}


def history():
    return [
        {
            "date": (date(2026, 11, 13) - timedelta(days=i)).isoformat(),
            "close": 100 - i * 0.1,
            "high": 102 - i * 0.1,
            "low": 98 - i * 0.1,
            "volume": 500000,
        }
        for i in range(260)
    ]


def run_screen(monkeypatch, tmp_path, quotes, histories=None, failures=None, limit=100):
    histories = histories or {}
    client = SimpleNamespace(
        get_batch_quotes=lambda symbols: {s: quotes[s] for s in symbols if quotes[s]},
        get_historical_prices=lambda symbol, days: {"historical": histories.get(symbol, [])},
        get_api_stats=lambda: {"api_calls_made": 0, "cache_entries": 0},
        coverage_failures=failures or {},
    )
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kwargs: client)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "screen_vcp.py",
            "--universe",
            *quotes,
            "--max-candidates",
            str(limit),
            "--output-dir",
            str(tmp_path),
        ],
    )
    screen_vcp.main()
    report = json.loads(next(tmp_path.glob("vcp_screener_*.json")).read_text())
    markdown = next(tmp_path.glob("vcp_screener_*.md")).read_text()
    return report, markdown


def test_all_quotes_unavailable_are_not_a_zero_opportunity_result(monkeypatch, tmp_path, capsys):
    report, markdown = run_screen(monkeypatch, tmp_path, {"AAA": None, "BBB": None})
    coverage = report["evaluation_coverage"]
    assert coverage == {
        "schema_version": "1.0",
        "universe_size": 2,
        "evaluated": 0,
        "not_evaluated": 2,
        "not_evaluated_reasons": {"missing_data": 2},
        "verdict": "not_evaluable",
    }
    assert "0/2 evaluated" in markdown
    assert "undetermined" in markdown.lower()
    assert "No VCP candidates found" not in capsys.readouterr().out
    assert "No actionable pre-breakout candidates found." not in markdown


def test_valid_prefilter_rejections_are_evaluated(monkeypatch, tmp_path):
    report, markdown = run_screen(monkeypatch, tmp_path, {"AAA": quote(5), "BBB": quote(6)})
    assert report["evaluation_coverage"]["verdict"] == "complete"
    assert report["evaluation_coverage"]["evaluated"] == 2
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {}
    assert "2/2 evaluated" in markdown
    assert "No actionable pre-breakout candidates found." in markdown


def test_partial_quotes_leave_zero_candidate_conclusion_undetermined(monkeypatch, tmp_path):
    report, markdown = run_screen(monkeypatch, tmp_path, {"AAA": quote(5), "BBB": None})
    assert report["evaluation_coverage"]["verdict"] == "partial"
    assert report["evaluation_coverage"]["evaluated"] == 1
    assert "undetermined" in markdown.lower()


def test_complete_analysis_counts_a_member_once(monkeypatch, tmp_path):
    data = {"price": 100, "yearHigh": 105, "yearLow": 50, "volume": 500000}
    report, _ = run_screen(
        monkeypatch,
        tmp_path,
        {"AAA": data},
        {"SPY": history(), "AAA": history()},
    )
    assert report["evaluation_coverage"]["verdict"] == "complete"
    assert report["evaluation_coverage"]["evaluated"] == 1
    assert len(report["results"]) == 1


@pytest.mark.parametrize("failure", ["missing_data", "provider_error", "plan_gated"])
def test_unavailable_quote_reasons_are_counted(monkeypatch, tmp_path, failure):
    report, _ = run_screen(
        monkeypatch,
        tmp_path,
        {"AAA": None},
        failures={("quote", "AAA"): failure},
    )
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {failure: 1}


def test_candidate_cap_is_not_reported_as_complete_coverage(monkeypatch, tmp_path):
    monkeypatch.setattr(screen_vcp, "passes_trend_filter", lambda *args: False)
    report, _ = run_screen(
        monkeypatch,
        tmp_path,
        {"AAA": quote(), "BBB": quote()},
        {"SPY": history(), "AAA": history()},
        limit=1,
    )
    assert report["evaluation_coverage"]["evaluated"] == 1
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"candidate_limit": 1}
    assert report["evaluation_coverage"]["verdict"] == "partial"


# Recent listings with 30+ bars are evaluated by the young-stock rule; only shorter
# histories stay insufficient.
@pytest.mark.parametrize("bars", [[], history()[:20]])
def test_missing_or_short_history_is_not_a_failed_trend_decision(monkeypatch, tmp_path, bars):
    report, _ = run_screen(
        monkeypatch,
        tmp_path,
        {"AAA": quote()},
        {"SPY": history(), "AAA": bars},
    )
    assert report["evaluation_coverage"]["verdict"] == "not_evaluable"
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {
        "insufficient_history" if bars else "missing_data": 1,
    }


def test_missing_quote_field_is_unknown_not_a_prefilter_rejection(monkeypatch, tmp_path):
    data = quote()
    del data["yearHigh"]
    report, _ = run_screen(monkeypatch, tmp_path, {"AAA": data})
    assert report["evaluation_coverage"]["verdict"] == "not_evaluable"


def test_missing_benchmark_cannot_be_used_as_zero_relative_strength(monkeypatch, tmp_path):
    report, _ = run_screen(monkeypatch, tmp_path, {"AAA": quote()}, {"AAA": history()})
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"benchmark_unavailable": 1}


@pytest.mark.parametrize("status,reason", [(402, "plan_gated"), (500, "provider_error")])
def test_real_client_failure_survives_legacy_fallback(monkeypatch, tmp_path, status, reason):
    client = CoverageFMPClient(api_key="fictional-key")  # pragma: allowlist secret
    client.RATE_LIMIT_DELAY = 0
    calls = []

    def response(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(
            status_code=status if "/stable/" in url else 403,
            text="fixture refusal",
            json=lambda: None,
        )

    monkeypatch.setattr(client.session, "get", response)
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kwargs: client)
    monkeypatch.setattr(
        sys, "argv", ["screen_vcp.py", "--universe", "AAA", "BBB", "--output-dir", str(tmp_path)]
    )
    screen_vcp.main()
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert report["evaluation_coverage"]["verdict"] == "not_evaluable"
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {reason: 2}
    assert len(calls) == 2  # no benchmark fetch when no symbols passed the quote stage
    assert "fictional-key" not in json.dumps(report)


def test_successful_fallback_does_not_count_as_unavailable(monkeypatch):
    client = CoverageFMPClient(api_key="fictional-key")  # pragma: allowlist secret
    client.RATE_LIMIT_DELAY = 0
    data = [{"symbol": "AAA", **quote()}]
    monkeypatch.setattr(
        client.session,
        "get",
        lambda url, **kwargs: SimpleNamespace(
            status_code=402 if "/stable/" in url else 200,
            text="fixture",
            json=lambda: data,
        ),
    )
    assert client.get_batch_quotes(["AAA"]) == {"AAA": data[0]}
    assert client.coverage_failures == {}


@pytest.mark.parametrize("field,value", [("close", None), ("high", float("nan")), ("volume", -1)])
def test_invalid_history_cannot_be_counted_as_evaluated(monkeypatch, tmp_path, field, value):
    bars = history()
    bars[0][field] = value
    report, _ = run_screen(
        monkeypatch,
        tmp_path,
        {"AAA": quote()},
        {"AAA": bars, "SPY": history()},
    )
    assert report["evaluation_coverage"]["verdict"] == "not_evaluable"


def _young_history(n=40, top=60.0):
    """n bars, newest first: a recent listing climbing to `top` and resting just below it."""
    out = []
    for i in range(n):
        c = top * (0.97 if i < 5 else 1 - 0.005 * i)
        out.append(
            {
                "date": (date(2026, 11, 13) - timedelta(days=i)).isoformat(),
                "close": c,
                "high": c * 1.01,
                "low": c * 0.99,
                "volume": 500000,
            }
        )
    return out


def test_young_stock_near_high_reaches_phase3(monkeypatch, tmp_path):
    """A 40-bar listing cannot run the 200-day Trend Template; the young-stock rule lets it in."""
    young = _young_history()
    q = {
        "price": young[0]["close"],
        "yearHigh": max(b["high"] for b in young),
        "yearLow": 20,
        "volume": 500000,
    }
    report, _ = run_screen(
        monkeypatch, tmp_path, {"YNG": q}, histories={"YNG": young, "SPY": history()}
    )
    symbols = [r["symbol"] for r in report["results"]]
    assert "YNG" in symbols
    entry = next(r for r in report["results"] if r["symbol"] == "YNG")
    assert entry["setup_candidate"]["young_stock"] is True


def test_young_stock_far_below_high_is_filtered(monkeypatch, tmp_path):
    young = _young_history()
    for b in young[:8]:  # drop the latest bars 40% below the high
        for k in ("close", "high", "low"):
            b[k] *= 0.6
    q = {
        "price": young[0]["close"],
        "yearHigh": max(b["high"] for b in young),
        "yearLow": 20,
        "volume": 500000,
    }
    report, _ = run_screen(
        monkeypatch, tmp_path, {"YNG": q}, histories={"YNG": young, "SPY": history()}
    )
    assert "YNG" not in [r["symbol"] for r in report["results"]]


def _young_far_below(n=40):
    """n bars newest first: climbed to ~100, now ~28% below the high (fails the young-stock rule)."""
    out = []
    for i in range(n):
        c = 72.0 if i < 6 else 100 - 0.4 * (i - 6)
        out.append(
            {
                "date": (date(2026, 11, 13) - timedelta(days=i)).isoformat(),
                "close": c,
                "high": c * 1.01,
                "low": c * 0.99,
                "volume": 500000,
            }
        )
    return out


def test_rejected_young_stock_counts_as_evaluated(monkeypatch, tmp_path):
    young = _young_far_below()
    q = {"price": young[0]["close"], "yearHigh": 101.0, "yearLow": 40.0, "volume": 500000}
    report, _ = run_screen(
        monkeypatch, tmp_path, {"YNG": q}, histories={"YNG": young, "SPY": history()}
    )
    assert report["results"] == []
    cov = report["evaluation_coverage"]
    assert cov["evaluated"] == 1
    assert cov["not_evaluated_reasons"] == {}


def test_young_stocks_do_not_change_existing_scores(monkeypatch, tmp_path):
    old = history()
    q_old = {"price": old[0]["close"], "yearHigh": 105, "yearLow": 60, "volume": 500000}
    alone, _ = run_screen(
        monkeypatch, tmp_path / "a", {"OLD": q_old}, histories={"OLD": old, "SPY": history()}
    )
    young = _young_history(100)
    q_y = {
        "price": young[0]["close"],
        "yearHigh": max(b["high"] for b in young),
        "yearLow": 20,
        "volume": 500000,
    }
    both, _ = run_screen(
        monkeypatch,
        tmp_path / "b",
        {"OLD": q_old, "YNG": q_y},
        histories={"OLD": old, "YNG": young, "SPY": history()},
    )
    pick = lambda rep: next((r for r in rep["results"] if r["symbol"] == "OLD"), None)  # noqa: E731
    a, b = pick(alone), pick(both)
    assert (a is None) == (b is None)
    if a is not None:
        assert a["composite_score"] == b["composite_score"]
        assert a["relative_strength"] == b["relative_strength"]


def test_stocks_short_of_a_full_year_do_not_change_existing_scores(monkeypatch, tmp_path):
    """200-252 bar histories were not evaluated before; they must not join the RS re-rank."""
    monkeypatch.setattr(screen_vcp, "passes_trend_filter", lambda *a, **k: True)
    old = history()
    q_old = {"price": old[0]["close"], "yearHigh": 105, "yearLow": 60, "volume": 500000}
    alone, _ = run_screen(
        monkeypatch, tmp_path / "a", {"OLD": q_old}, histories={"OLD": old, "SPY": history()}
    )
    # a stronger stock: steeper uptrend than OLD, so it would outrank OLD on RS
    mid = [
        {**b, "close": 150 - i * 0.5, "high": 152 - i * 0.5, "low": 148 - i * 0.5}
        for i, b in enumerate(history()[:210])
    ]
    q_m = {
        "price": mid[0]["close"],
        "yearHigh": max(b["high"] for b in mid),
        "yearLow": 20,
        "volume": 500000,
    }
    both, _ = run_screen(
        monkeypatch,
        tmp_path / "b",
        {"OLD": q_old, "MID": q_m},
        histories={"OLD": old, "MID": mid, "SPY": history()},
    )
    pick = lambda rep: next((r for r in rep["results"] if r["symbol"] == "OLD"), None)  # noqa: E731
    a, b = pick(alone), pick(both)
    assert (a is None) == (b is None)
    if a is not None:
        assert a["composite_score"] == b["composite_score"]
        assert a["relative_strength"] == b["relative_strength"]


def test_invalid_high_in_young_gate_is_a_price_gap(monkeypatch, tmp_path):
    young = _young_history(180)
    young[150]["high"] = None
    q = {"price": young[0]["close"], "yearHigh": 61, "yearLow": 20, "volume": 500000}
    report, _ = run_screen(
        monkeypatch, tmp_path, {"YNG": q}, histories={"YNG": young, "SPY": history()}
    )
    assert report["results"] == []
    assert report["evaluation_coverage"]["evaluated"] == 0


def test_candidate_histories_cover_the_setup_window(monkeypatch, tmp_path):
    """The cup detector looks back up to 400 bars; the screener must request that much."""
    requested = {}
    hist = history()

    def fetch(symbol, days):
        requested[symbol] = days
        return {"historical": hist}

    client = SimpleNamespace(
        get_batch_quotes=lambda symbols: {s: quote(100) for s in symbols},
        get_historical_prices=fetch,
        get_api_stats=lambda: {"api_calls_made": 0, "cache_entries": 0},
        coverage_failures={},
    )
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kwargs: client)
    monkeypatch.setattr(
        sys, "argv", ["screen_vcp.py", "--universe", "AAA", "--output-dir", str(tmp_path)]
    )
    screen_vcp.main()
    assert requested["AAA"] >= 400
    assert requested["SPY"] == 260


def _long_history(n=400):
    """n bars newest first with some swings, so a long lookback sees different structure."""
    import math

    out = []
    for i in range(n):
        c = 100 - i * 0.08 + 6 * math.sin(i / 17.0)
        out.append(
            {
                "date": (date(2026, 11, 13) - timedelta(days=i)).isoformat(),
                "close": c,
                "high": c * 1.01,
                "low": c * 0.99,
                "volume": 500000,
            }
        )
    return out


def _run_with_provider(monkeypatch, tmp_path, rows, extra_argv):
    client = SimpleNamespace(
        get_batch_quotes=lambda symbols: {
            s: {
                "price": rows[0]["close"],
                "yearHigh": max(b["high"] for b in rows[:252]),
                "yearLow": 40,
                "volume": 500000,
            }
            for s in symbols
        },
        # honour the requested length, like FMP
        get_historical_prices=lambda symbol, days: {
            "historical": (rows if symbol != "SPY" else history())[:days]
        },
        get_api_stats=lambda: {"api_calls_made": 0, "cache_entries": 0},
        coverage_failures={},
    )
    monkeypatch.setattr(screen_vcp, "FMPClient", lambda **kwargs: client)
    monkeypatch.setattr(
        sys,
        "argv",
        ["screen_vcp.py", "--universe", "AAA", "--output-dir", str(tmp_path), *extra_argv],
    )
    screen_vcp.main()
    return json.loads(next(tmp_path.glob("vcp_screener_*.json")).read_text())


def test_longer_fetch_does_not_change_strict_outputs(monkeypatch, tmp_path):
    """Strict components must see the same 260-bar window as before the 400-bar fetch."""
    monkeypatch.setattr(screen_vcp, "passes_trend_filter", lambda *a, **k: True)
    rows = _long_history()
    new = _run_with_provider(monkeypatch, tmp_path / "new", rows, ["--lookback-days", "365"])
    old = _run_with_provider(monkeypatch, tmp_path / "old", rows[:260], ["--lookback-days", "365"])

    def strict(rep):
        return [{k: v for k, v in r.items() if k != "setup_candidate"} for r in rep["results"]]

    assert strict(new) == strict(old)


@pytest.mark.parametrize("damage", ["missing", "duplicate"])
def test_bad_dates_beyond_the_strict_window_only_disable_the_setup_tier(
    monkeypatch, tmp_path, damage
):
    monkeypatch.setattr(screen_vcp, "passes_trend_filter", lambda *a, **k: True)
    rows = _long_history()
    bad = [dict(b) for b in rows]
    bad[300]["date"] = None if damage == "missing" else bad[299]["date"]
    new = _run_with_provider(monkeypatch, tmp_path / "new", bad, [])
    old = _run_with_provider(monkeypatch, tmp_path / "old", rows[:260], [])

    def strict(rep):
        return [{k: v for k, v in r.items() if k != "setup_candidate"} for r in rep["results"]]

    assert new["results"], "stock must still be evaluated on its valid strict window"
    assert strict(new) == strict(old)
    assert new["evaluation_coverage"] == old["evaluation_coverage"]
    for r in new["results"]:
        assert r["setup_candidate"]["data_available"] is False
        assert r["setup_candidate"]["candidate"] is False
