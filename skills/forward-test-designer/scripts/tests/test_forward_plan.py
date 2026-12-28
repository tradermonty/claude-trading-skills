import copy

import pytest
from forward_inputs import digest
from forward_plan import make_plan


def test_hand_example_in_weeks(simple):
    # 398 trades at 10 a week are 39.8 weeks, at 2 a week 199 weeks.
    frequent = make_plan(simple())["requirement"]
    rare = make_plan(simple(sampling__signals_per_week=2))["requirement"]
    assert frequent["independent_events"] == rare["independent_events"] == 398
    assert frequent["normal_formula_events"] == pytest.approx(395.68, abs=0.01)
    assert frequent["weeks"] == pytest.approx(39.8)
    assert rare["weeks"] == pytest.approx(199)
    # Poisson arrivals: 398 plus and minus 1.2816 * sqrt(398) = 25.57 events.
    assert frequent["weeks_80_percent_range"] == pytest.approx([37.24, 42.36], abs=0.01)


def test_clusters_double_the_trades(simple):
    plan = make_plan(simple(sampling__cluster_size=3, sampling__correlation=0.5))
    need = plan["requirement"]
    # 395.68 * (1 + 2 * 0.5) / 3 = 263.79 events. statsmodels: 265.15 with the t correction.
    assert need["normal_formula_events"] == pytest.approx(263.79, abs=0.01)
    assert (need["independent_events"], need["complete_trades"]) == (266, 798)
    assert need["weeks"] == pytest.approx(79.8)


def test_alpha_is_divided_by_looks_and_strategies(simple):
    plan = make_plan(simple(test__looks=[0.5, 1], test__strategies_tested=5))
    assert plan["alpha_per_test"] == pytest.approx(0.005)
    # (2.5758 + 0.8416)^2 * 64 = 747.4
    assert plan["requirement"]["normal_formula_events"] == pytest.approx(747.45, abs=0.05)


def test_missed_records_need_more_signals(simple):
    need = make_plan(simple(sampling__complete_rate=0.8))["requirement"]
    assert need["eligible_signals"] == 498  # 398 / 0.8 = 497.5
    assert need["weeks"] == pytest.approx(49.75)


def test_spread_interval_moves_the_count(simple):
    need = make_plan(simple(history__independent_events=20))["requirement"]
    # Spread 4 with 19 df: 4 * sqrt(19 / 32.852) = 3.042 and 4 * sqrt(19 / 8.907) = 5.842.
    assert need["spread_95_percent_interval"] == pytest.approx([3.042, 5.842], abs=0.007)
    # 6.1826 * (3.042 / 0.5)^2 = 228.8 and 6.1826 * (5.842 / 0.5)^2 = 844.0
    assert need["events_for_spread_interval"] == pytest.approx([231, 846], abs=3)


@pytest.mark.parametrize(
    "change, text",
    [
        ({"history__spread": None}, "spread of outcomes is unknown"),
        ({"history__independent_events": 19}, "19 independent events"),
        ({"sampling__cluster_size": 3}, "correlation inside an event is unknown"),
    ],
)
def test_inputs_that_cannot_support_a_count(simple, change, text):
    plan = make_plan(simple(**change))
    assert plan["status"] == "NO_ESTIMATE"
    assert plan["requirement"] is plan["planned"] is plan["simulation"] is None
    assert plan["looks"] == [] and text in " ".join(plan["reasons"])


def test_short_calendar_shows_what_the_sample_can_detect(simple):
    plan = make_plan(simple(sampling__max_weeks=10))
    assert plan["status"] == "UNDERPOWERED"
    assert plan["requirement"]["independent_events"] == 398
    assert plan["planned"]["independent_events"] == 100
    # scipy nct: 100 events, effect 0.125 spreads. statsmodels: 1.00146 is detectable.
    assert plan["planned"]["power_for_worthwhile_effect"] == pytest.approx(0.343329, abs=1e-6)
    assert plan["planned"]["detectable_effect"] == pytest.approx(1.00146, abs=1e-4)


def test_too_few_events_make_no_test(simple):
    plan = make_plan(simple(sampling__signals_per_week=0.5, sampling__max_weeks=39))
    assert plan["status"] == "TOO_FEW_EVENTS"
    assert plan["requirement"]["independent_events"] == 398
    assert plan["planned"] is None and plan["looks"] == []
    assert make_plan(simple(sampling__signals_per_week=0.5, sampling__max_weeks=40))["looks"]


def test_large_effect_keeps_the_minimum(simple):
    plan = make_plan(simple(effects__worthwhile=8, effects__weaker=4))
    assert plan["planned"]["independent_events"] == 20
    assert "raised to the minimum" in " ".join(plan["warnings"])


def test_sensitivity(demo):
    rows = {row["case"]: row for row in make_plan(demo())["sensitivity"]}
    # statsmodels: 336.81 events as planned, 525.18 with the higher spread, 1341.46 for the weaker
    # effect. scipy nct.sf: power 0.50516 with 168 events and 0.70607 with 269.
    base = rows["as planned"]
    assert base["events_needed"] == base["events_by_planned_end"] == 337
    # Half the signals: the same events, twice the weeks, half the events by the planned end.
    half = rows["half the signals"]
    assert half["events_needed"] == 337 and half["events_by_planned_end"] == 168
    assert half["weeks_needed"] == pytest.approx(2 * base["weeks_needed"], rel=1e-5)
    fewer = rows["20% fewer complete records"]
    assert fewer["weeks_needed"] == pytest.approx(base["weeks_needed"] / 0.8, rel=1e-5)
    assert fewer["events_by_planned_end"] == 269  # 337 * 0.8 = 269.6
    assert half["power_at_planned_end"] == pytest.approx(0.50516, abs=1e-5)
    assert fewer["power_at_planned_end"] == pytest.approx(0.70607, abs=1e-5)
    assert rows["spread 25% higher"]["events_needed"] == 526
    assert rows["weaker effect"]["events_needed"] == 1342
    powers = [row["power_at_planned_end"] for name, row in rows.items() if name != "as planned"]
    assert max(powers) < base["power_at_planned_end"]


def test_scenarios_and_seed(demo):
    plan = make_plan(demo())
    names = [row["name"] for row in plan["simulation"]["scenarios"]]
    assert names == ["no effect", "weaker", "worthwhile", "historical"]
    assert make_plan(demo()) == plan
    assert make_plan(demo(seed=2))["simulation"] != plan["simulation"]
    bare = make_plan(demo(effects__historical=None))
    assert len(bare["simulation"]["scenarios"]) == 3
    assert "No historical estimate" in " ".join(bare["warnings"])


def test_warnings(demo):
    text = " ".join(make_plan(demo(sampling__correlation=0))["warnings"])
    assert "treated as independent" in text
    text = " ".join(make_plan(demo(sampling__complete_rate=0.85))["warnings"])
    assert "below the minimum this plan demands" in text


def test_looks_use_event_counts_and_dates(simple):
    looks = make_plan(simple(test__looks=[0.5, 1]))["looks"]
    assert [look["independent_events"] for look in looks] == [253, 505]
    # 253 trades at 10 a week are 25.3 weeks, 177.1 days, so 178 days after 2026-01-12.
    assert looks[0]["expected_date"] == "2026-07-09"


def test_look_that_is_too_early(simple):
    with pytest.raises(ValueError, match="below 20. Use a share of at least 0.040"):
        make_plan(simple(test__looks=[0.02, 1]))


def test_simulation_has_a_limit(simple):
    change = {"effects__worthwhile": 0.05, "effects__weaker": 0.01, "simulations": 100_000}
    with pytest.raises(ValueError, match="Lower simulations"):
        make_plan(simple(**change))


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"outcomes_seen": True}, "outcomes were seen"),
        ({"prepared_on": "2026-01-12"}, "starts on or before"),
        (
            {
                "history__periods": [
                    {"start": "2025-01-01", "end": "2026-01-12", "used_for_selection": True}
                ]
            },
            "overlaps selection data",
        ),
    ],
)
def test_retrospective_plans_say_so(simple, change, reason):
    timing = make_plan(simple(**change))["timing"]
    assert timing["label"] == "RETROSPECTIVE" and reason in timing["reasons"][0]


def test_prospective_plan(simple):
    assert make_plan(simple())["timing"] == {"label": "PROSPECTIVE", "reasons": []}


def test_amendment_keeps_and_links_the_original(simple):
    first = make_plan(simple())
    kept = copy.deepcopy(first)
    change = {
        "prepared_on": "2026-03-01",
        "amendment_reason": "Fewer signals than expected",
        "sampling__signals_per_week": 5,
    }
    second = make_plan(simple(**change), first)
    assert first == kept and second["version"] == 2
    assert second["amends"]["plan_sha256"] == first["plan_sha256"]
    assert second["amends"]["changed"]["sampling"]["before"]["signals_per_week"] == 10
    assert second["timing"]["label"] == "AMENDED_DURING_OBSERVATION"
    seen = make_plan(simple(**change, outcomes_seen=True), first)
    assert seen["timing"]["label"] == "RETROSPECTIVE"
    late = make_plan(simple(outcomes_seen=True))
    third = make_plan(simple(amendment_reason="x", seed=5), late)
    assert "the amended plan was retrospective" in third["timing"]["reasons"]


def test_amendment_errors(simple):
    first = make_plan(simple())
    with pytest.raises(ValueError, match="needs --amends"):
        make_plan(simple(amendment_reason="x"))
    with pytest.raises(ValueError, match="needs amendment_reason"):
        make_plan(simple(seed=3), first)
    with pytest.raises(ValueError, match="changes nothing"):
        make_plan(simple(amendment_reason="x"), first)
    with pytest.raises(ValueError, match="same observation_start"):
        make_plan(simple(amendment_reason="x", observation_start="2026-02-01"), first)
    with pytest.raises(ValueError, match="dated before"):
        make_plan(simple(amendment_reason="x", prepared_on="2026-01-01"), first)
    first["design"]["effects"]["worthwhile"] = 0.1
    with pytest.raises(ValueError, match="changed after it was written"):
        make_plan(simple(amendment_reason="x", seed=3), first)


def test_digests(simple):
    plan = make_plan(simple())
    assert plan["design_sha256"] == digest(simple())
    body = {key: value for key, value in plan.items() if key != "plan_sha256"}
    assert plan["plan_sha256"] == digest(body)
    assert plan["authorization"] == "RESEARCH_ONLY"


@pytest.mark.parametrize(
    "path, value",
    [
        ("schema", "other"),
        ("plan_id", "Bad ID"),
        ("strategy_version", ""),
        ("prepared_on", "2026-1-5"),
        ("prepared_on", 5),
        ("outcomes_seen", 0),
        ("hypothesis", " "),
        ("comparator__design", "independent_groups"),
        ("test__alternative", "less"),
        ("test__alpha", 0.5),
        ("test__power", True),
        ("test__strategies_tested", 0),
        ("test__looks", [0.5]),
        ("test__looks", [1, 0.5]),
        ("test__looks", [0.1 * n for n in range(1, 12)]),
        ("effects__weaker", 0.5),
        ("effects__worthwhile", 0),
        ("history__spread", 0),
        ("history__periods", [{"start": "2025-02-01", "end": "2025-01-01"}]),
        ("history__periods", None),
        ("sampling__correlation", 1.1),
        ("sampling__cluster_size", 1.5),
        ("coverage__window_weeks", 0),
        ("risk_limits", []),
        ("risk_limits", [{"metric": "monthly_net_percent", "at_most": 1}]),
        ("reopen_when", [""]),
        ("simulations", 10),
        ("seed", -1),
        ("extra", 1),
    ],
)
def test_invalid_designs(demo, path, value):
    with pytest.raises(ValueError):
        make_plan(demo(**{path: value}))
