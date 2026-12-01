"""Focus marker and the 12-month RS + dollar volume + volume dry-up ordering (VCP20b)."""

import json
import os
import tempfile

import pytest
from calculators.setup_rank_calculator import (
    base_depth_pct,
    rank_setup_candidates,
    volume_dryup,
)
from report_generator import generate_json_report, generate_markdown_report


def _hist(gain, level=10.0, vol_old=1000, vol_new=1000, n=260):
    """Newest-first: flat at `level`, last close lifted by `gain` over 252 bars; last 10 volumes vol_new."""
    closes = [level] * n
    closes[0] = level * (1 + gain)
    return [{"close": c, "volume": vol_new if i < 10 else vol_old} for i, c in enumerate(closes)]


def _cand(sym, dist=-2.0, setup="cup_with_handle", depth=6.0):
    sc = {
        "candidate": True,
        "setup_type": setup,
        "distance_to_pivot_pct": dist,
        "pivot_price": 10.0,
    }
    if setup == "cup_with_handle":
        sc["cup"] = {"pause_depth_pct": depth}
    elif setup == "vcp":
        sc["vcp_traits"] = {"depths_pct": [20.0, depth]}
    else:
        sc["short_base"] = {"depth_pct": depth}
    return {"symbol": sym, "valid_vcp": False, "composite_score": 50.0, "setup_candidate": sc}


SPY = [{"close": 100.0, "volume": 1} for _ in range(260)]


def test_volume_dryup_is_10_over_50_day_mean():
    h = _hist(0.0, vol_old=1000, vol_new=500)
    assert volume_dryup(h) == pytest.approx((500 * 10) / 10 / ((500 * 10 + 1000 * 40) / 50))
    assert volume_dryup(h[:40]) is None
    bad = _hist(0.0)
    bad[20]["volume"] = "n/a"
    assert volume_dryup(bad) is None


def test_base_depth_by_setup_type():
    assert base_depth_pct(_cand("A", setup="cup_with_handle", depth=6.0)["setup_candidate"]) == 6.0
    assert base_depth_pct(_cand("B", setup="vcp", depth=4.0)["setup_candidate"]) == 4.0
    assert base_depth_pct(_cand("C", setup="short_base", depth=9.0)["setup_candidate"]) == 9.0
    assert base_depth_pct({"setup_type": "cup_with_handle", "cup": None}) is None


def test_focus_needs_rs_top_half_near_pivot_and_shallow_base():
    hist = {
        "STRONG": _hist(0.60),
        "STRONG_FAR": _hist(0.50),
        "STRONG_DEEP": _hist(0.40),
        "WEAK": _hist(-0.20),
        "WEAKER": _hist(-0.30),
        "WEAKEST": _hist(-0.40),
    }
    results = [
        _cand("STRONG", dist=-2.0, depth=6.0),
        _cand("STRONG_FAR", dist=-6.5, depth=6.0),
        _cand("STRONG_DEEP", dist=-1.0, depth=12.0),
        _cand("WEAK", dist=-1.0, depth=5.0),
        _cand("WEAKER", dist=-1.0, depth=5.0),
        _cand("WEAKEST", dist=-1.0, depth=5.0),
    ]
    rank_setup_candidates(results, hist, SPY)
    focus = {r["symbol"] for r in results if r["setup_candidate"]["focus"]}
    assert focus == {"STRONG"}
    top = results[0]["setup_candidate"]
    assert top["rs_252_vs_spy"] == pytest.approx(60.0)
    assert top["base_depth_pct"] == 6.0


def test_missing_12m_rs_is_never_focus_but_ranks_in_the_middle():
    hist = {"OLD_A": _hist(0.5), "OLD_B": _hist(-0.5), "YOUNG": _hist(0.9, n=100)}
    results = [_cand("OLD_A"), _cand("OLD_B"), _cand("YOUNG")]
    rank_setup_candidates(results, hist, SPY)
    young = results[2]["setup_candidate"]
    assert young["rs_252_vs_spy"] is None
    assert young["focus"] is False
    assert young["rank"] == 2  # median on RS, between the strong and the weak old stock


def test_order_uses_rs12m_dollar_volume_and_dryup():
    hist = {
        "BEST": _hist(0.5, level=50.0, vol_old=10_000, vol_new=3_000),  # strong, liquid, dry
        "WORST": _hist(-0.2, level=5.0, vol_old=100, vol_new=300),  # weak, thin, loud
        "MID": _hist(0.1, level=20.0, vol_old=1_000, vol_new=1_000),
    }
    results = [_cand("WORST"), _cand("MID"), _cand("BEST")]
    rank_setup_candidates(results, hist, SPY)
    ranks = {r["symbol"]: r["setup_candidate"]["rank"] for r in results}
    assert ranks == {"BEST": 1, "MID": 2, "WORST": 3}


def test_non_candidates_get_null_focus_fields():
    r = {"symbol": "X", "setup_candidate": {"candidate": False}}
    rank_setup_candidates([r], {"X": _hist(0.1)}, SPY)
    sc = r["setup_candidate"]
    assert sc["focus"] is None and sc["rs_252_vs_spy"] is None and sc["volume_dryup"] is None


def test_report_shows_focus_list_first_with_finviz():
    hist = {"STRONG": _hist(0.6), "WEAK": _hist(-0.3), "WEAKER": _hist(-0.4)}
    # of 3 candidates the top two are the RS top half; WEAK is kept out by its pivot distance
    results = [_cand("STRONG"), _cand("WEAK", dist=-7.0), _cand("WEAKER")]
    for r in results:
        r["entry_ready"] = False
    rank_setup_candidates(results, hist, SPY)
    with tempfile.TemporaryDirectory() as d:
        md, js = os.path.join(d, "r.md"), os.path.join(d, "r.json")
        generate_markdown_report(results, {"generated_at": "2026-11-30", "funnel": {}}, md)
        generate_json_report(results, {"generated_at": "2026-11-30"}, js)
        text = open(md).read()
        report = json.load(open(js))
    assert text.index("## Focus List") < text.index("## Setup Candidates")
    focus = text.split("## Focus List", 1)[1].split("\n---", 1)[0]
    assert "| STRONG |" in focus and "WEAK" not in focus
    assert report["finviz_urls"]["focus"] == ["https://finviz.com/screener.ashx?v=211&t=STRONG"]
