"""Regression tests proposed for tradermonty/claude-trading-skills #1075.

Run with pytest from the repository root, or put this file under
skills/trading-strategy-auditor/scripts/tests/. All inputs are synthetic.
The tests state the proposed behavior and include positive controls.
"""

import json
import sys
from datetime import date
from pathlib import Path

import pytest

for root in (Path.cwd(), *Path(__file__).resolve().parents):
    scripts = root / "skills" / "trading-strategy-auditor" / "scripts"
    if (scripts / "tests" / "fixture_builder.py").is_file():
        sys.path[:0] = [str(scripts / "tests"), str(scripts)]
        break
else:
    raise RuntimeError("Run from the root of the claude-trading-skills checkout.")

import fixture_builder as fb


def run(case):
    code, report, folder = fb.run_cli(case.write(), case.root / "out")
    assert code == 0, "Expected a report, including for a nonfatal manifest error"
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    return report, folder


def stop_case(tmp_path, limit=0.15, low=80):
    case = fb.standard_case(tmp_path)
    claim = case.manifest["claim"]
    claim["risk_limits"]["max_drawdown"] = limit
    claim["decision_criteria"]["stop_rules"] = [{"kind": "risk_limit_breached"}]
    days = fb.weekdays()
    case.add_series("strategy", "strategy", days, [100] * (len(days) - 1) + [low])
    return case


def add_fills(case, rows):
    header = "date,symbol,side,quantity,price,fees,decision_date\n"
    scope = {"run_id": fb.RUN_ID, "period": {"start": "2024-01-01", "end": "2025-01-15"}}
    case.add_file("fills", "fills_csv", "fills.csv", header + rows, scope=scope)
    case.manifest["fills"] = {"artifact_id": "fills"}


def report_metric(case, metric, value, convention):
    case.add_file("rep", "report_document", "report.txt", f"{metric} = {value}\n")
    case.manifest["claim"]["reported_metrics"] = [
        {"metric": metric, "value": value, "source_artifact": "rep", "convention": convention}
    ]


def portfolios(case, capital=100, policies=True):
    days = fb.weekdays()
    kwargs = {"rebalance": "monthly", "cost_model": "10 bps"} if policies else {}
    case.add_series(
        "base", "base_portfolio", days, fb.nav_path(days, 21), initial_capital=100, **kwargs
    )
    case.add_series(
        "withc",
        "portfolio_with_candidate",
        days,
        fb.nav_path(days, 22),
        initial_capital=capital,
        **kwargs,
    )
    case.manifest["claim"].update(claim_scope="portfolio", goal="diversifier")


def test_r01_drawdown_equal_to_limit(tmp_path):
    report, _ = run(stop_case(tmp_path, low=85))
    assert report["disposition"] == "HOLD"
    assert report["stop_rules"][0]["met"] is False


def test_r02_cutoff_precedes_only_loss(tmp_path):
    case = stop_case(tmp_path)
    case.manifest["as_of"] = "2024-12-30"
    report, _ = run(case)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize(
    "goal,field,data",
    [
        ("income", "distributions", "date,amount_per_unit\n2030-03-15,1.0\n"),
        ("rebound", "episodes", "entry_date,exit_date\n2030-03-15,2030-04-15\n"),
    ],
)
def test_r02_future_records_are_not_goal_evidence(tmp_path, goal, field, data):
    case = stop_case(tmp_path)
    case.manifest["claim"]["goal"] = goal
    case.add_file("extra", field + "_csv", "extra.csv", data)
    case.manifest[field] = {"artifact_id": "extra"}
    report, _ = run(case)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    if not report["manifest_errors"]:
        assert fb.probe_of(report, "A5", "goal_inputs")["status"] != "PASS"


@pytest.mark.parametrize(
    "metric,convention",
    [
        ("trade_count", {"unit": "fills"}),
        ("total_costs", {"currency": "USD", "includes": "fees_only"}),
    ],
)
def test_r03_outside_fills_do_not_invalidate_correct_count(tmp_path, metric, convention):
    case = fb.standard_case(tmp_path)
    add_fills(
        case,
        "2024-01-03,SYNTH,buy,10,100,1,2024-01-02\n"
        "2025-01-14,SYNTH,sell,10,100,1,2025-01-13\n"
        "2025-01-15,SYNTH,buy,10,100,1,2025-01-14\n",
    )
    report_metric(case, metric, 1, convention)
    report, _ = run(case)
    assert report["disposition"] != "INVALID_BACKTEST"
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    if probe["status"] != "NOT_TESTED":
        assert probe["observed"][0]["recomputed"] == 1


def test_r04_short_act365_cagr_not_compared_to_raw_return(tmp_path):
    end = date(2024, 7, 2)
    days = fb.weekdays(end=end)
    case = fb.standard_case(tmp_path)
    case.manifest["claim"]["period"]["end"] = end.isoformat()
    case.add_series("strategy", "strategy", days, [100] * (len(days) - 1) + [110])
    annualized = 1.1 ** (365.25 / (end - days[0]).days) - 1
    report_metric(case, "cagr", annualized, {"day_count": "act_365_25", "period": "claim_period"})
    report, _ = run(case)
    assert report["disposition"] != "INVALID_BACKTEST"
    assert fb.probe_of(report, "A1", "reported_vs_recomputed")["status"] in {"PASS", "NOT_TESTED"}


def test_r05_missing_flag_cannot_hide_known_dividend_mismatch(tmp_path):
    case = stop_case(tmp_path)
    case.manifest["series"][1]["total_return"] = False
    days = fb.weekdays()
    case.add_series("third", "control", days, fb.nav_path(days, 8), total_return=None)
    report, _ = run(case)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert "total_return_mismatch" in fb.blocker_codes(report)


@pytest.mark.parametrize("start,end", [("2020-03-01", "2020-04-15"), ("2024-01-02", "2024-12-31")])
def test_r06_hedge_needs_stress_and_normal_samples(tmp_path, start, end):
    case = stop_case(tmp_path)
    portfolios(case)
    case.manifest["claim"]["goal"] = "hedge"
    case.manifest["stress_windows"] = [{"id": "w1", "label": "Stress", "start": start, "end": end}]
    report, _ = run(case)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    if not report["manifest_errors"]:
        assert fb.probe_of(report, "A10", "hedge_split")["status"] != "PASS"


@pytest.mark.parametrize("capital,policies", [(200, True), (100, False)])
def test_r07_funded_identity_requires_evidence(tmp_path, capital, policies):
    case = stop_case(tmp_path)
    portfolios(case, capital=capital, policies=policies)
    report, _ = run(case)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    if not report["manifest_errors"]:
        assert fb.probe_of(report, "A10", "funded_identity")["status"] != "PASS"


def test_r08_missing_calendar_cannot_validate_same_day_next_open(tmp_path):
    case = fb.standard_case(tmp_path)
    case.manifest["calendar"] = None
    add_fills(case, "2024-01-03,SYNTH,buy,10,100,1,2024-01-03\n")
    report, _ = run(case)
    assert fb.probe_of(report, "A4", "fills_sanity")["status"] == "FAIL"
    assert "impossible_fill" in fb.blocker_codes(report)


def test_r08_same_session_with_a_full_session_lag_is_inconsistent(tmp_path):
    case = fb.standard_case(tmp_path)
    case.manifest["claim"]["trading_clock"].update(
        execution="same_session_close", execution_lag_sessions=1
    )
    report, _ = run(case)
    if not report["manifest_errors"]:
        assert fb.probe_of(report, "A2", "declared_clock")["status"] != "PASS"


def test_r09_constant_returns_have_no_sharpe(tmp_path):
    days = fb.weekdays(end=date(2024, 8, 8))
    assert len(days) == 158
    case = fb.standard_case(tmp_path)
    case.manifest["claim"]["period"]["end"] = days[-1].isoformat()
    case.manifest["series"][0].update(
        value_column="net_return", initial_capital=100, start_date=days[0].isoformat()
    )
    case.add_file(
        "art-strategy", "series_csv", "strategy.csv", fb.returns_csv(days[1:], [0.0001] * 157)
    )
    report, _ = run(case)
    entry = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert entry["metrics"]["sharpe"] is None


def test_r10_quarantined_reason_redacted_in_every_format(tmp_path):
    case = fb.standard_case(tmp_path)
    marker = "DemoPlaceholderXYZ"
    data = json.dumps({"blocking_reasons": ["Authorization: Bearer " + marker]})
    case.add_file("upstream", "upstream_report", "upstream.json", data, declared_sha="0" * 64)
    _, folder = run(case)
    exposed = [
        ext
        for ext in ("json", "md", "html")
        if marker in (folder / f"audit.{ext}").read_text(encoding="utf-8")
    ]
    assert exposed == []


def test_r10_convention_only_echoes_expected_fields(tmp_path):
    case = fb.standard_case(tmp_path)
    marker = "demo@example.com"
    report_metric(
        case,
        "total_return",
        0.1,
        {"period": "claim_period", "basis": "nav_end_over_anchor", "code": marker},
    )
    report, _ = run(case)
    assert marker not in json.dumps(report["claims"])


def test_r11_all_pass_is_not_no_series(tmp_path):
    report, folder = run(fb.standard_case(tmp_path))
    assert len(report["series_validation"]) >= 2
    assert all(p["status"] == "PASS" for s in report["series_validation"] for p in s["probes"])
    wrong = [
        ext
        for ext in ("md", "html")
        if "No series supplied." in (folder / f"audit.{ext}").read_text(encoding="utf-8")
    ]
    assert wrong == []


@pytest.mark.parametrize("low,verdict", [(85.01, "HOLD"), (84.99, "ARCHIVE")])
def test_control_on_either_side_of_limit(tmp_path, low, verdict):
    report, _ = run(stop_case(tmp_path, low=low))
    assert report["disposition"] == verdict


def test_control_valid_hedge_with_both_samples(tmp_path):
    case = stop_case(tmp_path)
    portfolios(case)
    case.manifest["claim"]["goal"] = "hedge"
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "Stress", "start": "2024-03-01", "end": "2024-04-15"}
    ]
    report, _ = run(case)
    assert fb.probe_of(report, "A10", "hedge_split")["status"] == "PASS"
    assert report["disposition"] == "ARCHIVE"


def test_control_in_period_fills_match(tmp_path):
    case = fb.standard_case(tmp_path)
    add_fills(case, "2024-01-03,SYNTH,buy,10,100,1,2024-01-02\n")
    report_metric(case, "trade_count", 1, {"unit": "fills"})
    report, _ = run(case)
    assert fb.probe_of(report, "A4", "trade_reconciliation")["status"] == "PASS"
    assert report["disposition"] == "HOLD"
