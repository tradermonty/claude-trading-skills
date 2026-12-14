"""Round 3 regression tests: self-declarations must surface as gate flags."""

from __future__ import annotations

import hashlib
import json

import check_research_panel as crp
import pytest
from panel_builder import spec_copy, write_panel


def run(tmp_path, spec, **kwargs):
    manifest = write_panel(tmp_path / "panel", spec)
    return crp.run_check(manifest, **kwargs)


def findings(report):
    return {f["code"]: f for f in report["structural_checks"]["findings"]}


def drop_obs(spec, sid, after=None, only=None):
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (
            o["security_id"] == sid
            and (only is None or o["date"] == only)
            and (after is None or o["date"] > after)
        )
    ]


# ---------------------------------------------------------------------------
# P1-1 availability_column null must not clear the look-ahead gate
# ---------------------------------------------------------------------------


def no_column(spec, attest=None):
    clock = spec["manifest"]["as_of_clock"]
    clock["availability_column"] = None
    if attest is not None:
        clock["availability"] = attest
    return spec


def test_missing_availability_column_blocks_look_ahead(tmp_path):
    report = run(tmp_path, no_column(spec_copy()))
    assert findings(report)["look_ahead_unchecked"]["severity"] == "blocking"
    assert report["status"] == "INSUFFICIENT_DATA"
    assert report["gate_flags"] == []


def test_attested_availability_is_a_warning_with_a_gate_flag(tmp_path):
    report = run(tmp_path, no_column(spec_copy(), "assumed_from_decision_rule"))
    assert findings(report)["look_ahead_unchecked"]["severity"] == "warning"
    assert report["status"] == "WARN"
    assert report["gate_flags"] == ["look_ahead_unchecked"]


@pytest.mark.parametrize("value", ["yes", True, "", 1])
def test_unknown_availability_attestation_is_a_manifest_error(tmp_path, value):
    report = run(tmp_path, no_column(spec_copy(), value))
    assert "manifest_invalid" in findings(report)
    assert report["status"] == "INSUFFICIENT_DATA"


def test_attestation_is_ignored_when_a_column_is_declared(tmp_path):
    spec = spec_copy()
    spec["manifest"]["as_of_clock"]["availability"] = "assumed_from_decision_rule"
    report = run(tmp_path, spec)
    assert report["gate_flags"] == []
    assert report["status"] == "PASS"


# ---------------------------------------------------------------------------
# P2-1 membership exits without a delisting must be continues_trading
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("outcome", ["other_resolved", "merged", "0.0", "-0.2"])
def test_exit_without_delisting_needs_continues_trading(tmp_path, outcome):
    spec = spec_copy()
    spec["membership"][1]["end_date"] = "2026-03-04"
    spec["master"][1]["terminal_outcome"] = outcome
    drop_obs(spec, "SEC0002", after="2026-03-04")
    finding = findings(run(tmp_path, spec))["exit_outcome_invalid"]
    assert finding["severity"] == "blocking"
    assert finding["examples"][0]["security_id"] == "SEC0002"


def test_blank_exit_outcome_stays_unresolved_not_invalid(tmp_path):
    spec = spec_copy()
    spec["membership"][1]["end_date"] = "2026-03-04"
    codes = findings(run(tmp_path, spec))
    assert "unresolved_terminal_outcome" in codes
    assert "exit_outcome_invalid" not in codes


def test_delisting_exit_keeps_numeric_outcome(tmp_path):
    assert "exit_outcome_invalid" not in findings(run(tmp_path, spec_copy()))


# ---------------------------------------------------------------------------
# P2-2 post-exit and pre-inclusion rows
# ---------------------------------------------------------------------------


def test_post_exit_rows_of_continues_trading_are_info(tmp_path):
    spec = spec_copy()
    spec["membership"][1]["end_date"] = "2026-03-04"
    spec["master"][1]["terminal_outcome"] = "continues_trading"
    report = run(tmp_path, spec)
    codes = findings(report)
    assert codes["post_exit_observations"]["severity"] == "info"
    assert codes["post_exit_observations"]["count"] == 2
    assert "unexpected_observations" not in codes
    assert report["status"] == "PASS"


def test_pre_inclusion_rows_have_their_own_warning(tmp_path):
    spec = spec_copy()
    spec["membership"][1]["start_date"] = "2026-03-04"
    codes = findings(run(tmp_path, spec))
    assert codes["pre_inclusion_observations"]["severity"] == "warning"
    assert codes["pre_inclusion_observations"]["count"] == 2
    assert "unexpected_observations" not in codes


def test_rows_after_a_delisting_stay_unexpected(tmp_path):
    spec = spec_copy()
    spec["observations"].append(
        dict(spec["observations"][0], security_id="SEC0004", date="2026-03-05")
    )
    codes = findings(run(tmp_path, spec))
    assert "unexpected_observations" in codes
    assert "post_exit_observations" not in codes


# ---------------------------------------------------------------------------
# P2-3 static roster: merge contiguous intervals, scale with size
# ---------------------------------------------------------------------------


def static_spec():
    spec = spec_copy()
    spec["membership"][3]["end_date"] = ""
    spec["master"][3].update(delisting_date="", delisting_reason="", terminal_outcome="")
    for day in ("2026-03-05", "2026-03-06"):
        spec["observations"].append(
            dict(
                spec["observations"][0],
                security_id="SEC0004",
                date=day,
                available_at=f"{day}T22:00:00Z",
            )
        )
    return spec


def split(spec, end, start, industry_b="Software"):
    first = spec["membership"][0]
    first["end_date"] = end
    spec["membership"].append(
        {"security_id": "SEC0001", "start_date": start, "end_date": "", "industry": industry_b}
    )


@pytest.mark.parametrize("industry", ["Software", "Hardware"])
def test_contiguous_intervals_do_not_count_as_turnover(tmp_path, industry):
    spec = static_spec()
    split(spec, "2026-03-04", "2026-03-05", industry)
    report = run(tmp_path, spec, min_turnover_period_days=3)
    assert findings(report)["roster_static_no_turnover"]["severity"] == "blocking"


def test_a_real_gap_between_intervals_counts_as_turnover(tmp_path):
    spec = static_spec()
    split(spec, "2026-03-03", "2026-03-05")
    codes = findings(run(tmp_path, spec, min_turnover_period_days=3))
    assert "roster_static_no_turnover" not in codes


def test_turnover_must_scale_with_roster_size(tmp_path):
    report = run(tmp_path, spec_copy(), min_turnover_period_days=3, min_annual_turnover=100.0)
    finding = findings(report)["roster_static_no_turnover"]
    assert finding["severity"] == "blocking"
    assert report["thresholds"]["min_annual_turnover"] == 100.0
    assert "roster_static_no_turnover" not in findings(
        run(tmp_path / "d", spec_copy(), min_turnover_period_days=3)
    )


# ---------------------------------------------------------------------------
# P2-4 trading halts
# ---------------------------------------------------------------------------


def test_a_short_halt_does_not_trip_security_coverage(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0002", only="2026-03-03")
    report = run(tmp_path, spec, min_coverage=0.5, min_security_coverage=0.95)
    assert "security_coverage_below_threshold" not in findings(report)
    strict = run(
        tmp_path / "s",
        spec,
        min_coverage=0.5,
        min_security_coverage=0.95,
        max_missing_sessions_per_security=0,
    )
    assert "security_coverage_below_threshold" in findings(strict)
    assert strict["thresholds"]["max_missing_sessions_per_security"] == 0


def test_never_observed_is_blocking_regardless_of_tolerance(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0002")
    report = run(tmp_path, spec, max_missing_sessions_per_security=99)
    assert findings(report)["member_never_observed"]["severity"] == "blocking"


def test_stop_check_tolerates_a_short_tail(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0003", after="2026-03-05")
    assert "observations_stop_without_delisting" not in findings(run(tmp_path, spec))
    strict = run(tmp_path / "s", spec, stop_tolerance_sessions=0)
    assert "observations_stop_without_delisting" in findings(strict)
    assert strict["thresholds"]["stop_tolerance_sessions"] == 0


def test_stop_check_still_blocks_a_long_tail(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0003", after="2026-03-03")
    assert "observations_stop_without_delisting" in findings(run(tmp_path, spec))


# ---------------------------------------------------------------------------
# P2-5 fixed basket flag, gate flags in the hash
# ---------------------------------------------------------------------------


def test_fixed_basket_sets_survivorship_gate_flag(tmp_path):
    spec = spec_copy()
    spec["manifest"]["universe"]["membership_kind"] = "fixed_basket"
    report = run(tmp_path, spec)
    assert report["gate_flags"] == ["survivorship_unchecked"]
    assert report["status"] == "WARN"
    assert findings(report)["survivorship_unchecked"]["severity"] == "warning"


def test_gate_flags_are_sorted_and_cover_both_self_declarations(tmp_path):
    spec = no_column(spec_copy(), "assumed_from_decision_rule")
    spec["manifest"]["universe"]["membership_kind"] = "fixed_basket"
    report = run(tmp_path, spec)
    assert report["gate_flags"] == ["look_ahead_unchecked", "survivorship_unchecked"]


def test_check_hash_follows_the_documented_payload(tmp_path):
    report = run(tmp_path, spec_copy())
    payload = {
        "checker_version": crp.CHECKER_VERSION,
        "gate_flags": report["gate_flags"],
        "input_hash": report["inputs"]["input_hash"],
        "report_schema": report["schema"],
        "report_schema_version": report["schema_version"],
        "thresholds": {k: str(v) for k, v in report["thresholds"].items()},
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    assert report["check_hash"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert report["checker_version"] == crp.CHECKER_VERSION


# ---------------------------------------------------------------------------
# P3 delisting_date is the last trading day
# ---------------------------------------------------------------------------


def test_membership_may_end_one_session_after_delisting(tmp_path):
    spec = spec_copy()
    spec["membership"][3]["end_date"] = "2026-03-05"
    report = run(tmp_path, spec)
    assert "member_after_delisting" not in findings(report)
    assert "coverage_below_threshold" not in findings(report)


def test_membership_two_sessions_after_delisting_blocks(tmp_path):
    spec = spec_copy()
    spec["membership"][3]["end_date"] = "2026-03-06"
    assert "member_after_delisting" in findings(run(tmp_path, spec))


def test_calendar_is_listed_as_not_checked(tmp_path):
    report = run(tmp_path, spec_copy())
    assert any("calendar" in t for t in report["provider_verification"]["not_checked"])


# ---------------------------------------------------------------------------
# Round 4
# ---------------------------------------------------------------------------


def test_entries_do_not_satisfy_the_static_roster_check(tmp_path):
    spec = static_spec()
    spec["membership"].append(
        {"security_id": "SEC0005", "start_date": "2026-03-04", "end_date": "", "industry": "Banks"}
    )
    spec["master"].append(dict(spec["master"][1], security_id="SEC0005", symbol="ECHO"))
    for day in ("2026-03-04", "2026-03-05", "2026-03-06"):
        spec["observations"].append(dict(spec["observations"][0], security_id="SEC0005", date=day))
    report = run(tmp_path, spec, min_turnover_period_days=3)
    assert findings(report)["roster_static_no_turnover"]["severity"] == "blocking"


def test_zero_min_annual_turnover_disables_the_check_with_a_gate_flag(tmp_path):
    report = run(tmp_path, static_spec(), min_turnover_period_days=3, min_annual_turnover=0.0)
    codes = findings(report)
    assert "roster_static_no_turnover" not in codes
    assert codes["survivorship_unchecked"]["severity"] == "warning"
    assert report["gate_flags"] == ["survivorship_unchecked"]
    assert report["status"] == "WARN"


def test_missing_final_bars_before_a_delisting_block_without_tolerance(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0004", after="2026-03-03")
    report = run(tmp_path, spec, stop_tolerance_sessions=99)
    assert findings(report)["observations_stop_before_delisting"]["severity"] == "blocking"
    assert "observations_stop_without_delisting" not in findings(report)


def test_tail_gap_within_tolerance_warns(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0003", after="2026-03-05")
    report = run(tmp_path, spec)
    codes = findings(report)
    assert codes["tail_gap_within_tolerance"]["severity"] == "warning"
    assert codes["tail_gap_within_tolerance"]["count"] == 1
    assert "tail_gap_cluster" not in codes
    assert report["thresholds"]["max_tail_gap_securities"] == 2


def test_tail_gap_cluster_blocks_and_is_tunable(tmp_path):
    spec = spec_copy()
    for sid in ("SEC0001", "SEC0002", "SEC0003"):
        drop_obs(spec, sid, after="2026-03-05")
    assert findings(run(tmp_path, spec))["tail_gap_cluster"]["severity"] == "blocking"
    relaxed = run(tmp_path / "r", spec, max_tail_gap_securities=3)
    assert "tail_gap_cluster" not in findings(relaxed)


def test_check_hash_payload_uses_string_thresholds(tmp_path):
    report = run(tmp_path, spec_copy())
    payload = {
        "checker_version": "1.2.0",
        "gate_flags": report["gate_flags"],
        "input_hash": report["inputs"]["input_hash"],
        "report_schema": report["schema"],
        "report_schema_version": report["schema_version"],
        "thresholds": {k: str(v) for k, v in report["thresholds"].items()},
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    assert report["check_hash"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert report["thresholds"]["min_coverage"] == 0.98
