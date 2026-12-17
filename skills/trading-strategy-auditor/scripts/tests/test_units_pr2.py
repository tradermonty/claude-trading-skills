"""Focused unit tests for the import step, the evidence checks and the statistical checks."""

from datetime import date
from types import SimpleNamespace

import auditor_checks_evidence as ce
import auditor_checks_stats as cs
import auditor_import_step as step

TOL = {"metric_abs": 0.0005, "material_abs_pct": 0.01}


def window(navs, start=date(2024, 1, 2)):
    dates = [date.fromordinal(start.toordinal() + i) for i in range(len(navs))]
    return {"navs": navs, "nav0": navs[0], "dates": dates}


# ---------------------------------------------------------------------------
# auditor_import_step
# ---------------------------------------------------------------------------


def test_quarantine_resets_stale_reasons_once():
    res = {"status": "hash_checked_unprocessed", "reasons": ["declared; not read"]}
    step.quarantine(res, "parse_error")
    assert res == {"status": "quarantined", "reasons": ["parse_error"]}
    step.quarantine(res, "schema_invalid")
    step.quarantine(res, "schema_invalid")
    assert res["reasons"] == ["parse_error", "schema_invalid"]


def test_import_state_of_returns_an_empty_list_for_unknown_kinds():
    state = step.ImportState()
    assert state.of("research_panel_check") == []
    state.upstream["research_panel_check"] = [{"id": "p"}]
    assert state.of("research_panel_check") == [{"id": "p"}]


def test_identical_replay_has_no_divergence():
    w = window([100.0, 101.0, 103.0, 102.0])
    got = step.recompute_divergence(w, window([100.0, 101.0, 103.0, 102.0]), "same_code_replay")
    assert got["max_rel"] == 0.0 and got["first_divergence"] is None
    assert got["final_cumulative_diff"] == 0.0


def test_replay_divergence_reports_the_first_date_and_a_normalized_diff():
    a = window([100.0, 101.0, 102.0, 103.0])
    b = window([200.0, 202.0, 206.0, 208.0])  # same shape at another scale until the third point
    got = step.recompute_divergence(a, b, "same_code_replay")
    assert got["first_divergence"] == a["dates"][2]
    assert got["max_rel"] > 0.0


def test_independent_replay_uses_the_looser_limit():
    a = window([100.0, 101.0, 102.0])
    b = window([100.0, 101.0, 102.0 * (1 + 5e-5)])
    same = step.recompute_divergence(a, b, "same_code_replay")
    indep = step.recompute_divergence(a, b, "independent_implementation")
    assert same["first_divergence"] is not None and indep["first_divergence"] is None


def test_replay_claim_mismatch_rules():
    got = {"first_divergence": None, "max_rel": 0.0}
    ok = {"claimed": {"first_divergence_date": None, "max_abs_nav_rel_diff": 0.0}}
    assert step._replay_claim_mismatch(ok, got) is False
    claims_date = {
        "claimed": {"first_divergence_date": date(2024, 2, 1), "max_abs_nav_rel_diff": 0.0}
    }
    assert step._replay_claim_mismatch(claims_date, got) is True
    far = {"claimed": {"first_divergence_date": None, "max_abs_nav_rel_diff": 0.5}}
    assert step._replay_claim_mismatch(far, got) is True


# ---------------------------------------------------------------------------
# auditor_checks_evidence
# ---------------------------------------------------------------------------


def rec(kind, got):
    return {"data": {"replay_kind": kind}, "recomputed": got, "unverifiable": "no series"}


def got(max_rel, final, first=date(2024, 3, 1)):
    return {"max_rel": max_rel, "final_cumulative_diff": final, "first_divergence": first}


def test_replay_status_unverifiable_is_not_tested():
    status, code, floor, why, obs = ce._replay_status(rec("same_code_replay", None), TOL)
    assert (status, code, floor, obs) == ("NOT_TESTED", None, None, None) and why == "no series"


def test_replay_status_same_code_is_exact_or_invalid():
    status, code, floor, _, obs = ce._replay_status(rec("same_code_replay", got(1e-3, 1e-3)), TOL)
    assert (status, code, floor) == ("FAIL", "replay_divergence_same_code", "INVALID_BACKTEST")
    assert obs["first_divergence_date"] == "2024-03-01"
    assert ce._replay_status(rec("same_code_replay", got(0.0, 0.0, None)), TOL)[0] == "PASS"
    assert (
        ce._replay_status(rec("same_code_replay", got(0.0, 0.0, None)), TOL)[4][
            "first_divergence_date"
        ]
        is None
    )


def test_replay_status_independent_bands():
    kind = "independent_implementation"
    assert ce._replay_status(rec(kind, got(5e-5, 1e-4)), TOL)[0] == "PASS"
    warn = ce._replay_status(rec(kind, got(2e-3, 5e-3)), TOL)
    assert warn[:3] == ("WARN", "independent_replay_differs", "HOLD")
    fail = ce._replay_status(rec(kind, got(0.2, 0.2)), TOL)
    assert fail[:3] == ("FAIL", "independent_replay_disagrees", "INSUFFICIENT_EVIDENCE")


def test_status_rank_orders_worst_last():
    ranked = sorted(["FAIL", "PASS", "NOT_TESTED", "WARN"], key=ce.st_rank)
    assert ranked == ["PASS", "WARN", "NOT_TESTED", "FAIL"]


def test_run_delay_finding_contradiction_same_bar_and_none():
    def ctx(lag, delays):
        runs = [{"data": {"signal_delay": d}} for d in delays]
        return SimpleNamespace(
            claim={"trading_clock": {"execution_lag_sessions": lag}},
            imports=SimpleNamespace(of=lambda kind: runs if kind == "manifoldbt_run" else []),
        )

    assert ce.run_delay_finding(ctx(1, [0])) == ("contradiction", 0)
    assert ce.run_delay_finding(ctx(0, [0])) == ("same_bar", 0)
    assert ce.run_delay_finding(ctx(1, [1])) == (None, None)
    assert ce.run_delay_finding(ctx(1, [])) == (None, None)


# ---------------------------------------------------------------------------
# auditor_checks_stats
# ---------------------------------------------------------------------------


def test_months_back_clamps_to_the_month_length():
    assert cs._months_back(date(2024, 3, 31), 1) == date(2024, 2, 29)
    assert cs._months_back(date(2023, 3, 31), 1) == date(2023, 2, 28)
    assert cs._months_back(date(2024, 2, 29), 12) == date(2023, 2, 28)
    assert cs._months_back(date(2024, 1, 15), 13) == date(2022, 12, 15)


def test_trailing_windows_drop_a_partial_oldest_window():
    dists = [(date(2023, 6, 15), 1.0), (date(2023, 12, 15), 1.0), (date(2024, 3, 15), 2.0)]
    full = cs._trailing_windows(dists, date(2023, 3, 1), date(2024, 3, 29))
    assert full == [4.0]
    two = cs._trailing_windows(dists, date(2022, 3, 1), date(2024, 3, 29))
    assert two == [0.0, 4.0]
    assert cs._trailing_windows(dists, date(2024, 1, 1), date(2024, 3, 29)) == []


def test_upside_forgone_ratio_and_degenerate_cases():
    assert cs._upside_forgone([0.01, 0.0], [0.02, -0.01]) == 0.5
    assert cs._upside_forgone([0.01], [-0.01]) is None


def test_rebound_measure_counts_non_overlapping_episodes():
    episodes = [
        (date(2024, 1, 1), date(2024, 1, 10)),
        (date(2024, 1, 5), date(2024, 1, 20)),
        (date(2024, 3, 1), date(2024, 3, 11)),
    ]
    out = cs._rebound_measure(SimpleNamespace(episodes=episodes))
    assert out["non_overlapping_episodes"] == 2 and out["median_recovery_days"] == 9.5
    assert cs._rebound_measure(SimpleNamespace(episodes=[])) is None


def test_income_measure_needs_distributions_and_a_usable_strategy():
    assert cs._income_measure(SimpleNamespace(distributions=None, strategy=None)) is None
    unusable = SimpleNamespace(usable=False)
    assert (
        cs._income_measure(
            SimpleNamespace(distributions=[(date(2024, 1, 1), 1.0)], strategy=unusable)
        )
        is None
    )
