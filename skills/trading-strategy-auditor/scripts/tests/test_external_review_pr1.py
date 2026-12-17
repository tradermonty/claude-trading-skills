"""External review of the merged PR 1 code: eleven findings, each with a reproduction test.

1. test_drawdown_exactly_at_the_limit_is_not_a_breach
2. test_loss_after_as_of_cannot_archive
3. test_fills_outside_the_claim_period_are_excluded
4. test_reported_cagr_under_one_year_is_not_tested
5. test_bearer_credentials_are_absent_from_every_output
6. test_undeclared_third_series_does_not_dilute_a_dividend_mismatch
7. test_stress_window_without_observed_sessions_is_not_a_pass
8. test_portfolios_with_different_initial_capital_are_not_like_for_like
9. test_same_day_fill_without_a_calendar_is_impossible
10. test_constant_returns_have_no_sharpe
11. test_series_line_is_not_empty_when_every_series_validated
"""

import json
from datetime import date

import evidence_builder as eb
import fixture_builder as fb
import pytest
import shadow_builder as sb

DATES = fb.weekdays()
N = len(DATES) - 1
PATTERN = [0.004, -0.002, 0.003, -0.001, 0.002, -0.003, 0.001]
FILLS_HEADER = "date,symbol,side,quantity,price,fees,decision_date\n"


def _pattern(n, scale=1.0):
    return [PATTERN[i % len(PATTERN)] * scale for i in range(n)]


def _run(case, tmp_path, name="out"):
    code, report, out = fb.run_cli(case.write(), tmp_path / name)
    assert code == 0
    return report, out


def _texts(report, out):
    return {
        "json": json.dumps(report),
        "md": (out / "audit.md").read_text(),
        "html": (out / "audit.html").read_text(),
    }


def _index_of(day):
    return DATES.index(day)


# --- 1. risk limit compared with a float tolerance --------------------------------------------


def _risk_case(tmp_path, drop_to, limit=0.15, as_of=None):
    claim = fb.base_claim(
        risk_limits={"max_drawdown": limit},
        decision_criteria={
            "min_worthwhile_improvement": 0.01,
            "stop_rules": [{"kind": "risk_limit_breached"}],
        },
    )
    case = fb.Case(tmp_path / "c", claim)
    navs = [100.0] * len(DATES)
    for i in range(30, len(DATES)):
        navs[i] = drop_to
    case.add_series("strategy", "strategy", DATES, navs)
    case.add_series("benchmark", "benchmark", DATES, sb._nav(_pattern(N)))
    if as_of:
        case.manifest["as_of"] = as_of
    return case


def _risk_rule(report):
    return next(r for r in report["stop_rules"] if r["kind"] == "risk_limit_breached")


def test_drawdown_exactly_at_the_limit_is_not_a_breach(tmp_path):
    assert 1.0 - 85.0 / 100.0 > 0.15  # the float error this test is about
    report, _ = _run(_risk_case(tmp_path, 85.0), tmp_path)
    assert _risk_rule(report)["met"] is False
    assert report["disposition"] != "ARCHIVE"
    assert "1e-12" in _risk_rule(report)["note"]


def test_drawdown_clearly_above_the_limit_still_archives(tmp_path):
    report, _ = _run(_risk_case(tmp_path, 84.9), tmp_path)
    assert _risk_rule(report)["met"] is True
    assert report["disposition"] == "ARCHIVE"


# --- 2. as_of is the evidence cut-off ---------------------------------------------------------


def _as_of_case(tmp_path):
    claim = fb.base_claim(
        risk_limits={"max_drawdown": 0.15},
        decision_criteria={
            "min_worthwhile_improvement": 0.01,
            "stop_rules": [{"kind": "risk_limit_breached"}],
        },
    )
    case = fb.Case(tmp_path / "c", claim)
    rets = _pattern(N)
    rets[_index_of(date(2024, 10, 1)) - 1] = -0.30  # a loss after the cut-off
    case.add_series("strategy", "strategy", DATES, sb._nav(rets))
    case.add_series("benchmark", "benchmark", DATES, sb._nav(_pattern(N)))
    case.manifest["as_of"] = "2024-06-28"
    return case


def test_loss_after_as_of_cannot_archive(tmp_path):
    report, _ = _run(_as_of_case(tmp_path), tmp_path)
    assert _risk_rule(report)["met"] is False
    assert report["disposition"] != "ARCHIVE"
    obs = fb.probe_of(report, "A1", "metrics_recomputed")
    if obs["observed"] is not None:
        assert obs["observed"]["end_date"] <= "2024-06-28"
        assert obs["observed"]["max_drawdown"] < 0.15
        assert obs["observed"]["rows_excluded_after_as_of"] > 0


def test_series_ending_at_as_of_does_not_cover_a_later_claim_period(tmp_path):
    report, _ = _run(_as_of_case(tmp_path), tmp_path)
    strategy = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    coverage = next((p for p in strategy["probes"] if p["id"] == "coverage"), None)
    assert coverage is not None and coverage["status"] == "FAIL"
    assert "as_of" in coverage["reason"]


# --- 3. fills outside the claim period --------------------------------------------------------

IN_PERIOD = FILLS_HEADER + "".join(
    f"{buy},ABC,buy,10,100,1.5,{dbuy}\n{sell},ABC,sell,10,101,1.5,{dsell}\n"
    for buy, dbuy, sell, dsell in (
        ("2024-01-03", "2024-01-02", "2024-01-05", "2024-01-04"),
        ("2024-01-08", "2024-01-05", "2024-01-10", "2024-01-09"),
        ("2024-01-11", "2024-01-10", "2024-01-16", "2024-01-12"),
    )
)
OUTSIDE = (
    "2023-12-20,ABC,buy,10,100,1.5,2023-12-19\n"
    "2023-12-21,ABC,sell,10,101,1.5,2023-12-20\n"
    "2025-01-06,ABC,buy,10,100,1.5,2025-01-03\n"
    "2025-01-08,ABC,sell,10,101,1.5,2025-01-07\n"
)


def _fills_case(tmp_path, text, reported):
    claim = fb.base_claim(reported_metrics=reported)
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    case.add_file("fills", "fills_csv", "fills.csv", text)
    case.manifest["fills"] = {"artifact_id": "fills"}
    return case


def _trade_items():
    return [
        {
            "metric": "trade_count",
            "value": 3,
            "decimals": None,
            "source_artifact": "fills",
            "convention": {"unit": "round_trips"},
        },
        {
            "metric": "total_costs",
            "value": 9.0,
            "decimals": None,
            "source_artifact": "fills",
            "convention": {"currency": "USD", "includes": "fees_only"},
        },
    ]


def test_fills_outside_the_claim_period_are_excluded(tmp_path):
    case = _fills_case(tmp_path, IN_PERIOD + OUTSIDE, _trade_items())
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "PASS", probe
    assert report["disposition"] != "INVALID_BACKTEST"
    text = json.dumps(report)
    assert "fills_excluded_outside_period" in text


def test_fills_after_as_of_are_excluded_too(tmp_path):
    case = _fills_case(tmp_path, IN_PERIOD + OUTSIDE, _trade_items())
    case.manifest["as_of"] = "2024-06-28"
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "PASS", probe


# --- 4. a reported CAGR on a period under one year is not compared ----------------------------


def _short_period_case(tmp_path, reported_cagr):
    claim = fb.base_claim(
        period={"start": "2024-01-02", "end": "2024-07-01"},
        reported_metrics=[
            {
                "metric": "cagr",
                "value": reported_cagr,
                "decimals": 4,
                "source_artifact": "art-strategy",
                "convention": {"day_count": "act_365_25", "period": "claim_period"},
            }
        ],
    )
    case = fb.Case(tmp_path / "c", claim)
    dates = [d for d in DATES if d <= date(2024, 7, 1)]
    n = len(dates) - 1
    step = 1.1 ** (1.0 / n)
    navs = [100.0 * step**i for i in range(n + 1)]
    case.add_series("strategy", "strategy", dates, navs)
    case.add_series("benchmark", "benchmark", dates, sb._nav(_pattern(n)))
    return case


def test_reported_cagr_under_one_year_is_not_tested(tmp_path):
    case = _short_period_case(tmp_path, 0.2108)  # a correct annualised figure for +10% in 182 days
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A1", "reported_vs_recomputed")
    assert probe["status"] == "NOT_TESTED"
    assert "period under one year; CAGR not compared" in probe["reason"]
    assert report["disposition"] != "INVALID_BACKTEST"
    codes = fb.blocker_codes(report)
    assert "reproduction_contradiction" not in codes
    assert "reported_metric_not_tested" not in codes


def test_a_wrong_short_period_cagr_is_not_a_contradiction_either(tmp_path):
    report, _ = _run(_short_period_case(tmp_path, 0.9), tmp_path)
    assert report["disposition"] != "INVALID_BACKTEST"
    assert "reproduction_contradiction" not in fb.blocker_codes(report)


def test_short_period_cagr_does_not_hide_a_wrong_total_return(tmp_path):
    case = _short_period_case(tmp_path, 0.2108)
    case.manifest["claim"]["reported_metrics"].append(
        {
            "metric": "total_return",
            "value": 0.9,
            "decimals": 4,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_end_over_anchor", "period": "claim_period"},
        }
    )
    report, _ = _run(case, tmp_path)
    assert report["disposition"] == "INVALID_BACKTEST"


# --- 5. credentials never reach any output ----------------------------------------------------

TOKEN = "abc.def-ghi_123"
AUTH = "Authorization: Bearer " + TOKEN
BARE = "Bearer " + TOKEN


def test_bearer_credentials_are_absent_from_every_output(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    claim = case.manifest["claim"]
    claim["strategy"]["name"] = "Model " + AUTH
    claim["benchmark"] = "Index " + BARE
    claim["universe"]["justification"] = "synthetic " + AUTH + " and " + BARE
    claim["universe"]["name"] = "SYNTH " + BARE
    claim["ticket_id"] = "T " + BARE
    case.manifest["artifacts"][0]["producer"] = "tool " + AUTH
    case.manifest["artifacts"][0]["producer_version"] = "v " + BARE
    case.manifest["stress_windows"] = [
        {"id": "w1", "start": "2024-03-01", "end": "2024-03-29", "label": "lab " + AUTH}
    ]
    junk = {"decision": "MADE_UP", "blocking_reasons": [AUTH, BARE, "x " + BARE + " y"]}
    case.add_file("be", "upstream_report", "be.json", eb.dumps(junk))
    report, out = _run(case, tmp_path)
    for name, text in _texts(report, out).items():
        assert TOKEN not in text, name
        assert "def-ghi" not in text, name


# --- 6. dividend treatment ---------------------------------------------------------------------


def _dividend_case(tmp_path, with_third):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["series"][1]["total_return"] = False  # the benchmark is price-return
    if with_third:
        case.add_series(
            "control",
            "exposure_matched_control",
            DATES,
            sb._nav(_pattern(N, 0.9)),
            total_return=None,
            fitted_with_hindsight=False,
        )
    return case


def test_undeclared_third_series_does_not_dilute_a_dividend_mismatch(tmp_path):
    for flag, name in ((False, "two"), (True, "three")):
        report, _ = _run(_dividend_case(tmp_path / name, flag), tmp_path, "out-" + name)
        probe = fb.probe_of(report, "A3", "dividend_treatment")
        assert probe["status"] == "FAIL", name
        assert "total_return_mismatch" in fb.blocker_codes(report), name


# --- 7. stress windows need observed sessions --------------------------------------------------

MIN_WINDOW_DAYS = 5


def _hedge_case(tmp_path, window):
    claim = fb.base_claim(goal="hedge", claim_scope="portfolio")
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    for sid, role, seed in (
        ("base", "base_portfolio", 0.001),
        ("withc", "portfolio_with_candidate", 0.0012),
    ):
        rets = [seed * (1.0 + 0.5 * PATTERN[i % 7] / 0.004) for i in range(N)]
        case.add_series(
            sid,
            role,
            DATES,
            sb._nav(rets),
            rebalance="monthly",
            cost_model="bps10",
            initial_capital=100000.0,
        )
    case.manifest["stress_windows"] = [dict(id="w1", label="stress", **window)]
    return case


def test_stress_window_without_observed_sessions_is_not_a_pass(tmp_path):
    case = _hedge_case(tmp_path, {"start": "2023-03-01", "end": "2023-03-31"})
    report, _ = _run(case, tmp_path)
    split = fb.probe_of(report, "A10", "hedge_split")
    assert split["status"] in ("NOT_TESTED", "FAIL")
    stress = fb.probe_of(report, "A9", "stress_windows")
    assert stress["status"] in ("NOT_TESTED", "FAIL", "WARN")
    assert "stress_window_unobserved" in fb.blocker_codes(report)
    assert report["disposition"] in ("INSUFFICIENT_EVIDENCE", "HOLD")


def test_stress_window_with_too_few_sessions_is_not_a_pass(tmp_path):
    case = _hedge_case(tmp_path, {"start": "2024-03-04", "end": "2024-03-07"})  # four sessions
    report, _ = _run(case, tmp_path)
    split = fb.probe_of(report, "A10", "hedge_split")
    assert split["status"] in ("NOT_TESTED", "FAIL")
    assert "stress_window_unobserved" in fb.blocker_codes(report)


def test_stress_window_with_enough_sessions_still_passes(tmp_path):
    case = _hedge_case(tmp_path, {"start": "2024-03-04", "end": "2024-03-08"})  # five sessions
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A10", "hedge_split")["status"] == "PASS"
    assert "stress_window_unobserved" not in fb.blocker_codes(report)
    assert MIN_WINDOW_DAYS == 5


# --- 8. portfolios need the same initial capital ----------------------------------------------


def _portfolio_case(tmp_path, base_navs, withc_navs, base_cap=100000.0, withc_cap=100000.0):
    claim = fb.base_claim(goal="hedge", claim_scope="portfolio")
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    for sid, role, navs, cap in (
        ("base", "base_portfolio", base_navs, base_cap),
        ("withc", "portfolio_with_candidate", withc_navs, withc_cap),
    ):
        case.add_series(
            sid, role, DATES, navs, rebalance="monthly", cost_model="bps10", initial_capital=cap
        )
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "stress", "start": "2024-03-04", "end": "2024-03-29"}
    ]
    return case


def test_portfolios_with_different_declared_capital_are_not_like_for_like(tmp_path):
    navs = sb._nav(_pattern(N))
    case = _portfolio_case(tmp_path, navs, list(navs), withc_cap=200000.0)
    report, _ = _run(case, tmp_path)
    ident = fb.probe_of(report, "A10", "funded_identity")
    assert ident["status"] == "FAIL"
    assert "initial_capital" in ident["observed"]["differences"]
    assert "funded_identity_mismatch" in fb.blocker_codes(report)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_normalized_navs_do_not_stand_in_for_declared_capital(tmp_path):
    base = sb._nav(_pattern(N))  # both start at 100: a normalized NAV, not a capital
    case = _portfolio_case(tmp_path, base, sb._nav(_pattern(N, 1.1)), withc_cap=50000.0)
    report, _ = _run(case, tmp_path)
    ident = fb.probe_of(report, "A10", "funded_identity")
    assert ident["status"] == "FAIL"
    assert "initial_capital" in ident["observed"]["differences"]


def test_undeclared_initial_capital_leaves_the_identity_untested(tmp_path):
    navs = sb._nav(_pattern(N))
    case = _portfolio_case(tmp_path, navs, list(navs), base_cap=None)
    report, _ = _run(case, tmp_path)
    ident = fb.probe_of(report, "A10", "funded_identity")
    assert ident["status"] == "NOT_TESTED"
    assert "initial_capital" in ident["observed"]["not_declared"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_equal_declared_capital_still_passes(tmp_path):
    base = sb._nav(_pattern(N))
    withc = sb._nav(_pattern(N, 1.1))
    report, _ = _run(_portfolio_case(tmp_path, base, withc), tmp_path)
    assert fb.probe_of(report, "A10", "funded_identity")["status"] == "PASS"


# --- 9. a same-day fill is never the next session ---------------------------------------------


def _no_calendar_case(tmp_path, fill_line):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["calendar"] = None
    case.add_file("fills", "fills_csv", "fills.csv", FILLS_HEADER + fill_line)
    case.manifest["fills"] = {"artifact_id": "fills"}
    return case


def test_same_day_fill_without_a_calendar_is_impossible(tmp_path):
    case = _no_calendar_case(tmp_path, "2024-01-03,ABC,buy,10,100,1,2024-01-03\n")
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "fills_sanity")
    assert probe["status"] == "FAIL"
    assert "impossible_fill" in fb.blocker_codes(report)


def test_next_day_fill_without_a_calendar_is_accepted(tmp_path):
    case = _no_calendar_case(tmp_path, "2024-01-04,ABC,buy,10,100,1,2024-01-03\n")
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A4", "fills_sanity")["status"] == "PASS"


# --- 10. no Sharpe from numerical noise -------------------------------------------------------


def _constant_case(tmp_path):
    claim = fb.base_claim(
        reported_metrics=[
            {
                "metric": "sharpe",
                "value": 5.0,
                "decimals": 2,
                "source_artifact": "art-strategy",
                "convention": {
                    "periods_per_year": 252,
                    "risk_free": "zero",
                    "stdev": "sample",
                },
            }
        ]
    )
    case = fb.Case(tmp_path / "c", claim)
    navs = sb._nav([0.001] * N)
    case.add_series("strategy", "strategy", DATES, navs)
    case.add_series("benchmark", "benchmark", DATES, sb._nav(_pattern(N)))
    return case


def test_constant_returns_have_no_sharpe(tmp_path):
    report, _ = _run(_constant_case(tmp_path), tmp_path)
    strategy = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert strategy["metrics"]["sharpe"] is None
    probe = fb.probe_of(report, "A1", "reported_vs_recomputed")
    assert probe["status"] == "NOT_TESTED"
    assert "volatility" in json.dumps(probe)
    assert report["disposition"] != "INVALID_BACKTEST"


def test_sharpe_of_a_normal_series_is_still_computed(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    report, _ = _run(case, tmp_path)
    strategy = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert strategy["metrics"]["sharpe"] is not None


def test_bootstrap_sharpe_treats_constant_returns_as_undefined():
    import auditor_stats as st

    assert st.series_metric([1.001] * 60, [0.001] * 60, "sharpe", 252) is None
    assert st.series_metric([1.0 + r for r in _pattern(60)], _pattern(60), "sharpe", 252)


# --- 11. the series section --------------------------------------------------------------------


def test_series_line_is_not_empty_when_every_series_validated(tmp_path):
    report, out = _run(fb.standard_case(tmp_path / "c"), tmp_path)
    for name, text in _texts(report, out).items():
        if name == "json":
            continue
        assert "No series supplied." not in text, name
        assert "passed validation" in text, name


def test_no_series_supplied_is_still_stated(tmp_path):
    claim = fb.base_claim()
    case = fb.Case(tmp_path / "c", claim, mode="quick_review")
    case.manifest["calendar"] = None
    report, out = _run(case, tmp_path)
    for name, text in _texts(report, out).items():
        if name != "json":
            assert "No series supplied." in text, name


# --- extra guards for the refined review wording -----------------------------------------------


def test_a_position_carried_into_the_period_counts_when_it_closes_inside_it(tmp_path):
    rows = (
        "2023-12-20,ABC,buy,10,100,1,2023-12-19\n"
        "2024-01-10,ABC,sell,10,101,1,2024-01-09\n"
        "2024-02-01,ABC,buy,10,100,1,2024-01-31\n"
        "2025-01-06,ABC,sell,10,101,1,2025-01-03\n"
    )
    items = [dict(_trade_items()[0], value=1)]
    report, _ = _run(_fills_case(tmp_path, FILLS_HEADER + rows, items), tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "PASS", probe
    assert probe["observed"][0]["recomputed"] == 1
    assert report["disposition"] != "INVALID_BACKTEST"


def test_a_close_without_any_opening_fill_cannot_be_attributed(tmp_path):
    rows = "2024-01-10,ABC,sell,10,101,1,2024-01-09\n"
    items = [dict(_trade_items()[0], value=1)]
    report, _ = _run(_fills_case(tmp_path, FILLS_HEADER + rows, items), tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "NOT_TESTED"
    assert "cannot be attributed" in json.dumps(probe["observed"])
    assert report["disposition"] != "INVALID_BACKTEST"


def test_fill_spacing_that_needs_a_calendar_is_not_tested(tmp_path):
    case = _no_calendar_case(tmp_path, "2024-01-09,ABC,buy,10,100,1,2024-01-03\n")
    case.manifest["claim"]["trading_clock"]["execution_lag_sessions"] = 2
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "fills_sanity")
    assert probe["status"] == "NOT_TESTED"
    assert "without a calendar" in probe["reason"]
    assert "impossible_fill" not in fb.blocker_codes(report)


def test_two_day_lag_with_a_one_day_gap_fails_even_without_a_calendar(tmp_path):
    case = _no_calendar_case(tmp_path, "2024-01-04,ABC,buy,10,100,1,2024-01-03\n")
    case.manifest["claim"]["trading_clock"]["execution_lag_sessions"] = 2
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A4", "fills_sanity")["status"] == "FAIL"


def _two_metric_case(tmp_path, convention):
    case = fb.standard_case(tmp_path / "c")
    cum = _recomputed_total(tmp_path)
    case.manifest["claim"]["reported_metrics"] = [
        {
            "metric": "total_return",
            "value": round(cum, 4),
            "decimals": 4,
            "source_artifact": "art-strategy",
            "convention": convention,
        },
        {
            "metric": "max_drawdown",
            "value": 0.9,
            "decimals": 2,
            "source_artifact": "art-strategy",
            "convention": {"basis": "nav_peak_to_trough", "peak_includes_anchor": True},
        },
    ]
    return case


def _recomputed_total(tmp_path):
    report, _ = _run(fb.standard_case(tmp_path / "probe"), tmp_path, "probe-out")
    return fb.probe_of(report, "A1", "metrics_recomputed")["observed"]["total_return"]


GOOD_CONVENTION = {"basis": "nav_end_over_anchor", "period": "claim_period"}


def test_unknown_convention_fields_are_dropped_and_the_metric_is_not_compared(tmp_path):
    convention = dict(GOOD_CONVENTION, status="demo@example.com", note="demo@example.com")
    report, out = _run(_two_metric_case(tmp_path, convention), tmp_path)
    assert report["manifest_errors"] == []
    probe = fb.probe_of(report, "A1", "reported_vs_recomputed")
    by_metric = {r["metric"]: r for r in probe["observed"]}
    assert by_metric["total_return"]["status"] == "NOT_TESTED"
    assert "unknown or invalid convention fields" in by_metric["total_return"]["reason"]
    assert by_metric["max_drawdown"]["status"] == "FAIL"  # the other metric is still compared
    assert "reproduction_contradiction" in fb.blocker_codes(report)
    echoed = report["claims"]["reported_metrics"][0]
    assert echoed["convention_fields_dropped"] == 2
    for name, text in _texts(report, out).items():
        assert "demo@example.com" not in text, name


def test_wrong_typed_or_oversized_convention_values_are_dropped_not_fatal(tmp_path):
    bads = ({"basis": ["x"], "period": "claim_period"}, dict(GOOD_CONVENTION, basis="x" * 200))
    for i, bad in enumerate(bads):
        report, _ = _run(_two_metric_case(tmp_path / f"b{i}", bad), tmp_path, f"o{i}")
        assert report["manifest_errors"] == []
        probe = fb.probe_of(report, "A1", "reported_vs_recomputed")
        first = next(r for r in probe["observed"] if r["metric"] == "total_return")
        assert first["status"] == "NOT_TESTED"
        assert "convention" in first["reason"]


def test_a_valid_convention_is_still_compared(tmp_path):
    report, _ = _run(_two_metric_case(tmp_path, dict(GOOD_CONVENTION)), tmp_path)
    probe = fb.probe_of(report, "A1", "reported_vs_recomputed")
    first = next(r for r in probe["observed"] if r["metric"] == "total_return")
    assert first["status"] == "PASS"
    assert "convention_fields_dropped" not in report["claims"]["reported_metrics"][0]


def test_an_orphan_close_without_a_trade_claim_is_not_tested_and_not_blocking(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.add_file(
        "fills",
        "fills_csv",
        "fills.csv",
        FILLS_HEADER + "2024-01-10,ABC,sell,10,101,1,2024-01-09\n",
    )
    case.manifest["fills"] = {"artifact_id": "fills"}
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "NOT_TESTED"
    assert "cannot be attributed" in probe["reason"]
    assert probe["class"] == "optional"
    assert not [c for c in fb.blocker_codes(report) if "trade_reconciliation" in c]
    assert report["disposition"] == "HOLD"


def test_exempt_keys_still_mask_credentials_and_nothing_under_convention_is_exempt():
    import auditor_redact as rd

    clean, n = rd.redact_report({"status": "Bearer abc.def-ghi_123", "code": "a@b.example"})
    assert "abc.def" not in json.dumps(clean) and "a@b.example" not in json.dumps(clean)
    assert n >= 2
    nested, _ = rd.redact_report({"convention": {"status": "x@y.example", "kind": "ok"}})
    assert "x@y.example" not in json.dumps(nested)
    hashed, count = rd.redact_report({"sha256": "0123456789abcdef" * 4})
    assert hashed["sha256"] == "0123456789abcdef" * 4 and count == 0


@pytest.mark.parametrize("flag", [True])
def test_module_imports_shared_builders(flag):
    assert flag and eb.dumps({}).endswith("\n")
