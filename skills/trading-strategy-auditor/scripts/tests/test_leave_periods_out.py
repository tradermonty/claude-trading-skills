"""End-to-end A7 period deletion checks with hand-computed paired outcomes."""

import math

import auditor_manifest as am
import fixture_builder as fb
import pytest
import shadow_builder as sb

STRESS = "leave_one_stress_window_out"
TOP = "leave_top_episodes_out"
DAYS = fb.weekdays()


def _study(root, strategy, benchmark, n=140, **claim):
    """Sparse returns indexed by session. Day zero anchors both NAV series."""
    dates = DAYS[: n + 1]
    period = {"start": dates[0].isoformat(), "end": dates[-1].isoformat()}
    case = fb.Case(root, fb.base_claim(period=period, **claim))
    for sid, returns in (("strategy", strategy), ("benchmark", benchmark)):
        nav = sb._nav([returns.get(i, 0) for i in range(1, n + 1)])
        case.add_series(sid, sid, dates, nav)
    return case


def _window(name, first, last):
    return {"id": name, "label": name, "start": str(DAYS[first]), "end": str(DAYS[last])}


def _episodes(case, spans, k):
    case.manifest.update(leave_one_out=["top_episodes"], top_episode_k=k)
    if spans is not None:
        # This is also the format of the rebound analyzer's auditor_episodes.csv.
        csv = "entry_date,exit_date\n" + "".join(f"{DAYS[a]},{DAYS[b]}\n" for a, b in spans)
        case.add_file("eps", "episodes_csv", "auditor_episodes.csv", csv)
        case.manifest["episodes"] = {"artifact_id": "eps"}


def _run(case, name="out"):
    code, report, _ = fb.run_cli(case.write(), case.root.parent / name)
    assert code == 0 and report["manifest_errors"] == []
    assert report["manifest_unknown_fields"] == []
    return report


@pytest.mark.parametrize("fixed", [True, False])
def test_crisis_only_hedge_loses_its_lead_and_breaches_the_limit(tmp_path, fixed):
    # Outside the crisis both sides fall 10% twice. Within it the hedge recovers
    # on the first day and the comparator loses another 20% on the last day.
    case = _study(
        tmp_path / "case",
        {60: -0.1, 61: 1 / 0.9 - 1, 66: -0.1},
        {60: -0.1, 65: -0.2, 66: -0.1},
        n=131,
        goal="hedge",
        primary_metric={"name": "max_drawdown", "direction": "lower_is_better"},
        risk_limits={"max_drawdown": 0.15},
    )
    claim = case.manifest["claim"]
    claim["provenance"]["stress_windows"]["fixed_before_testing"] = fixed
    case.manifest["stress_windows"] = [_window("crisis", 61, 65), _window("quiet", 101, 105)]
    baseline = _run(case, "original")
    case.manifest["leave_one_out"] = ["stress_window"]
    report = _run(case)
    assert baseline["blocking_reasons"]
    for key in ("disposition", "blocking_reasons", "stop_rules", "missing_evidence"):
        assert report[key] == baseline[key]
    assert [c["status"] for c in report["checks"]] == [c["status"] for c in baseline["checks"]]
    probe = fb.probe_of(report, "A7", STRESS)
    assert probe["class"] == "info" and probe["status"] == "WARN"
    obs = probe["observed"]
    assert obs["exploratory"] is not fixed
    assert obs["pair"] == ["strategy", "benchmark"] and obs["run_id"] == fb.RUN_ID
    full = obs["full_sample"]
    crisis, quiet = obs["windows"]
    assert full["sessions"] == 131 and crisis["tested"]
    assert full["strategy_max_drawdown"] == pytest.approx(0.10)
    assert full["comparator_max_drawdown"] == pytest.approx(1 - 0.9 * 0.8 * 0.9)
    assert full["primary_improvement"] == pytest.approx(0.252)
    assert full["meets_minimum"] and full["within_drawdown_limit"]
    assert (crisis["sessions_removed"], crisis["sessions_left"]) == (5, 126)
    assert crisis["share_of_total_excess"] == pytest.approx(1.0)
    for side in ("strategy", "comparator"):
        assert crisis[f"{side}_return"] == pytest.approx(-0.19)
        assert crisis[f"{side}_max_drawdown"] == pytest.approx(0.19)
        # Sum = -0.2 and sum of squares = 0.02 over 126 retained weekdays.
        sample_sd = math.sqrt((0.02 - 0.2**2 / 126) / 125)
        assert crisis[f"{side}_sharpe"] == pytest.approx(-0.2 / 126 / sample_sd * math.sqrt(252))
    assert crisis["primary_improvement"] == pytest.approx(0)
    assert crisis["meets_minimum"] is False and crisis["within_drawdown_limit"] is False
    assert crisis["changes"]
    # The second mask starts afresh from the original series.
    assert quiet["sessions_left"] == 126 and quiet["share_of_total_excess"] == 0
    assert quiet["return_difference"] == pytest.approx(0.9 - 0.648)
    assert quiet["annualized_difference"] == pytest.approx(0.9**2 - 0.648**2)
    assert quiet["meets_minimum"] and quiet["within_drawdown_limit"]


def test_ranked_prefixes_use_signed_paired_excess_and_deterministic_ties(tmp_path):
    # The negative contributor is the largest in absolute terms. Two tied
    # intervals meet at day 2. The return on that date belongs only to (0,2].
    case = _study(tmp_path / "case", {2: 0.25, 3: 0.25, 8: 0.625}, {8: 0.125, 10: 0.875})
    _episodes(case, [(9, 10), (2, 5), (0, 2), (7, 8)], 5)
    probe = fb.probe_of(_run(case), "A7", TOP)
    assert probe["class"] == "info" and probe["status"] != "PASS"
    obs = probe["observed"]
    assert obs["exploratory"] and obs["top_episode_k"] == 5
    refs = {r["artifact_id"]: r["sha256"] for r in obs["evidence_refs"]}
    for artifact in case.manifest["artifacts"]:
        assert refs[artifact["id"]] == artifact["sha256"]
    assert obs["full_sample"]["paired_excess"] == pytest.approx(0.125)
    *rows, unavailable = obs["prefixes"]
    assert [r["k"] for r in rows] == [1, 2, 3, 4]
    assert [(r["start"], r["end"]) for r in rows] == [
        (str(DAYS[a]), str(DAYS[b])) for a, b in [(7, 8), (0, 2), (2, 5), (9, 10)]
    ]
    assert [r["sessions_removed"] for r in rows] == [1, 3, 6, 7]
    assert [r["sessions_left"] for r in rows] == [139, 137, 134, 133]
    assert [r["share_of_total_excess"] for r in rows] == pytest.approx([4, 6, 8, 1])
    assert [r["paired_excess"] for r in rows] == pytest.approx([-0.375, -0.625, -0.875, 0])
    assert [r["strategy_return"] for r in rows] == pytest.approx([1.25**2 - 1, 0.25, 0, 0])
    assert [r["comparator_return"] for r in rows] == pytest.approx([0.875, 0.875, 0.875, 0])
    assert unavailable["k"] == 5 and not unavailable["tested"] and unavailable["reason"]


def test_zero_excess_and_undefined_sharpe_never_become_zero_ratios(tmp_path):
    case = _study(
        tmp_path / "case",
        {1: 0.125},
        {2: 0.125},
        primary_metric={"name": "sharpe", "direction": "higher_is_better"},
    )
    _episodes(case, [(0, 2)], 1)
    row = fb.probe_of(_run(case), "A7", TOP)["observed"]["prefixes"][0]
    assert row["share_of_total_excess"] is None
    assert row["strategy_sharpe"] is row["comparator_sharpe"] is None
    assert row["primary_improvement"] is row["meets_minimum"] is None
    assert row["strategy_return"] == row["comparator_return"] == 0


@pytest.mark.parametrize("spans", [None, [], [(2, 6), (4, 9)], [(2, 6), (2, 6)], [(3, 3)]])
def test_missing_empty_overlapping_or_zero_length_episodes_cannot_pass(tmp_path, spans):
    case = _study(tmp_path / "case", {4: 0.125, 42: 0.125}, {})
    _episodes(case, spans, 1)
    probe = fb.probe_of(_run(case), "A7", TOP)
    assert probe["status"] == "NOT_TESTED" and probe["reason"]
    assert not any(r["tested"] for r in (probe["observed"] or {}).get("prefixes", []))


@pytest.mark.parametrize("n,first,last", [(130, 1, 5), (140, 1, 4), (140, 130, 145)])
def test_insufficient_or_partially_observed_windows_cannot_pass(tmp_path, n, first, last):
    case = _study(tmp_path / "case", {2: 0.125, 35: 0.125}, {}, n=n)
    case.manifest.update(
        leave_one_out=["stress_window"], stress_windows=[_window("w", first, last)]
    )
    probe = fb.probe_of(_run(case), "A7", STRESS)
    assert probe["status"] == "NOT_TESTED"
    row = probe["observed"]["windows"][0]
    assert not row["tested"] and row["reason"] and row["return_difference"] is None


def test_stress_endpoints_are_inclusive_and_cannot_overlap(tmp_path):
    case = fb.standard_case(tmp_path / "case")
    case.manifest.update(
        leave_one_out=["stress_window"],
        stress_windows=[_window("a", 1, 6), _window("b", 6, 12)],
    )
    errors = am.validate_manifest(case.manifest)["errors"]
    assert any(e["path"] == "stress_windows" for e in errors)


@pytest.mark.parametrize("k", [None, True, 0, -1, 51, 2.5, "2", [1]])
def test_top_episode_count_must_be_a_bounded_integer(tmp_path, k):
    case = fb.standard_case(tmp_path / "case")
    case.manifest["leave_one_out"] = ["top_episodes"]
    if k is not None:
        case.manifest["top_episode_k"] = k
    assert am.validate_manifest(case.manifest)["errors"]


def test_top_episode_count_is_opt_in_and_accepts_the_upper_bound(tmp_path):
    case = fb.standard_case(tmp_path / "case")
    case.manifest["top_episode_k"] = 50
    assert am.validate_manifest(case.manifest)["errors"]
    case.manifest["leave_one_out"] = ["top_episodes"]
    assert am.validate_manifest(case.manifest)["errors"] == []


@pytest.mark.parametrize("bad_id", ["art-benchmark", "eps"])
def test_quarantined_evidence_cannot_support_episode_attribution(tmp_path, bad_id):
    case = _study(tmp_path / "case", {1: 0.125, 60: 0.125}, {})
    _episodes(case, [(0, 2)], 1)
    artifact = next(a for a in case.manifest["artifacts"] if a["id"] == bad_id)
    artifact["sha256"] = fb.sha("other version")
    report = _run(case)
    assert report["blocking_reasons"]
    assert fb.probe_of(report, "A7", TOP)["status"] == "NOT_TESTED"


def test_coverage_is_checked_after_each_cumulative_mask(tmp_path):
    case = _study(tmp_path / "case", {1: 0.125, 11: 0.0625, 78: 0.0625}, {}, n=136)
    _episodes(case, [(0, 10), (10, 11)], 2)
    first, second = fb.probe_of(_run(case), "A7", TOP)["observed"]["prefixes"]
    assert first["tested"] and first["sessions_left"] == 126
    assert first["strategy_return"] == pytest.approx(1.0625**2 - 1)
    assert first["primary_improvement"] == pytest.approx(1.0625**4 - 1)
    assert not second["tested"] and second["sessions_left"] == 125
    assert second["return_difference"] is second["meets_minimum"] is None


def test_optional_masks_do_not_demote_a_complete_audit(tmp_path):
    case = sb.shadow_case(tmp_path / "case", claim_over={"required_checks": ["A7"]})
    _episodes(case, None, 1)
    case.manifest["leave_one_out"].extend(["stress_window", "calendar_year"])
    report = _run(case)
    a7 = next(check for check in report["checks"] if check["id"] == "A7")
    assert a7["status"] == "PASS"
    assert {TOP, STRESS, "leave_one_year_out"} <= {p["id"] for p in a7["probes"]}
    assert fb.probe_of(report, "A7", TOP)["status"] == "NOT_TESTED"
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE"
    assert report["blocking_reasons"] == report["missing_evidence"] == []


def test_distributed_gains_skip_empty_and_out_of_period_intervals(tmp_path):
    case = _study(tmp_path / "case", {i: 0.03125 for i in (1, 11, 21, 31)}, {})
    _episodes(case, [(0, 2), (9, 11), (3, 3), (139, 144)], 2)
    code, report, directory = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    probe = fb.probe_of(report, "A7", TOP)
    obs = probe["observed"]
    assert probe["status"] == "PASS"
    assert obs["zero_duration_episodes"] == obs["episodes_excluded"] == 1
    assert [r["share_of_total_excess"] for r in obs["prefixes"]] == pytest.approx([0.25, 0.5])
    assert [r["episode_excess"] for r in obs["prefixes"]] == pytest.approx([0.03125] * 2)
    assert obs["prefixes"][-1]["strategy_return"] == pytest.approx(1.03125**2 - 1)
    for ext in ("md", "html"):
        rendered = (directory / f"audit.{ext}").read_text()
        assert "Episodes skipped outside the audit period: 1" in rendered
        assert "Same-day episodes with no daily return: 1" in rendered


def test_unknown_close_cannot_be_silently_rounded_to_next_session(tmp_path):
    from datetime import timedelta

    case = _study(tmp_path / "case", {6: 0.0625, 60: 0.0625}, {})
    _episodes(case, None, 1)
    saturday = next(day for day in DAYS[:10] if day.weekday() == 4) + timedelta(days=1)
    text = f"entry_date,exit_date\n{saturday},{DAYS[9]}\n"
    case.add_file("eps", "episodes_csv", "episodes.csv", text)
    case.manifest["episodes"] = {"artifact_id": "eps"}
    probe = fb.probe_of(_run(case), "A7", TOP)
    assert probe["status"] == "NOT_TESTED"
    assert "observed closes" in probe["reason"]


@pytest.mark.parametrize("remove_loss", [True, False])
def test_warn_on_drawdown_flip_even_if_both_leads_survive(tmp_path, remove_loss):
    # Removing the loss restores compliance. Removing the recovery breaches the limit.
    returns = {1: 0.5, 10: -0.1, 11: 1 / 0.9 - 1, 20: -0.1}
    if remove_loss:
        del returns[11]
    case = _study(tmp_path / "case", returns, {}, risk_limits={"max_drawdown": 0.15})
    _episodes(case, [(9, 10) if remove_loss else (10, 11)], 1)
    probe = fb.probe_of(_run(case), "A7", TOP)
    row = probe["observed"]["prefixes"][0]
    assert probe["status"] == "WARN"
    assert row["return_difference"] > 0 and row["paired_excess"] > 0
    assert row["within_drawdown_limit"] is remove_loss
    assert row["changes"] == [
        "back within drawdown limit" if remove_loss else "drawdown limit breached"
    ]
