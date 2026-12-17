"""Break-even and DSR edge cases found in review."""

import math

import auditor_stats as st
import evidence_builder as eb
import fixture_builder as fb
import shadow_builder as sb

P = 252


def test_breakeven_is_undefined_when_cost_wipes_out_a_period_return():
    n = 80
    rs = [0.002] * n
    rc = [0.001] * n
    ts = [0.0] * n
    tc = [1.0] * n  # the comparator pays the full cost every day
    tc[10] = 1.0
    ts[10] = 0.0
    # At 1000 bps the comparator loses 10% a day: 1 + r stays positive, so make it worse.
    tc = [20.0] * n
    c_star, note = st.breakeven_cost(rs, rc, ts, tc, "annualized_return", "higher_is_better", P)
    assert c_star is None
    assert "no break-even" in note


def test_breakeven_not_spurious_when_only_the_comparator_is_wiped_out():
    n = 80
    rs = [0.003] * n
    rc = [0.0] * n
    ts = [0.01] * n
    tc = [30.0] * n
    c_star, _ = st.breakeven_cost(rs, rc, ts, tc, "total_return", "higher_is_better", P)
    assert c_star is None or c_star == 0.0 or math.isinf(c_star)
    assert c_star is None


def test_breakeven_known_root_is_still_found():
    n = 100
    rs = [0.001] * n
    rc = [0.0] * n
    ts = [1.0] * n
    tc = [0.0] * n
    c_star, _ = st.breakeven_cost(rs, rc, ts, tc, "mean_excess_return", "higher_is_better", P)
    assert abs(c_star - 10.0) < 1e-6


def test_cost_stress_probe_is_not_tested_when_break_even_is_undefined(tmp_path):
    case = sb.shadow_case(tmp_path / "c")
    dates, rs, rb, _ = sb.make_returns(3, 0.0006)
    case.add_series("benchmark", "benchmark", dates, sb._nav(rb), turnover=[30.0] * len(dates))
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    probe = fb.probe_of(report, "A4", "cost_stress")
    assert probe["status"] == "NOT_TESTED"
    assert "break-even" in probe["reason"]
    assert report["disposition"] != "SHADOW_REVIEW_CANDIDATE"


def test_dsr_with_identical_trial_sharpes_is_not_a_deflated_value():
    returns = [0.001 * ((i * 7) % 11 - 4) for i in range(120)]
    result, reason = st.deflated_sharpe(returns, [0.05] * 6, 6)
    assert result is None
    assert "identical" in reason


def test_dsr_probe_through_the_cli_reports_no_deflation(tmp_path):
    case = sb.shadow_case(tmp_path / "c")
    doc = eb.ledger_doc()
    for trial in doc["trials"]:
        trial["sharpe"] = 0.05
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(doc))
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    probe = fb.probe_of(report, "A6", "deflated_sharpe")
    assert probe["status"] in ("NOT_TESTED", "WARN")
    assert "identical" in probe["reason"]
    assert probe["observed"] is None or "dsr" not in probe["observed"]
