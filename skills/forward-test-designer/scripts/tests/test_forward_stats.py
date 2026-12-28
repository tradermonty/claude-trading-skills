"""Expected values come from hand calculations, printed t tables or other software."""

import math

import forward_stats as fs
import pytest


# Printed Student t table, one-sided.
@pytest.mark.parametrize(
    "tail, df, value",
    [
        (0.05, 19, 1.729),
        (0.05, 30, 1.697),
        (0.05, 120, 1.658),
        (0.025, 19, 2.093),
        (0.025, 60, 2.000),
        (0.01, 30, 2.457),
        (0.005, 24, 2.797),
    ],
)
def test_critical_values_match_the_printed_table(tail, df, value):
    assert fs.critical_t(tail, df) == pytest.approx(value, abs=6e-4)


def test_hand_example_of_the_normal_formula():
    # (1.6449 + 0.8416)^2 = 6.1826, times (4 / 0.5)^2 = 64, is 395.7.
    assert fs.normal_events(0.5, 4, 0.05, 0.8, "greater") == pytest.approx(395.68, abs=0.01)
    # Two-sided: (1.9600 + 0.8416)^2 * 64 = 502.3.
    assert fs.normal_events(0.5, 4, 0.05, 0.8, "two_sided") == pytest.approx(502.33, abs=0.01)


# statsmodels 0.14.6 TTestPower.solve_power gives 397.04, 1584.09, 504.25 and 26.14.
@pytest.mark.parametrize(
    "effect, spread, alternative, events",
    [
        (0.5, 4, "greater", 398),
        (0.25, 4, "greater", 1585),
        (0.5, 4, "two_sided", 505),
        (0.5, 1, "greater", 27),
    ],
)
def test_required_events_match_independent_software(effect, spread, alternative, events):
    assert fs.required_events(effect, spread, 0.05, 0.8, alternative) == events
    assert fs.power(events - 1, effect, spread, 0.05, alternative) < 0.8


# scipy 1.17.1 t.isf at the smallest tail a design can ask for.
def test_critical_value_far_in_the_tail():
    assert fs.critical_t(5e-7, 19) == pytest.approx(7.069118, rel=1e-6)


# scipy 1.17.1 nct.sf, 20 and 100 events, one-sided 5%.
def test_power_matches_the_noncentral_t_distribution():
    assert fs.power(20, 0.5, 1, 0.05, "greater") == pytest.approx(0.695149, abs=1e-6)
    assert fs.power(100, 0.125, 1, 0.05, "greater") == pytest.approx(0.343329, abs=1e-6)


def test_power_without_an_effect_is_alpha():
    for alternative in ("greater", "two_sided"):
        assert fs.power(50, 0, 1, 0.05, alternative) == pytest.approx(0.05, abs=1e-6)
        assert fs.power(200_000, 0, 1, 0.05, alternative) == pytest.approx(0.05, abs=1e-6)
    assert fs.power(1, 5, 1, 0.05, "greater") == 0


def test_large_counts_stop_at_the_normal_formula():
    # Effect 0.001 of a spread of 1: 6.18256 million.
    events = fs.required_events(0.001, 1, 0.05, 0.8, "greater")
    assert events == pytest.approx(6_182_557, abs=2)


def test_event_spread():
    # Three trades, correlation 0.5: variance 16 * (1 + 2 * 0.5) / 3 = 10.667.
    assert fs.event_spread(4, 3, 0.5) == pytest.approx(math.sqrt(32 / 3))
    assert fs.event_spread(4, 3, 0) == pytest.approx(4 / math.sqrt(3))
    assert fs.event_spread(4, 3, 1) == fs.event_spread(4, 1, 0) == 4


def test_detectable_effect_inverts_the_power():
    # statsmodels TTestPower.solve_power: 0.49939 with 398 events.
    assert fs.detectable_effect(398, 4, 0.05, 0.8, "greater") == pytest.approx(0.4994, abs=1e-4)


def test_spread_interval_matches_the_chi_square_table():
    # Chi-square with 19 df: 8.907 and 32.852. The count moves with the square, 0.58 to 2.13.
    low, high = fs.spread_interval(1, 20)
    assert low == pytest.approx(math.sqrt(19 / 32.852), abs=2e-3)
    assert high == pytest.approx(math.sqrt(19 / 8.907), abs=2e-3)


@pytest.mark.parametrize(
    "mean, alternative, verdict",
    [
        # Standard error 1 and cut 2: limits are mean - 2 and mean + 2, worthwhile effect 5.
        (2.5, "greater", "NO_WORTHWHILE_EFFECT"),
        (3.5, "greater", "EFFECT_SUPPORTED"),
        (-9, "greater", "NO_WORTHWHILE_EFFECT"),
        (0, "two_sided", "NO_WORTHWHILE_EFFECT"),
        (-9, "two_sided", "EFFECT_AGAINST"),
        (9, "two_sided", "EFFECT_SUPPORTED"),
    ],
)
def test_decision_limits(mean, alternative, verdict):
    assert fs.decide(mean, 1, 2, 5, alternative) == verdict


def test_wide_limits_decide_nothing():
    assert fs.decide(1, 1, 2, 2.5, "greater") == "UNDECIDED"
    assert fs.decide(-1, 1, 2, 2.5, "two_sided") == "UNDECIDED"


def run(looks, *, size=1, rho=0, alpha=0.05, alternative="greater", runs=4000):
    setup = {
        "size": size,
        "correlation": rho,
        "alternative": alternative,
        "spread": 4,
        "alpha_per_test": alpha,
        "worthwhile": 0.5,
    }
    effects = {"no effect": 0, "worthwhile": 0.5}
    return fs.simulate(looks, setup, effects, runs=runs, seed=1336)


def rate(result, scenario, outcome="EFFECT_SUPPORTED"):
    found = {s["name"]: s["outcomes"] for s in result["scenarios"]}
    return found[scenario][outcome]["rate"]


def test_clustered_simulation_agrees_with_theory():
    # 266 events of 3 trades, correlation 0.5. Tolerances are three standard errors.
    result = run([266], size=3, rho=0.5)
    assert rate(result, "no effect") == pytest.approx(0.05, abs=0.0104)
    assert rate(result, "worthwhile") == pytest.approx(0.80, abs=0.019)
    # Treating the trades as independent: 1 - Phi(1.645 / sqrt(2)) = 12.2%.
    ignored = result["false_alarms_if_clusters_ignored"]["rate"]
    assert ignored == pytest.approx(0.1224, abs=0.0156)


def test_two_looks():
    result = run([199, 398], alpha=0.025, runs=2000)
    # Two looks at an undivided 5%: 8.0% from the bivariate normal distribution.
    unsplit = result["false_alarms_without_look_control"]["rate"]
    assert unsplit == pytest.approx(0.080, abs=0.0182)
    # Divided, the total stays at or below 5%, plus three standard errors.
    assert rate(result, "no effect") <= 0.05 + 0.0147


def test_two_sided_false_alarms_split_between_the_directions():
    result = run([100], alternative="two_sided", runs=2000)
    for side in ("EFFECT_SUPPORTED", "EFFECT_AGAINST"):
        assert rate(result, "no effect", side) == pytest.approx(0.025, abs=0.0105)


def test_seed_fixes_the_simulation():
    assert run([50], runs=1000) == run([50], runs=1000)
