"""Optional stalling days counted as distribution days (off by default).

CLI flags --stalling-dd / --stalling-max-gain-pct / --stalling-require-lower-half, falling back to
FTD_STALLING_DD, FTD_STALLING_MAX_GAIN_PCT and FTD_STALLING_REQUIRE_LOWER_HALF. The stalling
definition varies by source.
"""

import json
from dataclasses import replace

import pytest
from distribution_day_tracker import (
    count_active_in_window,
    detect_distribution_days,
    enrich_records,
)
from helpers import date_seq, make_bar
from ibd_monitor import analyze_index, build_payload, parse_args, resolve_stalling_options
from models import DistributionDayRule, RiskThresholds

ENV = ("FTD_STALLING_DD", "FTD_STALLING_MAX_GAIN_PCT", "FTD_STALLING_REQUIRE_LOWER_HALF")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def on(**kw):
    return DistributionDayRule(stalling_dd=True, **kw)


def day(d, close, volume, position=0.4):
    """A bar closing at `position` of a 1.0-wide range."""
    low = close - position
    return make_bar(d, close, volume=volume, high=low + 1.0, low=low)


def history(closes_vols, positions=None):
    """Most-recent-first history from (close, volume) pairs given most-recent-first."""
    dates = date_seq("2026-04-30", len(closes_vols))
    positions = positions or [0.4] * len(closes_vols)
    return [day(d, c, v, p) for d, (c, v), p in zip(dates, closes_vols, positions)]


def kinds(records):
    return [r.kind for r in records]


def test_defaults_are_off_and_records_are_unchanged():
    assert resolve_stalling_options() == {
        "stalling_dd": False,
        "stalling_max_gain_pct": 0.4,
        "stalling_require_lower_half": True,
    }
    rule = DistributionDayRule()
    assert (rule.stalling_dd, rule.stalling_max_gain_pct, rule.stalling_require_lower_half) == (
        False,
        0.4,
        True,
    )
    stall = history([(100.2, 1_100_000), (100.0, 1_000_000)])
    assert detect_distribution_days(stall, rule)[0] == []
    normal = history([(99.7, 1_100_000), (100.0, 1_000_000)])
    records = detect_distribution_days(normal, rule)[0]
    assert kinds(records) == ["distribution"]


def test_output_is_unchanged_when_off_and_marks_kind_when_on():
    thresholds = RiskThresholds()
    hist = history([(99.7, 1_100_000)] + [(100.0, 1_000_000)] * 60)

    def run(rule):
        result, _ = analyze_index("QQQ", "QQQ", hist, {}, rule, thresholds, None)
        return result

    off = run(DistributionDayRule())
    assert all("kind" not in d for d in off.active_distribution_days)
    assert off.d25_count == 1
    enabled = run(on())
    assert [d["kind"] for d in enabled.active_distribution_days] == ["distribution"]
    assert enabled.d25_count == 1
    payload_off = build_payload({}, DistributionDayRule(), thresholds, [off], "NORMAL", {}, {})
    assert "stalling_dd" not in payload_off["rule_evaluation"]["distribution_day_rule"]
    payload_on = build_payload({}, on(), thresholds, [enabled], "NORMAL", {}, {})
    assert payload_on["rule_evaluation"]["distribution_day_rule"]["stalling_dd"] is True
    json.dumps(payload_on)


@pytest.mark.parametrize(
    "close,expected",
    [(100.4, ["stalling"]), (100.41, []), (100.0, ["stalling"]), (99.81, ["stalling"])],
)
def test_gain_and_decline_boundaries(close, expected):
    hist = history([(close, 1_100_000), (100.0, 1_000_000)])
    assert kinds(detect_distribution_days(hist, on())[0]) == expected


def test_the_minus_0_2_percent_edge_is_a_normal_dd_not_stalling():
    hist = history([(99.8, 1_100_000), (100.0, 1_000_000)])
    assert kinds(detect_distribution_days(hist, on())[0]) == ["distribution"]


def test_equal_or_lower_volume_is_not_stalling():
    for volume in (1_000_000, 900_000):
        hist = history([(100.2, volume), (100.0, 1_000_000)])
        assert detect_distribution_days(hist, on())[0] == []


def test_the_max_gain_knob_moves_the_boundary():
    hist = history([(100.25, 1_100_000), (100.0, 1_000_000)])
    assert detect_distribution_days(hist, on(stalling_max_gain_pct=0.2))[0] == []
    assert kinds(detect_distribution_days(hist, on(stalling_max_gain_pct=0.25))[0]) == ["stalling"]
    big = history([(101.0, 1_100_000), (100.0, 1_000_000)])
    assert kinds(detect_distribution_days(big, on(stalling_max_gain_pct=1.0))[0]) == ["stalling"]


def test_the_lower_half_rule_on_and_off():
    def one(position):
        return history([(100.2, 1_100_000), (100.0, 1_000_000)], positions=[position, 0.4])

    assert kinds(detect_distribution_days(one(0.4), on())[0]) == ["stalling"]
    assert detect_distribution_days(one(0.5), on())[0] == []  # strictly below 0.5
    assert detect_distribution_days(one(0.8), on())[0] == []
    flat = history([(100.2, 1_100_000), (100.0, 1_000_000)])
    flat[0]["high"] = flat[0]["low"] = 100.2  # an invalid range
    assert detect_distribution_days(flat, on())[0] == []
    no_high = history([(100.2, 1_100_000), (100.0, 1_000_000)])
    del no_high[0]["high"]
    assert detect_distribution_days(no_high, on())[0] == []
    relaxed = on(stalling_require_lower_half=False)
    assert kinds(detect_distribution_days(one(0.8), relaxed)[0]) == ["stalling"]
    assert kinds(detect_distribution_days(flat, relaxed)[0]) == ["stalling"]


def test_stalling_days_expire_like_normal_dds():
    rule = on()
    # a stalling day 25 sessions ago is active; 26 sessions ago is expired
    for age, status in ((25, "active"), (26, "expired")):
        closes = [(100.2, 1_100_000)] + [(100.2, 1_000_000)] * age
        closes[-1] = (100.0, 1_000_000)
        hist = history(closes[::-1][::-1])
        # the stalling bar is the one `age` sessions back: rebuild explicitly
        bars = [day(d, 100.2, 1_000_000) for d in date_seq("2026-04-30", age + 2)]
        bars[age] = day(bars[age]["date"], 100.2, 1_100_000)
        bars[age + 1] = day(bars[age + 1]["date"], 100.0, 1_000_000)
        records = enrich_records(detect_distribution_days(bars, rule)[0], bars, rule)
        stalling = [r for r in records if r.kind == "stalling" and r.dd_index == age]
        assert [r.status for r in stalling] == [status], (age, hist)
    # a 5% higher high after the stalling day invalidates it
    bars = [day(d, 100.2, 1_000_000) for d in date_seq("2026-04-30", 4)]
    bars[2] = day(bars[2]["date"], 100.2, 1_100_000)
    bars[3] = day(bars[3]["date"], 100.0, 1_000_000)
    bars[0] = make_bar(bars[0]["date"], 100.5, volume=1_000_000, high=106.0, low=100.0)
    records = enrich_records(detect_distribution_days(bars, rule)[0], bars, rule)
    assert [r.status for r in records if r.kind == "stalling"] == ["invalidated"]


def test_stalling_days_count_toward_the_windows():
    bars = [day(d, 100.2, 1_000_000) for d in date_seq("2026-04-30", 12)]
    for i in (1, 3, 5):  # three stalling days within the last 5-ish sessions
        bars[i] = day(bars[i]["date"], 100.2, 1_100_000)
    bars[-1] = day(bars[-1]["date"], 100.0, 1_000_000)
    records = enrich_records(detect_distribution_days(bars, on())[0], bars, on())
    assert kinds(records) == ["stalling"] * 3
    assert count_active_in_window(records, 5) == 3
    off_records = detect_distribution_days(bars, DistributionDayRule())[0]
    assert off_records == []


def test_cli_flags_and_environment(monkeypatch, capsys):
    args = parse_args([])
    assert resolve_stalling_options(args)["stalling_dd"] is False
    monkeypatch.setenv("FTD_STALLING_DD", "on")
    monkeypatch.setenv("FTD_STALLING_MAX_GAIN_PCT", "0.25")
    monkeypatch.setenv("FTD_STALLING_REQUIRE_LOWER_HALF", "off")
    assert resolve_stalling_options(parse_args([])) == {
        "stalling_dd": True,
        "stalling_max_gain_pct": 0.25,
        "stalling_require_lower_half": False,
    }
    flags = parse_args(
        [
            "--stalling-dd",
            "off",
            "--stalling-max-gain-pct",
            "0.1",
            "--stalling-require-lower-half",
            "on",
        ]
    )
    assert resolve_stalling_options(flags) == {
        "stalling_dd": False,
        "stalling_max_gain_pct": 0.1,
        "stalling_require_lower_half": True,
    }
    bad = parse_args(["--stalling-dd", "yes", "--stalling-max-gain-pct", "2"])
    monkeypatch.delenv("FTD_STALLING_DD")
    monkeypatch.delenv("FTD_STALLING_MAX_GAIN_PCT")
    assert resolve_stalling_options(bad)["stalling_dd"] is False
    assert resolve_stalling_options(bad)["stalling_max_gain_pct"] == 0.4
    err = capsys.readouterr().err
    assert "--stalling-dd" in err and "--stalling-max-gain-pct" in err


def test_replace_keeps_the_other_rule_fields():
    rule = replace(DistributionDayRule(), **resolve_stalling_options())
    assert rule == DistributionDayRule()


def test_stalling_after_early_close_uses_previous_full_session_volume():
    """After a half day (#892), stalling volume compares against the last full session."""

    def make_history(monday_vol):
        return [
            day("2025-12-01", 100.2, monday_vol),  # +0.2%, lower-half close
            day("2025-11-28", 100.0, 400_000),  # Black Friday early close
            day("2025-11-26", 100.0, 1_000_000),  # last full session
            day("2025-11-25", 100.0, 1_000_000),
        ]

    # 900k beats the 400k half day, but not the 1M last full session -> not stalling.
    records_below, _ = detect_distribution_days(make_history(900_000), on())
    assert records_below == []

    # 1.1M beats the 1M last full session -> stalling with positive volume_change_pct.
    records_above, _ = detect_distribution_days(make_history(1_100_000), on())
    assert len(records_above) == 1
    rec = records_above[0]
    assert rec.kind == "stalling"
    assert rec.volume_reference == "previous_full_session"
    assert rec.volume_reference_date == "2025-11-26"
    assert rec.volume_change_pct == pytest.approx(0.1)


@pytest.mark.parametrize(
    "fields, expected",
    [
        ({"low": 100.3}, []),
        ({"high": 100.1}, []),
        ({"low": "99"}, []),
        ({"high": "102"}, []),
        ({"high": float("inf")}, []),
        ({"low": True, "high": 250}, []),
        ({"close": "bad"}, []),
        ({"low": 100.2}, ["stalling"]),
        ({"high": 100.2}, []),
    ],
)
def test_stalling_range_and_types(fields, expected):
    bars = history([(100.2, 120), (100, 110)])
    bars[0].update(fields)
    assert kinds(detect_distribution_days(bars, on())[0]) == expected
    assert detect_distribution_days(bars, DistributionDayRule())[0] == []


def test_invalid_high_does_not_break_enrichment_of_prior_day():
    bars = history([(100.2, 120), (100, 110)] + [(101, 100)] * 60)
    bars[0]["high"] = "102"
    result, _ = analyze_index("QQQ", "QQQ", bars, {}, on(), RiskThresholds(), None)
    assert result.d5_count == 1
    assert result.active_distribution_days[0]["kind"] == "distribution"
