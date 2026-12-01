"""Short base after a power move (2-4 weeks) as a third setup-candidate type."""

from calculators.setup_candidate_calculator import calculate_setup_candidate
from test_setup_candidate_calculator import _line


def _bars(closes, volumes, spread=0.01):
    """Newest-first bars from oldest-first closes and volumes."""
    from datetime import date, timedelta

    d0 = date(2026, 1, 1)
    out = [
        {
            "date": (d0 + timedelta(days=i)).isoformat(),
            "high": c * (1 + spread),
            "low": c * (1 - spread),
            "close": c,
            "volume": v,
        }
        for i, (c, v) in enumerate(zip(closes, volumes))
    ]
    return list(reversed(out))


def _tgtx_like(run_to=80.0, base_low=72.0, base_end=76.0, early_vol=1_200_000, late_vol=700_000):
    """Gentle uptrend, a sharp run-up, then a 10-bar shallow base with drying volume."""
    closes = _line(50, 60, 140) + _line(60, run_to, 15) + [run_to]
    vols = [1_000_000] * 140 + [2_000_000] * 16
    base = _line(run_to, base_low, 5) + _line(base_low, base_end, 5)
    closes += base
    vols += [early_vol] * 5 + [late_vol] * 5
    return _bars(closes, vols)


def test_short_base_after_power_move_is_a_candidate():
    r = calculate_setup_candidate(_tgtx_like())
    assert r["candidate"] is True
    assert r["setup_type"] == "short_base"
    assert r["entry_zone"] == "pivot"
    sb = r["short_base"]
    assert 8 <= sb["base_bars"] <= 21
    assert sb["depth_pct"] <= 25 and sb["runup_pct"] >= 20
    assert r["pivot_price"] == round(80.0 * 1.01, 2)


def test_short_base_rejects_deep_base():
    # 32% deep base is a different animal (and not a cup: too short)
    assert (
        calculate_setup_candidate(_tgtx_like(base_low=55.0, base_end=76.0))["setup_type"]
        != "short_base"
    )


def test_short_base_rejects_weak_prior_advance():
    closes = _line(50, 60, 140) + _line(60, 64, 15) + [64.0]
    vols = [1_000_000] * 156
    closes += _line(64, 60, 5) + _line(60, 62, 5)
    vols += [1_200_000] * 5 + [700_000] * 5
    assert calculate_setup_candidate(_bars(closes, vols))["setup_type"] != "short_base"


def test_short_base_requires_volume_to_dry_up():
    r = calculate_setup_candidate(_tgtx_like(early_vol=700_000, late_vol=1_400_000))
    assert r["setup_type"] != "short_base"


def test_short_base_malformed_volume_is_not_a_short_base():
    bars = _tgtx_like()
    bars[2]["volume"] = "n/a"
    r = calculate_setup_candidate(bars)
    assert r["setup_type"] != "short_base"
    assert r.get("data_available") is not False  # price-only tiers are unaffected


# --- Codex review fixes -------------------------------------------------------


def test_short_base_depth_is_the_drawdown_from_the_base_high():
    # pivot 80.8, base low 65.34: drawdown 19.1% (allowed up to 20%, the old "25% above the low")
    ok = calculate_setup_candidate(_tgtx_like(base_low=66.0, base_end=76.0))
    assert ok["setup_type"] == "short_base"
    sb = ok["short_base"]
    assert sb["depth_pct"] == round((1 - 66.0 * 0.99 / (80.0 * 1.01)) * 100, 1)
    assert sb["depth_pct"] <= 20.0


def test_short_base_runup_excludes_the_pivot_bar():
    from calculators.setup_candidate_calculator import _detect_short_base

    bars = _tgtx_like()
    h = next(i for i, b in enumerate(bars) if b["high"] == max(x["high"] for x in bars[:21]))
    # flatten the 40 bars before the pivot to 89-91 and give the pivot bar a long lower wick
    for b in bars[h + 1 : h + 41]:
        b.update(high=91.0, low=89.0, close=90.0)
    bars[h].update(high=100.0, low=80.0, close=95.0)
    assert _detect_short_base(bars) is None  # 100 / 89 - 1 = 12% < 20%


def test_short_base_needs_only_the_bars_it_reads():
    from calculators.setup_candidate_calculator import _detect_short_base

    full = _tgtx_like()
    sb_full = _detect_short_base(full)
    assert sb_full is not None
    need = max(sb_full["base_bars"] + 40, 50)
    assert _detect_short_base(full[:need]) == sb_full
