"""Regression tests for gate holes found in review of the research panel checker."""

from __future__ import annotations

import json
import shutil
from datetime import date

import check_research_panel as crp
import pytest
from panel_builder import spec_copy, write_panel


def run(tmp_path, spec, **kwargs):
    write_kwargs = {k: v for k, v in kwargs.items() if k in ("obs_fields", "skip_files")}
    manifest = write_panel(tmp_path / "panel", spec, **write_kwargs)
    opts = {k: v for k, v in kwargs.items() if k not in write_kwargs}
    return crp.run_check(manifest, **opts)


def findings(report):
    return {f["code"]: f for f in report["structural_checks"]["findings"]}


def blocking(report):
    return {
        f["code"] for f in report["structural_checks"]["findings"] if f["severity"] == "blocking"
    }


def drop_obs(spec, sid, after=None):
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (o["security_id"] == sid and (after is None or o["date"] > after))
    ]


# ---------------------------------------------------------------------------
# P1-1 malformed input never crashes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "role"),
    [
        ("observations.csv", "observations_file"),
        ("membership.csv", "membership_file"),
        ("security_master.csv", "security_master_file"),
    ],
)
def test_ragged_rows_are_blocking_findings(tmp_path, filename, role):
    manifest = write_panel(tmp_path / "p", spec_copy())
    path = manifest.parent / filename
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1].rsplit(",", 2)[0]  # too short
    lines[2] = lines[2] + ",extra"  # too long
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = crp.run_check(manifest)
    finding = findings(report)["csv_row_malformed"]
    assert finding["severity"] == "blocking"
    assert finding["count"] == 2
    assert {e["role"] for e in finding["examples"]} == {role}
    assert [e["line"] for e in finding["examples"]] == [2, 3]
    assert report["status"] == "INSUFFICIENT_DATA"
    json.dumps(report)


def test_oversized_field_is_blocking_not_a_crash(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    path = manifest.parent / "observations.csv"
    path.write_text(path.read_text(encoding="utf-8") + "2026-03-02,SEC0001," + "x" * 200000 + "\n")
    report = crp.run_check(manifest)
    assert findings(report)["csv_parse_error"]["severity"] == "blocking"
    assert report["status"] == "INSUFFICIENT_DATA"
    skipped = {s["check"] for s in report["structural_checks"]["checks_skipped"]}
    assert "coverage" in skipped


def test_availability_column_may_not_be_a_core_column(tmp_path):
    spec = spec_copy()
    spec["manifest"]["as_of_clock"]["availability_column"] = "date"
    report = run(tmp_path, spec)
    assert "manifest_invalid" in blocking(report)
    json.dumps(report)


def test_report_json_encoder_handles_dates():
    assert json.loads(crp.dumps_report({"d": date(2026, 1, 2)})) == {"d": "2026-01-02"}


def test_nan_and_infinity_in_manifest_exit_two(tmp_path, capsys):
    manifest = write_panel(tmp_path / "p", spec_copy())
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace('"fictional"', "NaN"), encoding="utf-8")
    assert crp.main(["--manifest", str(manifest), "--output-dir", str(tmp_path / "o")]) == 2
    assert "Error" in capsys.readouterr().err
    manifest.write_text(text.replace('"fictional"', "Infinity"), encoding="utf-8")
    assert crp.main(["--manifest", str(manifest), "--output-dir", str(tmp_path / "o")]) == 2


def test_unexpected_exception_exits_two_not_one(tmp_path, monkeypatch, capsys):
    manifest = write_panel(tmp_path / "p", spec_copy())

    def boom(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(crp, "run_check", boom)
    code = crp.main(["--manifest", str(manifest), "--output-dir", str(tmp_path / "o")])
    assert code == 2
    assert "kaboom" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# P1-2 per-security coverage
# ---------------------------------------------------------------------------


def test_member_never_observed_blocks(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0002")
    report = run(tmp_path, spec)
    finding = findings(report)["member_never_observed"]
    assert finding["severity"] == "blocking"
    assert "SEC0002" in json.dumps(finding["examples"])
    assert "security_coverage_below_threshold" not in findings(report)


def test_security_coverage_below_threshold_blocks_and_is_tunable(tmp_path):
    spec = spec_copy()
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (o["security_id"] == "SEC0002" and o["date"] == "2026-03-03")
    ]
    report = run(tmp_path, spec, min_coverage=0.5, max_missing_sessions_per_security=0)
    finding = findings(report)["security_coverage_below_threshold"]
    assert finding["severity"] == "blocking"
    assert finding["examples"][0]["security_id"] == "SEC0002"
    assert finding["examples"][0]["ratio"] == 0.8
    relaxed = run(
        tmp_path / "r",
        spec,
        min_coverage=0.5,
        min_security_coverage=0.7,
        max_missing_sessions_per_security=0,
    )
    assert "security_coverage_below_threshold" not in findings(relaxed)
    assert relaxed["thresholds"]["min_security_coverage"] == 0.7


# ---------------------------------------------------------------------------
# P1-3 stop check
# ---------------------------------------------------------------------------


def test_stop_check_ignores_delisting_after_the_period(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0003", after="2026-03-03")
    spec["master"][2]["delisting_date"] = "2027-06-30"
    spec["master"][2]["terminal_outcome"] = "0.0"
    assert "observations_stop_without_delisting" in blocking(run(tmp_path, spec))


def test_stop_check_compares_to_in_period_delisting_date(tmp_path):
    spec = spec_copy()
    drop_obs(spec, "SEC0004", after="2026-03-03")
    report = run(tmp_path, spec)
    assert "observations_stop_before_delisting" in blocking(report)


# ---------------------------------------------------------------------------
# P1-4 last session late-data hole
# ---------------------------------------------------------------------------


def test_calendar_must_extend_past_period_end_for_next_session_open(tmp_path):
    spec = spec_copy()
    spec["calendar"] = spec["calendar"][:5]
    report = run(tmp_path, spec)
    finding = findings(report)["late_check_not_evaluable"]
    assert finding["severity"] == "blocking"
    assert finding["count"] == 3


def test_same_day_close_has_no_unevaluable_rows(tmp_path):
    spec = spec_copy()
    spec["calendar"] = spec["calendar"][:5]
    spec["manifest"]["as_of_clock"]["decision_rule"] = "same_day_close"
    spec["manifest"]["as_of_clock"]["decision_time"] = "23:30"
    assert "late_check_not_evaluable" not in findings(run(tmp_path, spec))


# ---------------------------------------------------------------------------
# P1-5 static roster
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


def test_static_roster_blocks_over_long_period(tmp_path):
    report = run(tmp_path, static_spec(), min_turnover_period_days=3)
    finding = findings(report)["roster_static_no_turnover"]
    assert finding["severity"] == "blocking"
    assert report["thresholds"]["min_turnover_period_days"] == 3


def test_static_roster_short_period_is_not_flagged(tmp_path):
    assert "roster_static_no_turnover" not in findings(run(tmp_path, static_spec()))


def test_fixed_basket_declaration_downgrades_static_roster_to_warning(tmp_path):
    spec = static_spec()
    spec["manifest"]["universe"]["membership_kind"] = "fixed_basket"
    report = run(tmp_path, spec, min_turnover_period_days=3)
    assert findings(report)["roster_static_no_turnover"]["severity"] == "warning"


def test_turnover_is_not_flagged_when_exit_and_delisting_exist(tmp_path):
    assert "roster_static_no_turnover" not in findings(
        run(tmp_path, spec_copy(), min_turnover_period_days=3)
    )


def test_survivorship_counts_only_delistings_inside_the_period(tmp_path):
    spec = spec_copy()
    spec["membership"][3]["end_date"] = "2025-12-31"
    spec["master"][3]["delisting_date"] = "2025-12-31"
    drop_obs(spec, "SEC0004")
    report = run(tmp_path, spec, min_delisting_period_days=3)
    assert "no_delistings_over_long_period" in findings(report)


# ---------------------------------------------------------------------------
# P2-6 check_hash
# ---------------------------------------------------------------------------


def test_check_hash_covers_thresholds_while_input_hash_does_not(tmp_path):
    spec = spec_copy()
    a = run(tmp_path / "a", spec)
    b = run(tmp_path / "b", spec, min_coverage=0.5)
    assert a["inputs"]["input_hash"] == b["inputs"]["input_hash"]
    assert a["check_hash"] != b["check_hash"]
    c = run(tmp_path / "c", spec)
    assert a["check_hash"] == c["check_hash"]


# ---------------------------------------------------------------------------
# P2-7 terminal outcomes
# ---------------------------------------------------------------------------


def test_continues_trading_with_in_period_delisting_is_a_contradiction(tmp_path):
    spec = spec_copy()
    spec["manifest"]["corporate_actions"]["delisting_returns"] = "excluded"
    spec["master"][3]["terminal_outcome"] = "continues_trading"
    assert "terminal_outcome_contradiction" in blocking(run(tmp_path, spec))


def test_continues_trading_exit_needs_post_exit_prices(tmp_path):
    spec = spec_copy()
    spec["membership"][1]["end_date"] = "2026-03-04"
    spec["master"][1]["terminal_outcome"] = "continues_trading"
    drop_obs(spec, "SEC0002", after="2026-03-04")
    assert "exit_without_post_exit_prices" in blocking(run(tmp_path, spec))


# ---------------------------------------------------------------------------
# P2-8 member after delisting
# ---------------------------------------------------------------------------


def test_roster_interval_open_past_delisting_blocks(tmp_path):
    spec = spec_copy()
    spec["membership"][3]["end_date"] = ""
    finding = findings(run(tmp_path, spec))["member_after_delisting"]
    assert finding["severity"] == "blocking"
    assert "SEC0004" in json.dumps(finding["examples"])


# ---------------------------------------------------------------------------
# P2-9 availability semantics
# ---------------------------------------------------------------------------


def test_date_only_available_at_is_invalid(tmp_path):
    spec = spec_copy()
    spec["observations"][0]["available_at"] = "2026-03-03"
    assert findings(run(tmp_path, spec))["availability_invalid"]["count"] == 1


def test_available_before_the_observation_date_blocks(tmp_path):
    spec = spec_copy()
    spec["observations"][4]["available_at"] = "2026-03-01T22:00:00Z"
    report = run(tmp_path, spec)
    assert findings(report)["availability_before_observation"]["severity"] == "blocking"
    assert "late_data" not in findings(report)


def test_retrieved_before_period_end_blocks(tmp_path):
    spec = spec_copy()
    spec["manifest"]["source"]["retrieved_at"] = "2026-03-01T00:00:00Z"
    assert "retrieved_before_data" in blocking(run(tmp_path, spec))


def test_available_after_retrieval_blocks(tmp_path):
    spec = spec_copy()
    spec["manifest"]["source"]["retrieved_at"] = "2026-03-06T12:00:00Z"
    assert findings(run(tmp_path, spec))["retrieved_before_data"]["count"] >= 1


# ---------------------------------------------------------------------------
# P2-10 aliased files
# ---------------------------------------------------------------------------


def test_two_roles_with_identical_content_are_blocked(tmp_path):
    spec = spec_copy()
    spec["manifest"]["calendar_file"] = "observations.csv"
    report = run(tmp_path, spec)
    finding = findings(report)["file_role_alias"]
    assert finding["severity"] == "blocking"
    assert set(finding["examples"][0]["roles"]) == {"calendar_file", "observations_file"}


# ---------------------------------------------------------------------------
# P3
# ---------------------------------------------------------------------------


def test_availability_column_whitespace_is_stripped(tmp_path):
    spec = spec_copy()
    spec["manifest"]["as_of_clock"]["availability_column"] = " available_at "
    assert run(tmp_path, spec)["status"] == "PASS"


def test_ex_member_delisted_in_period_is_out_of_scope(tmp_path):
    spec = spec_copy()
    spec["membership"].append(
        {
            "security_id": "OLD1",
            "start_date": "2015-01-02",
            "end_date": "2020-06-30",
            "industry": "X",
        }
    )
    spec["master"].append(
        dict(
            spec["master"][1],
            security_id="OLD1",
            symbol="OLD",
            delisting_date="2026-03-03",
            terminal_outcome="",
        )
    )
    assert "unresolved_terminal_outcome" not in findings(run(tmp_path, spec))


def test_manifest_path_is_the_file_name_as_given(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    renamed = manifest.parent / "my panel.json"
    shutil.copy(manifest, renamed)
    report = crp.run_check(renamed)
    assert report["inputs"]["manifest"]["path"] == "my panel.json"


def test_membership_kind_must_be_known(tmp_path):
    spec = spec_copy()
    spec["manifest"]["universe"]["membership_kind"] = "bogus"
    assert "manifest_invalid" in blocking(run(tmp_path / "bad", spec))
    spec["manifest"]["universe"]["membership_kind"] = "point_in_time"
    assert run(tmp_path / "ok", spec)["status"] == "PASS"


@pytest.mark.parametrize(("field", "value"), [("open", "1_0.00"), ("volume", "1_000")])
def test_underscore_numbers_block_member_observations(tmp_path, field, value):
    spec = spec_copy()
    spec["observations"][0][field] = value
    report = run(tmp_path, spec)
    assert "invalid_prices_members" in blocking(report)
    assert findings(report)["invalid_prices_members"]["examples"][0]["reasons"] == ["not_numeric"]


def test_underscore_number_cannot_resolve_delisting(tmp_path):
    spec = spec_copy()
    spec["master"][-1]["terminal_outcome"] = "0.0_5"
    assert "unresolved_terminal_outcome" in blocking(run(tmp_path, spec))


def test_repeated_calendar_dates_identify_first_and_duplicate_lines(tmp_path):
    spec = spec_copy()
    spec["calendar"].extend([spec["calendar"][0]] * 2)
    report = run(tmp_path, spec)
    assert "duplicate_calendar_date" in blocking(report)
    finding = findings(report)["duplicate_calendar_date"]
    assert finding["count"] == 2
    assert [(e["date"], e["first_line"], e["line"]) for e in finding["examples"]] == [
        ("2026-03-02", 2, 8),
        ("2026-03-02", 2, 9),
    ]
