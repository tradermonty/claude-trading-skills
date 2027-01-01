"""Causal replay and controls that distinguish ranking, timing and sampling."""

from copy import deepcopy

import pytest
from judgment_demo import example
from judgment_study import evaluate, prepare


def picked(rows):
    return [
        r["symbol"] for r in sorted((x for x in rows if x["selected"]), key=lambda r: r["rank"])
    ]


def test_five_places_and_independent_cash_paths():
    data = example()
    untouched = deepcopy(data)
    result = evaluate(data)
    assert data == untouched
    rules, features, ai = [result["arms"][name] for name in ("rules", "features", "ai")]
    assert picked(rules["rows"][:30]) == ["SIM001", "SIM002", "SIM003", "SIM004", "SIM005"]
    assert picked(ai["rows"][:30]) == ["SIM002", "SIM007", "SIM011", "SIM019", "SIM027"]
    assert picked(features["rows"][:30]) != picked(ai["rows"][:30])
    assert result["comparisons"]["ai_vs_features"]["days"][0]["delta"] < 0
    assert ai["daily"][0]["start_equity"] == rules["daily"][0]["start_equity"]
    assert result["comparisons"]["ai_vs_rules"]["days"][0]["delta"] > 0
    assert result["comparisons"]["ai_vs_rules"]["days"][0]["displaced"] == [
        "SIM001",
        "SIM003",
        "SIM004",
        "SIM005",
    ]


def test_future_tape_and_later_decisions_cannot_change_earlier_decision():
    data = example()
    before = evaluate(data)
    for q in data["observations"]:
        if q["at"][:10] > data["cycles"][0]["session_id"]:
            q.update(bid=50, ask=51)
    data["cycles"][1]["candidates"][1]["judgment"]["fit"] = 4
    after = evaluate(data)
    for name, arm in before["arms"].items():
        assert after["arms"][name]["rows"][:30] == arm["rows"][:30]
        assert after["arms"][name]["daily"][0] == arm["daily"][0]


def test_late_rank_does_not_fill_and_does_not_delay_features():
    data = example()
    j = data["cycles"][0]["candidates"][1]["judgment"]
    j["available_at"] = data["cycles"][0]["as_of"][:11] + "14:35:04Z"
    result = evaluate(data)
    row = result["arms"]["ai"]["rows"][1]
    assert row["reason"] == "late" and not row["selected"] and row["missing"]
    assert result["arms"]["features"]["rows"][1]["selected"]
    assert not result["comparisons"]["ai_vs_features"]["days"][0]["complete"]


def test_timing_only_does_not_backfill_a_new_symbol():
    data = example()
    data["cycles"][0]["candidates"][1]["judgment"]["timing"] = "wait"
    replay = prepare(data)
    assert set(picked(replay["timing_only"][:30])) == set(picked(replay["features"][:30])) - {
        "SIM002"
    }
    assert picked(replay["timing_only"][60:90]) == ["SIM002", "SIM007"]


def test_single_clock_delayed_entry_and_missing_data_distinguished():
    result = evaluate(example())
    paired = result["comparisons"]["ai_vs_features"]
    by_symbol = {p["symbol"]: p for p in paired["timing_changes"]}
    assert by_symbol["SIM002"]["control"]["net"] < 0 < by_symbol["SIM002"]["treatment"]["net"]
    assert by_symbol["SIM007"]["control"]["net"] > 0
    assert by_symbol["SIM007"]["treatment"]["reason"] == "entry_cap"
    assert paired["days"][1]["added"] == paired["days"][1]["displaced"] == []
    assert paired["days"][2]["delta"] == 0 and paired["days"][2]["complete"]
    assert paired["days"][3]["delta"] is None and not paired["days"][3]["complete"]
    assert paired["days"][4]["complete"] and paired["days"][4]["delta"] > 0
    assert paired["paired_days"] == 4 and paired["eligible"] == 35
    assert paired["status"] == "incomplete_coverage"
    assert paired["total_delta"] == pytest.approx(36.8221005)
    assert paired["delta_per_eligible"] == pytest.approx(paired["total_delta"] / 35)
    stats = result["arms"]["ai"]["metrics"]
    assert stats["abstention_rate"] == pytest.approx(1 / 36)
    assert stats["latency_ms"]["median"] == 1000
    assert stats["filled_only"]["mean_mae_pct"] < 0
    assert stats["filled_only"]["mean_mfe_pct"] > 0


def test_episode_is_only_one_bootstrap_unit_even_when_crossing_days():
    data = example()
    for cycle in data["cycles"]:
        cycle["episode_id"] = "one-selloff"
    pair = evaluate(data)["comparisons"]["ai_vs_features"]
    assert pair["independent_groups"] == 1
    assert pair["mean_day_delta_interval_95"] is None


def test_neither_timeout_nor_abstention_can_select_even_with_stale_score():
    data = example()
    for cycle in data["cycles"][-2:]:
        cycle["candidates"][1]["judgment"].update(timing="now", fit=100)
    result = evaluate(data)
    arm = result["arms"]["ai"]
    assert not any(r["execution"] for r in arm["rows"][-60:])
    assert arm["rows"][-59]["missing"]
    assert not arm["rows"][-29]["missing"]


def test_flow_and_cadence_pairs_are_separate():
    data = example()
    data["plan"].update(cadence_seconds=600, sample_seconds=300, flow_pair=True)
    data["plan"]["versions"]["flow"] = "estimated-flow-1"
    for c in data["cycles"]:
        for r in c["candidates"]:
            r["judgment_flow"] = deepcopy(r["judgment"])
    result = evaluate(data)
    assert result["comparisons"]["ai_flow_vs_ai"]["total_delta"] == 0
    assert len(result["arms"]["ai_fast"]["rows"]) == 180
    assert len(result["arms"]["features"]["rows"]) == 150
    assert result["comparisons"]["ai_fast_vs_ai"]["delta_per_eligible"] is None
    assert result["comparisons"]["ai_fast_vs_features_fast"]["same_clock"]


def test_vcp_requires_fresh_signal_evidence():
    data = example()
    data["plan"]["strategy"] = "vcp"
    for cycle in data["cycles"]:
        for r in cycle["candidates"]:
            r["vcp"] = {"status": "wait", "available_at": cycle["as_of"]}
    first = data["cycles"][0]["candidates"]
    for row in first[:3]:
        row["vcp"]["signal_close_at"] = "2025-01-06T14:35:00Z"
    first[0]["vcp"]["status"] = "confirmed"
    first[1]["vcp"].update(status="confirmed", expires_at="2025-01-06T14:35:01Z")
    first[2]["vcp"].update(status="confirmed", available_at="2025-01-06T14:35:03Z")
    del first[3]["vcp"]
    result = evaluate(data)
    arm = result["arms"]["vcp_5m"]
    assert picked(arm["rows"]) == ["SIM001"]
    assert arm["rows"][1]["reason"] == "vcp_expired"
    assert arm["rows"][2]["missing"] and arm["rows"][3]["missing"]
    assert result["comparisons"]["ai_vs_vcp_5m"]["days"][0]["delta"] is None


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["plan"].update(trained_through="2025-01-06T14:30:00Z"),
        lambda d: d["plan"].update(mode="live"),
        lambda d: d["plan"].update(cadence_seconds=90, sample_seconds=60),
        lambda d: d["plan"].update(strategy="vcp", cadence_seconds=60),
        lambda d: d["plan"].update(min_fit=True),
        lambda d: d["plan"].update(review_ms=-1),
        lambda d: d["plan"].update(flow_pair=True),
        lambda d: d["plan"]["sessions"][0].update(cutoffs=[]),
        lambda d: d["cycles"].pop(),
        lambda d: d["cycles"][0]["candidates"].reverse(),
        lambda d: d["cycles"][0]["candidates"][1].update(features_at="2025-01-06T14:36:00Z"),
        lambda d: d["cycles"][0]["candidates"][1]["judgment"].update(fit=101),
        lambda d: d["cycles"][0]["candidates"][1]["judgment"].update(
            available_at="2025-01-06T14:34:00Z"
        ),
    ],
)
def test_reject_mixed_versions_bad_cutoffs_and_lookahead(change):
    trial = example()
    change(trial)
    with pytest.raises(ValueError):
        evaluate(trial)


def test_outage_after_claim_does_not_erase_a_paired_session():
    data = example()
    for i in (1, 6):
        data["cycles"][1]["candidates"][i]["judgment"]["timing"] = "now"
    data["cycles"][2]["candidates"][1]["judgment"]["status"] = "timeout"
    r = evaluate(data)
    assert r["arms"]["ai"]["rows"][61]["reason"] == "episode_already_attempted"
    assert r["comparisons"]["ai_vs_features"]["days"][1]["delta"] == 0
    metrics = r["arms"]["ai"]["metrics"]
    assert metrics["unavailable_decisions"] == 2
    assert metrics["eligible_coverage"] == pytest.approx(34 / 36)


def test_repeated_judgments_count_even_when_orders_are_suppressed():
    data = example()
    data["plan"]["sessions"] = data["plan"]["sessions"][1:2]
    data["cycles"] = data["cycles"][1:3]
    day = data["cycles"][0]["session_id"]
    data["observations"] = [q for q in data["observations"] if q["at"].startswith(day)]
    for i in (1, 6):
        data["cycles"][0]["candidates"][i]["judgment"]["timing"] = "now"
        data["cycles"][1]["candidates"][i]["judgment"].update(
            status="abstained", timing=None, fit=None
        )
    arms = evaluate(data)["arms"]
    for name in ("selection_only", "timing_only", "ai"):
        stats = arms[name]["metrics"]
        assert stats["eligible"] == 4 and stats["selected"] == 2
        assert stats["exclusions"]["episode_already_attempted"] == 2
        assert stats["abstention_rate"] == 0.5
        assert stats["latency_ms"]["count"] == 4
    assert arms["features"]["metrics"]["latency_ms"]["count"] == 0


def test_timing_diagnostics_include_judgments_outside_the_fixed_cohort():
    data = example()
    data["cycles"][0]["candidates"][-1]["judgment"].update(
        status="abstained", timing=None, fit=None
    )
    timing = evaluate(data)["arms"]["timing_only"]
    assert timing["rows"][29]["reason"] == "outside_fixed_cohort"
    assert not timing["rows"][29]["selected"]
    assert timing["metrics"]["latency_ms"]["count"] == 36
    assert timing["metrics"]["abstention_rate"] == pytest.approx(2 / 36)


def test_speed_without_eligible_extra_cuts_is_inconclusive():
    data = example()
    data["plan"].update(cadence_seconds=600, sample_seconds=300)
    for row in data["cycles"][2]["candidates"]:
        row.update(eligible=False, reasons=["outside_setup"])
    result = evaluate(data)
    assert result["comparisons"]["features_fast_vs_features"]["status"] == "insufficient_evidence"


def test_normalized_vcp_requires_a_current_completed_slot():
    data = example()
    data["plan"]["strategy"] = "vcp"
    row = data["cycles"][0]["candidates"][0]
    signal = {
        "status": "confirmed",
        "available_at": "2025-01-06T14:35:00Z",
        "signal_close_at": "2025-01-06T14:35:00Z",
        "expires_at": "2025-01-06T15:00:00Z",
    }
    row.update(vcp=signal, expires_at="2025-01-06T15:00:00Z")
    assert prepare(data)["vcp_5m"][0]["expires_at"] == "2025-01-06T14:40:00Z"
    signal.update(available_at="2024-12-31T15:00:00Z")
    assert prepare(data)["vcp_5m"][0]["missing"]
    signal.update(available_at="2025-01-06T14:35:00Z", signal_close_at="2025-01-06T14:30:00Z")
    assert prepare(data)["vcp_5m"][0]["missing"]
    signal.update(signal_close_at="2025-01-06T14:35:00Z", signal_as_of="2025-01-06T14:35:01Z")
    assert prepare(data)["vcp_5m"][0]["missing"]


def test_timing_priority_stays_frozen_when_cash_is_scarce():
    data = example()
    data["plan"]["allocation_usd"] = 60000
    before = evaluate(data)["arms"]["timing_only"]
    assert before["daily"][1]["net"] > 0
    data["cycles"][2]["candidates"][6].update(feature_score=99, source_rank=1)
    after = evaluate(data)["arms"]["timing_only"]
    assert before["daily"] == after["daily"]
