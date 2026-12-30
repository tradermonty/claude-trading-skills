"""Ordering of the setup-candidate tier (dollar volume + 6-month return vs SPY) and Finviz URLs."""

import json
import os
import tempfile

import pytest
from calculators.setup_rank_calculator import (
    dollar_volume_50d,
    finviz_chart_urls,
    rank_setup_candidates,
    return_vs_benchmark,
)
from report_generator import generate_json_report, generate_markdown_report


def test_malformed_bars_make_component_uncomputable_not_crash():
    bars = [{"close": 10.0, "volume": 100}] * 50
    bars[40] = {"close": 10.0, "volume": "unavailable"}
    assert dollar_volume_50d(bars) is None
    bad_close = _hist([100.0] * 127)
    bad_close[126] = {"close": "n/a", "volume": 1}
    assert return_vs_benchmark(bad_close, _hist([100.0] * 127)) is None
    nan_close = _hist([100.0] * 127)
    nan_close[0] = {"close": float("nan"), "volume": 1}
    assert return_vs_benchmark(nan_close, _hist([100.0] * 127)) is None


def test_rank_with_malformed_history_ranks_it_last():
    spy = _hist([100.0] * 127)
    hist = _histories({"GOOD": (10.0, 100, 0.1), "BAD": (10.0, 10_000, 0.0)})
    hist["BAD"][40] = {"close": 10.0, "volume": "unavailable"}
    results = [_result("GOOD"), _result("BAD")]
    rank_setup_candidates(results, hist, spy)
    assert results[1]["setup_candidate"]["dollar_volume_50d"] is None
    assert results[0]["setup_candidate"]["rank"] == 1


def _hist(closes, volume=1000):
    """Newest-first bars from an oldest-first close list."""
    return [{"close": c, "volume": volume} for c in reversed(closes)]


def _result(symbol, candidate=True, valid_vcp=False, score=50.0):
    return {
        "symbol": symbol,
        "valid_vcp": valid_vcp,
        "execution_state": "Pre-breakout",
        "volume_pattern": {"dry_up_ratio": 0.50},
        "composite_score": score,
        "setup_candidate": {"candidate": candidate, "setup_type": "vcp" if candidate else None},
    }


# --- primitives -----------------------------------------------------------


def test_dollar_volume_uses_last_50_bars():
    old = [{"close": 1.0, "volume": 1}] * 10
    recent = [{"close": 10.0, "volume": 100}] * 50
    assert dollar_volume_50d(recent + old) == pytest.approx(1000.0)


def test_dollar_volume_uses_available_bars_for_short_history():
    assert dollar_volume_50d([{"close": 2.0, "volume": 5}] * 30) == pytest.approx(10.0)
    assert dollar_volume_50d([]) is None


def test_return_vs_benchmark_126_days():
    stock = _hist([100.0] + [110.0] * 125 + [150.0])  # +50% over 126 bars
    spy = _hist([200.0] + [205.0] * 125 + [220.0])  # +10%
    assert return_vs_benchmark(stock, spy) == pytest.approx(40.0)


def test_return_vs_benchmark_none_when_history_short():
    assert return_vs_benchmark(_hist([1.0] * 100), _hist([1.0] * 200)) is None
    assert return_vs_benchmark(_hist([1.0] * 200), _hist([1.0] * 100)) is None


# --- ranking ----------------------------------------------------------------


def _histories(spec):
    """spec: symbol -> (close level, volume, 126-day gain fraction)."""
    out = {}
    for sym, (level, vol, gain) in spec.items():
        closes = [level] + [level] * 125 + [level * (1 + gain)]
        out[sym] = _hist(closes, vol)
    return out


def test_rank_orders_by_liquidity_when_12m_rs_is_missing():
    # 127-bar histories: no 12-month RS (middle rank for everyone), equal volume dry-up,
    # so dollar volume decides. The 6-month RS is still reported.
    spy = _hist([100.0] * 127)
    hist = _histories(
        {
            "BIGSTRONG": (100.0, 10_000, 0.50),
            "BIGWEAK": (100.0, 9_000, 0.00),
            "SMALLSTRONG": (100.0, 100, 0.40),
            "SMALLWEAK": (100.0, 50, -0.10),
        }
    )
    results = [_result(s) for s in hist]
    rank_setup_candidates(results, hist, spy)
    order = sorted(results, key=lambda r: r["setup_candidate"]["rank"])
    assert [r["symbol"] for r in order][0] == "BIGSTRONG"
    assert [r["symbol"] for r in order][-1] == "SMALLWEAK"
    top = order[0]["setup_candidate"]
    assert top["rank"] == 1
    assert top["rs_252_vs_spy"] is None
    assert top["rs_126_vs_spy"] == pytest.approx(50.0)
    assert top["dollar_volume_50d"] > 0


def test_rank_skips_non_candidates_and_sets_null_fields():
    spy = _hist([100.0] * 127)
    hist = _histories({"A": (10.0, 100, 0.1), "B": (10.0, 200, 0.2)})
    results = [_result("A"), _result("B", candidate=False)]
    rank_setup_candidates(results, hist, spy)
    b = results[1]["setup_candidate"]
    assert b["rank"] is None and b["rank_score"] is None
    assert b["dollar_volume_50d"] is None and b["rs_126_vs_spy"] is None
    assert results[0]["setup_candidate"]["rank"] == 1


def test_rank_ties_get_average_rank_and_stable_symbol_order():
    spy = _hist([100.0] * 127)
    hist = _histories({"ZZZ": (10.0, 100, 0.1), "AAA": (10.0, 100, 0.1)})
    results = [_result("ZZZ"), _result("AAA")]
    rank_setup_candidates(results, hist, spy)
    a, z = results[1]["setup_candidate"], results[0]["setup_candidate"]
    assert a["rank_score"] == pytest.approx(z["rank_score"]) == pytest.approx(0.5)
    assert (a["rank"], z["rank"]) == (1, 2)


def test_rank_short_history_reports_null_returns():
    spy = _hist([100.0] * 127)
    hist = {"YOUNG": _hist([10.0] * 60, 100)}  # too short for 126- and 252-day returns
    results = [_result("YOUNG")]
    rank_setup_candidates(results, hist, spy)
    young = results[0]["setup_candidate"]
    assert young["rs_126_vs_spy"] is None and young["rs_252_vs_spy"] is None
    assert young["rank"] == 1 and young["focus"] is False


def test_rank_does_not_touch_existing_fields():
    spy = _hist([100.0] * 127)
    hist = _histories({"A": (10.0, 100, 0.1)})
    r = _result("A", valid_vcp=True, score=77.0)
    r["execution_state"] = "Pre-breakout"
    before = {k: r[k] for k in ("valid_vcp", "composite_score", "execution_state")}
    rank_setup_candidates([r], hist, spy)
    assert {k: r[k] for k in before} == before


def test_single_candidate_ranks_first():
    spy = _hist([100.0] * 127)
    hist = _histories({"ONLY": (10.0, 100, 0.1)})
    results = [_result("ONLY")]
    rank_setup_candidates(results, hist, spy)
    assert results[0]["setup_candidate"]["rank"] == 1


# --- Finviz -----------------------------------------------------------------


def test_finviz_chart_urls_join_symbols():
    urls = finviz_chart_urls(["AAA", "BBB"])
    assert urls == ["https://finviz.com/screener.ashx?v=211&t=AAA,BBB"]
    assert finviz_chart_urls([]) == []


def test_finviz_chart_urls_split_long_lists():
    syms = [f"S{i}" for i in range(120)]
    urls = finviz_chart_urls(syms, chunk_size=50)
    assert len(urls) == 3
    joined = ",".join(u.split("t=", 1)[1] for u in urls)
    assert joined.split(",") == syms


# --- report -----------------------------------------------------------------


def _ranked_results():
    spy = _hist([100.0] * 127)
    hist = _histories(
        {
            "LOWR": (10.0, 10, -0.2),
            "TOPR": (10.0, 10_000, 0.5),
            "STRK": (10.0, 500, 0.1),
        }
    )
    results = [_result("LOWR"), _result("TOPR"), _result("STRK", valid_vcp=True, score=80.0)]
    for r in results:
        r.setdefault("entry_ready", False)
        r["setup_candidate"].update(
            {"entry_zone": "pivot", "pivot_price": 10.0, "distance_to_pivot_pct": -1.0}
        )
    rank_setup_candidates(results, hist, spy)
    return results


def test_markdown_setup_table_sorted_by_rank_with_rank_column_and_finviz():
    results = _ranked_results()
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "r.md")
        generate_markdown_report(results, {"generated_at": "2026-11-30", "funnel": {}}, out)
        text = open(out).read()
    section = text.split("## Setup Candidates", 1)[1].split("\n---", 1)[0]
    assert "| Rank |" in section
    rows = [ln for ln in section.splitlines() if ln.startswith("| ") and ln[2].isdigit()]
    assert [ln.split("|")[2].strip() for ln in rows] == ["TOPR", "STRK", "LOWR"]
    assert "https://finviz.com/screener.ashx?v=211&t=TOPR,STRK,LOWR" in text
    assert "https://finviz.com/screener.ashx?v=211&t=STRK" in text


def test_json_report_includes_finviz_urls():
    results = _ranked_results()
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "r.json")
        generate_json_report(results, {"generated_at": "2026-11-30"}, out)
        report = json.load(open(out))
    assert report["finviz_urls"]["setup_candidates"] == [
        "https://finviz.com/screener.ashx?v=211&t=TOPR,STRK,LOWR"
    ]
    assert report["finviz_urls"]["strict_vcp"] == ["https://finviz.com/screener.ashx?v=211&t=STRK"]
