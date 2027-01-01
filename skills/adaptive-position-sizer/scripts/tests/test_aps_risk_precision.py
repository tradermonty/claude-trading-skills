"""Risk comparisons must preserve the mean through the inclusive gate."""

import math

import pytest
from aps_evidence import CONTROLS, decide, performance

DAY = dict(open_risk_pct=0, peak_exposure_pct=0, exposure_pct=0, turnover=0, costs=0)
CONFIG = dict(
    complete_opportunities=True,
    holdout_used=False,
    min_sessions=2,
    min_trades=1,
    min_coverage=0.5,
    min_sharpe_gain=0,
    risk_tolerance=0.1,
)


def metrics(risks):
    days = [dict(DAY, net_return=r) for r in (0.01, -0.01)]
    return performance(days, [dict(shares=int(r > 0), effective_risk_pct=r) for r in risks])


@pytest.mark.parametrize(
    "control,ridge,outside",
    [
        ([0.1, 0, 0], [0.11, 0, 0], False),
        ([0.1, 0, 0], [0.09, 0, 0], False),
        ([0.1, 0, 0], [math.nextafter(0.11, math.inf), 0, 0], True),
        ([0.1, 0, 0], [math.nextafter(0.09, 0), 0, 0], True),
        ([0.2, 0.2, 0.2], [0.22, 0.22, math.nextafter(0.22, math.inf)], True),
    ],
)
def test_risk_gate_compares_unrounded_means(control, ridge, outside):
    policies = {k: metrics(control) for k in CONTROLS}
    policies["ridge"] = dict(metrics(ridge), sharpe=1.0)
    status, reasons = decide(policies, {"lower": 0.1}, CONFIG, 1, True)
    if outside:
        assert status == "INCONCLUSIVE"
        assert set(reasons) == {f"risk_mismatch_{k}" for k in CONTROLS}
    else:
        assert (status, reasons) == ("FORWARD_TEST_CANDIDATE", [])


def test_mean_risk_includes_zero_fills_and_accepts_empty_samples():
    assert metrics([])["risk_pct"] == 0
    assert metrics([0.2, 0.1, 0])["risk_pct"] == pytest.approx(0.1)
