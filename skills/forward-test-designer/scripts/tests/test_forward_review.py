import pytest
from forward_plan import make_plan
from forward_review import make_review


@pytest.fixture
def plan(simple):
    # 100 independent trades in 10 weeks, looks at 50 and 100, critical t about 2.01 and 1.98.
    return make_plan(simple(test__looks=[0.5, 1], sampling__max_weeks=10, coverage__window_weeks=2))


def rows(count, centre, half_width=4, day="2026-01-20"):
    """Outcomes alternate around the centre, so the mean is the centre."""
    return [
        [f"s{i}", day, f"e{i}", "closed", centre + (half_width if i % 2 else -half_width)]
        for i in range(count)
    ]


def check(plan, records, *, as_of="2026-02-15", looks=0, drawdown=5, monthly=0.2, sha=None):
    return make_review(
        plan,
        {
            "schema": "forward_test_review/1.0",
            "plan_sha256": sha or plan["plan_sha256"],
            "as_of": as_of,
            "looks_tested": looks,
            "records": records,
            "metrics": {"drawdown_percent": drawdown, "monthly_net_percent": monthly},
        },
    )


def test_keep_collecting_while_the_operating_objective_is_unmet(plan):
    # Mean 0.8, standard error 4 * sqrt(50 / 49) / sqrt(50) = 0.571, limits -0.35 and 1.95.
    result = check(plan, rows(50, 0.8))
    assert result["research_state"] == "KEEP_COLLECTING"
    assert result["operating_state"] == "UNMET"
    assert result["test"]["decision"] == "UNDECIDED"
    assert result["test"]["standard_error"] == pytest.approx(0.571, abs=1e-3)
    assert result["test"]["limits"] == pytest.approx([-0.348, 1.948], abs=2e-3)
    assert result["looks_tested"] == 1


def test_operating_objective_never_changes_the_research_state(plan):
    states = {check(plan, rows(50, 0.8), monthly=m)["research_state"] for m in (-9, 1, 9, None)}
    assert states == {"KEEP_COLLECTING"}
    assert check(plan, rows(50, 0.8), monthly=1)["operating_state"] == "MET"
    assert check(plan, rows(50, 0.8), monthly=None)["operating_state"] == "NOT_REPORTED"


def test_no_estimate_between_looks(plan):
    for count, looks in ((49, 0), (99, 1)):
        result = check(plan, rows(count, 9), looks=looks)
        assert result["research_state"] == "KEEP_COLLECTING" and result["test"] is None
    assert "99 independent events, the next look needs 100" in result["reasons"]


@pytest.mark.parametrize(
    "count, centre, state",
    [
        (50, 2, "EFFECT_SUPPORTED"),
        (50, -1, "NO_WORTHWHILE_EFFECT"),
        (100, 2, "EFFECT_SUPPORTED"),
        (100, 0.5, "INCONCLUSIVE"),
    ],
)
def test_outcomes_of_a_look(plan, count, centre, state):
    assert check(plan, rows(count, centre))["research_state"] == state


def test_deadline(plan):
    late = "2026-03-23"  # Ten weeks after 2026-01-12.
    clean = rows(30, 9)
    assert check(plan, clean, as_of=late)["research_state"] == "TOO_FEW_OBSERVATIONS"
    assert check(plan, clean, as_of="2026-03-22")["research_state"] == "KEEP_COLLECTING"
    assert check(plan, rows(50, 0.8), as_of=late)["research_state"] == "TOO_FEW_OBSERVATIONS"


@pytest.mark.parametrize("when", ["2026-03-23", "2026-06-05"])
def test_late_signals_cannot_supply_a_look(plan, when):
    with pytest.raises(ValueError, match="outside the observation"):
        check(plan, rows(100, 5, day=when), as_of="2026-06-06")


def test_late_review_uses_only_the_planned_window(plan):
    records = rows(100, 5, day="2026-03-22")
    result = check(plan, records, as_of="2026-06-06")
    assert result["research_state"] == "EFFECT_SUPPORTED"
    assert result["elapsed_weeks"] == 10
    assert len(result["windows"]) == 5


def test_risk_limit_comes_first(plan):
    result = check(plan, rows(50, 2), drawdown=15.1)
    assert result["research_state"] == "STOP_RISK_LIMIT" and result["test"] is None
    assert check(plan, rows(50, 2), drawdown=15)["research_state"] == "EFFECT_SUPPORTED"
    assert check(plan, rows(50, 2), drawdown=None)["research_state"] == "REPAIR_DATA"


def test_missed_signals_block_the_test(plan):
    missed = [[f"m{i}", "2026-01-20", f"x{i}", "missed", None] for i in range(6)]
    # 50 of 55 complete is 90.9%, 50 of 56 is 89.3%. The minimum is 90%.
    assert check(plan, rows(50, 2) + missed[:5])["research_state"] == "EFFECT_SUPPORTED"
    result = check(plan, rows(50, 2) + missed)
    assert result["research_state"] == "REPAIR_DATA" and result["test"] is None


def test_every_finished_window_needs_its_own_coverage(plan):
    late = [["m", "2026-02-20", "m", "missed", None], ["k", "2026-02-20", "k", "closed", 1]]
    records = rows(60, 2) + late
    # The window from 2026-02-09 ends on 2026-02-22 and is 50% complete.
    assert check(plan, records, as_of="2026-02-21")["research_state"] == "EFFECT_SUPPORTED"
    result = check(plan, records, as_of="2026-02-22")
    assert result["research_state"] == "REPAIR_DATA"
    assert "window from 2026-02-09" in result["reasons"][0]
    assert [w["finished"] for w in result["windows"]] == [True, True, True]
    assert result["windows"][1]["complete_rate"] is None


def test_denominators(plan):
    base = [[f"c{i}", "2026-01-20", f"c{i}", "closed", 1] for i in range(6)]
    base += [["o", "2026-01-20", "o", "open", None], ["m", "2026-01-20", "m", "missed", None]]
    base += [[f"u{i}", "2026-01-20", f"u{i}", "unfilled", None] for i in range(2)]
    found = check(plan, base)["coverage"]
    assert found["eligible_signals"] == 10
    assert found["decision_rate"] == pytest.approx(9 / 10)
    assert found["fill_rate"] == pytest.approx(7 / 9, abs=1e-5)
    assert found["complete_rate"] == pytest.approx(6 / 9, abs=1e-5)


def test_events_average_their_trades_and_wait_for_open_ones(plan):
    records = rows(50, 2)
    # A second trade in event e0 (outcome -2) with outcome 6 makes that event 2, not 2 events.
    twin = ["t", "2026-01-21", "e0", "closed", 6]
    result = check(plan, [*records, twin])
    assert result["independent_events"] == 50
    assert result["test"]["mean"] == pytest.approx(2 + 4 / 50)
    waiting = check(plan, [*records, ["t", "2026-01-21", "e0", "open", None]])
    assert waiting["independent_events"] == 49 and waiting["test"] is None


def test_two_sided_effect_against(simple):
    plan = make_plan(simple(test__alternative="two_sided", sampling__max_weeks=10))
    assert check(plan, rows(100, -3))["research_state"] == "EFFECT_AGAINST"


def test_review_errors(plan, simple):
    good = rows(50, 1)
    cases = [
        ("duplicate signal", [good[0], good[0]]),
        ("outside the observation", [["s", "2026-01-11", "e", "closed", 1]]),
        ("outside the observation", [["s", "2026-02-16", "e", "closed", 1]]),
        ("status must be", [["s", "2026-01-20", "e", "done", 1]]),
        ("only a closed signal", [["s", "2026-01-20", "e", "open", 1]]),
        ("outcome", [["s", "2026-01-20", "e", "closed", None]]),
        ("expected \\[signal_id", [["s"]]),
        ("all event outcomes are equal", rows(50, 1, half_width=0)),
    ]
    for text, records in cases:
        with pytest.raises(ValueError, match=text):
            check(plan, records)
    with pytest.raises(ValueError, match="already used"):
        check(plan, good, looks=2)
    with pytest.raises(ValueError, match="before the observation start"):
        check(plan, [], as_of="2026-01-11")
    with pytest.raises(ValueError, match="another plan"):
        check(plan, good, sha="0" * 64)
    with pytest.raises(ValueError, match="has no look"):
        check(make_plan(simple(history__spread=None)), good)


@pytest.mark.parametrize("drawdown, state", [(0, "REPAIR_DATA"), (100, "STOP_RISK_LIMIT")])
def test_unresolved_session_never_consumes_a_look(plan, drawdown, state):
    review = {
        "schema": "forward_test_review/1.0",
        "plan_sha256": plan["plan_sha256"],
        "as_of": "2026-02-15",
        "looks_tested": 0,
        "records": rows(50, 9),
        "metrics": {"drawdown_percent": drawdown},
    }
    result = make_review(plan, review, incomplete_sessions=True)
    assert result["research_state"] == state
    assert result["looks_tested"] == 0
    assert result["test"] is None
