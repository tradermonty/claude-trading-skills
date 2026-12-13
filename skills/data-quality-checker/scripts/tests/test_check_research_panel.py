"""Offline deterministic tests for the research panel checker (issue #1026)."""

from __future__ import annotations

import json
from pathlib import Path

import check_research_panel as crp
import pytest
from panel_builder import spec_copy, write_panel

SKILL_DIR = Path(__file__).resolve().parents[2]
EXAMPLE_DIR = SKILL_DIR / "assets" / "research_panel_example"


def run(tmp_path, spec, **kwargs):
    manifest = write_panel(
        tmp_path / "panel",
        spec,
        **{k: v for k, v in kwargs.items() if k in ("obs_fields", "skip_files")},
    )
    opts = {k: v for k, v in kwargs.items() if k not in ("obs_fields", "skip_files")}
    return crp.run_check(manifest, **opts)


def findings(report):
    return {f["code"]: f for f in report["structural_checks"]["findings"]}


def blocking_codes(report):
    return {
        f["code"] for f in report["structural_checks"]["findings"] if f["severity"] == "blocking"
    }


# ---------------------------------------------------------------------------
# Clean panel and report shape
# ---------------------------------------------------------------------------


def test_clean_panel_passes(tmp_path):
    report = run(tmp_path, spec_copy())
    assert report["status"] == "PASS", report["blocking_reasons"]
    assert report["blocking_reasons"] == []
    assert not [f for f in report["structural_checks"]["findings"] if f["severity"] != "info"]


def test_report_shape_is_stable_contract(tmp_path):
    report = run(tmp_path, spec_copy())
    assert report["schema"] == "research_panel_check"
    assert report["schema_version"] == "1.0"
    assert set(report) >= {
        "schema",
        "schema_version",
        "generated_by",
        "status",
        "blocking_reasons",
        "inputs",
        "declarations",
        "structural_checks",
        "provider_verification",
        "thresholds",
        "check_hash",
    }
    pv = report["provider_verification"]
    assert pv["performed"] is False
    assert len(pv["not_checked"]) >= 6
    assert report["thresholds"] == {
        "min_coverage": 0.98,
        "max_examples": 20,
        "min_delisting_period_days": 730,
        "min_security_coverage": 0.95,
        "min_turnover_period_days": 365,
        "min_annual_turnover": 0.01,
        "max_missing_sessions_per_security": 2,
        "stop_tolerance_sessions": 2,
        "max_tail_gap_securities": 2,
    }
    assert report["gate_flags"] == []
    assert len(report["check_hash"]) == 64
    sc = report["structural_checks"]
    assert set(sc) >= {"findings", "coverage_by_date", "checks_skipped", "summary"}
    for finding in sc["findings"]:
        assert set(finding) >= {"code", "severity", "message", "count", "examples"}
        assert finding["severity"] in {"blocking", "warning", "info"}
    assert "generated_at" not in report["generated_by"]
    assert report["declarations"]["universe"]["name"] == "Test Universe"


def test_coverage_table_rows(tmp_path):
    report = run(tmp_path, spec_copy())
    rows = report["structural_checks"]["coverage_by_date"]
    assert [r["date"] for r in rows] == [
        "2026-03-02",
        "2026-03-03",
        "2026-03-04",
        "2026-03-05",
        "2026-03-06",
    ]
    assert [r["expected"] for r in rows] == [4, 4, 4, 3, 3]
    assert all(r["observed"] == r["expected"] for r in rows)
    assert all(r["missing"] == 0 and r["unexpected"] == 0 and r["ratio"] == 1.0 for r in rows)


def test_inputs_hashes_and_determinism(tmp_path):
    spec = spec_copy()
    manifest = write_panel(tmp_path / "a", spec)
    first = crp.run_check(manifest)
    second = crp.run_check(manifest)
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    inputs = first["inputs"]
    assert len(inputs["input_hash"]) == 64
    assert inputs["manifest"]["path"] == "manifest.json"
    assert len(inputs["manifest"]["sha256"]) == 64
    obs = inputs["files"]["observations_file"]
    assert obs["path"] == "observations.csv"
    assert obs["rows"] == len(spec["observations"])
    # Same content in another directory gives the same input_hash.
    other = crp.run_check(write_panel(tmp_path / "b", spec_copy()))
    assert other["inputs"]["input_hash"] == inputs["input_hash"]
    # Changing one data file changes the hash.
    spec2 = spec_copy()
    spec2["observations"][0]["close"] = "10.51"
    changed = crp.run_check(write_panel(tmp_path / "c", spec2))
    assert changed["inputs"]["input_hash"] != inputs["input_hash"]


# ---------------------------------------------------------------------------
# Manifest and file level checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: m.pop("schema_version"),
        lambda m: m.update(schema_version="2.0"),
        lambda m: m.pop("contract"),
        lambda m: m["source"].pop("provider"),
        lambda m: m["source"].update(retrieved_at="yesterday"),
        lambda m: m["as_of_clock"].update(timezone="Mars/Olympus"),
        lambda m: m["as_of_clock"].update(decision_rule="whenever"),
        lambda m: m["as_of_clock"].pop("decision_time"),
        lambda m: m.pop("corporate_actions"),
        lambda m: m["corporate_actions"].update(price_adjustment="magic"),
        lambda m: m["corporate_actions"].update(total_return="yes"),
        lambda m: m["corporate_actions"].update(delisting_returns="maybe"),
        lambda m: m["universe"].update(allowed_security_types=["unicorn"]),
        lambda m: m["universe"].update(allowed_security_types=[]),
        lambda m: m.pop("period"),
        lambda m: m["period"].update(start="2026-03-09", end="2026-03-02"),
        lambda m: m.pop("calendar_file"),
    ],
)
def test_manifest_declaration_errors_block(tmp_path, mutate):
    spec = spec_copy()
    mutate(spec["manifest"])
    report = run(tmp_path, spec)
    assert report["status"] == "INSUFFICIENT_DATA"
    assert "manifest_invalid" in blocking_codes(report)
    assert report["blocking_reasons"]


def test_manifest_errors_list_each_problem(tmp_path):
    spec = spec_copy()
    spec["manifest"].pop("schema_version")
    spec["manifest"]["corporate_actions"]["price_adjustment"] = "magic"
    report = run(tmp_path, spec)
    examples = " | ".join(str(e) for e in findings(report)["manifest_invalid"]["examples"])
    assert "schema_version" in examples
    assert "price_adjustment" in examples


def test_unknown_extra_manifest_keys_are_ignored(tmp_path):
    spec = spec_copy()
    spec["manifest"]["x_note"] = "ignored"
    assert run(tmp_path, spec)["status"] == "PASS"


def test_availability_column_null_blocks_unless_attested(tmp_path):
    spec = spec_copy()
    spec["manifest"]["as_of_clock"]["availability_column"] = None
    spec["manifest"]["as_of_clock"].pop("decision_time")
    report = run(tmp_path, spec)
    assert report["status"] == "INSUFFICIENT_DATA"
    assert findings(report)["look_ahead_unchecked"]["severity"] == "blocking"
    spec["manifest"]["as_of_clock"]["availability"] = "assumed_from_decision_rule"
    attested = run(tmp_path / "a", spec)
    assert attested["status"] == "WARN"
    assert attested["gate_flags"] == ["look_ahead_unchecked"]


def test_missing_referenced_file_blocks_and_skips_dependents(tmp_path):
    report = run(tmp_path, spec_copy(), skip_files=("observations_file",))
    assert report["status"] == "INSUFFICIENT_DATA"
    assert "file_missing" in blocking_codes(report)
    skipped = {s["check"] for s in report["structural_checks"]["checks_skipped"]}
    assert {"coverage", "duplicates", "invalid_prices", "late_data"} <= skipped
    assert report["structural_checks"]["coverage_by_date"] == []


def test_missing_required_columns_block(tmp_path):
    fields = ["date", "security_id", "open", "high", "low", "volume", "available_at"]
    report = run(tmp_path, spec_copy(), obs_fields=fields)
    finding = findings(report)["csv_missing_columns"]
    assert finding["severity"] == "blocking"
    assert "close" in json.dumps(finding["examples"])


def test_duplicate_csv_header_rejected(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    obs = manifest.parent / "observations.csv"
    obs.write_text(
        "date,security_id,open,high,low,close,close ,volume,available_at\n"
        "2026-03-02,SEC0001,1,2,1,1,1,10,2026-03-02T22:00:00Z\n",
        encoding="utf-8",
    )
    report = crp.run_check(manifest)
    assert "csv_duplicate_header" in blocking_codes(report)


def test_blank_header_names_ignored_and_whitespace_stripped(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    cal = manifest.parent / "calendar.csv"
    rows = "\n".join(
        ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09"]
    )
    cal.write_text(
        " date ,\n" + "\n".join(f"{d}," for d in rows.split("\n")) + "\n", encoding="utf-8"
    )
    report = crp.run_check(manifest)
    assert report["status"] == "PASS", report["blocking_reasons"]


def test_unparseable_dates_block(tmp_path):
    spec = spec_copy()
    spec["calendar"][1]["date"] = "03/03/2026"
    spec["observations"][0]["date"] = "2026-13-40"
    spec["membership"][0]["start_date"] = "soon"
    spec["master"][0]["listing_date"] = "never"
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["invalid_date"]["severity"] == "blocking"
    assert f["invalid_date"]["count"] >= 4


def test_period_must_sit_inside_calendar(tmp_path):
    spec = spec_copy()
    spec["manifest"]["period"] = {"start": "2026-02-01", "end": "2026-03-06"}
    report = run(tmp_path, spec)
    assert "period_outside_calendar" in blocking_codes(report)


def test_file_path_escape_rejected(tmp_path):
    spec = spec_copy()
    spec["manifest"]["observations_file"] = "../observations.csv"
    manifest = write_panel(tmp_path / "p", spec, skip_files=("observations_file",))
    report = crp.run_check(manifest)
    assert "file_path_invalid" in blocking_codes(report)


# ---------------------------------------------------------------------------
# Security master and roster
# ---------------------------------------------------------------------------


def test_master_duplicate_security_id(tmp_path):
    spec = spec_copy()
    spec["master"].append(dict(spec["master"][0], symbol="ALFB"))
    report = run(tmp_path, spec)
    assert findings(report)["master_duplicate_security_id"]["severity"] == "blocking"


def test_roster_security_missing_from_master(tmp_path):
    spec = spec_copy()
    spec["membership"].append(
        {"security_id": "SEC0099", "start_date": "2026-01-02", "end_date": "", "industry": "Banks"}
    )
    report = run(tmp_path, spec)
    finding = findings(report)["roster_security_not_in_master"]
    assert finding["severity"] == "blocking"
    assert "SEC0099" in json.dumps(finding["examples"])


def test_security_type_not_allowed_and_unknown(tmp_path):
    spec = spec_copy()
    spec["master"][1]["security_type"] = "etf"
    spec["master"][2]["security_type"] = "unicorn"
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["security_type_not_allowed"]["severity"] == "blocking"
    assert f["security_type_unknown"]["severity"] == "blocking"


def test_master_date_inversion(tmp_path):
    spec = spec_copy()
    spec["master"][3]["listing_date"] = "2026-03-05"
    report = run(tmp_path, spec)
    assert "master_date_inversion" in blocking_codes(report)


def test_symbol_shared_across_ids_is_info(tmp_path):
    spec = spec_copy()
    spec["master"][1]["symbol"] = "ALFA"
    report = run(tmp_path, spec)
    assert report["status"] == "PASS"
    assert findings(report)["symbol_shared_across_security_ids"]["severity"] == "info"


def test_roster_overlap_inversion_and_missing_industry(tmp_path):
    spec = spec_copy()
    spec["membership"].append(
        {
            "security_id": "SEC0001",
            "start_date": "2026-03-01",
            "end_date": "2026-03-03",
            "industry": "Software",
        }
    )
    spec["membership"][1]["industry"] = ""
    spec["membership"][2]["start_date"] = "2026-03-05"
    spec["membership"][2]["end_date"] = "2026-03-01"
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["roster_interval_overlap"]["severity"] == "blocking"
    assert f["roster_interval_inverted"]["severity"] == "blocking"
    assert f["roster_industry_missing"]["severity"] == "blocking"


def test_industry_change_is_info(tmp_path):
    spec = spec_copy()
    spec["membership"][0]["end_date"] = "2026-03-03"
    spec["membership"].append(
        {
            "security_id": "SEC0001",
            "start_date": "2026-03-04",
            "end_date": "",
            "industry": "Semiconductors",
        }
    )
    report = run(tmp_path, spec)
    assert report["status"] == "PASS", report["blocking_reasons"]
    assert findings(report)["industry_changes"]["severity"] == "info"


# ---------------------------------------------------------------------------
# Duplicates, coverage
# ---------------------------------------------------------------------------


def test_identical_duplicates_warn_conflicting_block(tmp_path):
    spec = spec_copy()
    spec["observations"].append(dict(spec["observations"][0]))
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["duplicate_keys_identical"]["severity"] == "warning"
    assert "duplicate_keys_conflicting" not in f
    assert report["status"] == "WARN"

    spec["observations"].append(dict(spec["observations"][5], close="10.40"))
    spec["observations"].append(dict(spec["observations"][5]))
    report = run(tmp_path / "x", spec)
    f = findings(report)
    assert f["duplicate_keys_conflicting"]["severity"] == "blocking"
    assert f["duplicate_keys_conflicting"]["count"] == 1
    assert report["status"] == "INSUFFICIENT_DATA"


def test_missing_observation_lowers_coverage_and_blocks(tmp_path):
    spec = spec_copy()
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (o["security_id"] == "SEC0002" and o["date"] == "2026-03-03")
    ]
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["missing_observations"]["count"] == 1
    assert f["coverage_below_threshold"]["severity"] == "blocking"
    row = report["structural_checks"]["coverage_by_date"][1]
    assert (row["expected"], row["observed"], row["missing"]) == (4, 3, 1)
    assert row["ratio"] == 0.75
    assert report["status"] == "INSUFFICIENT_DATA"
    assert any("coverage" in r for r in report["blocking_reasons"])


def test_min_coverage_option_relaxes_gate(tmp_path):
    spec = spec_copy()
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (o["security_id"] == "SEC0002" and o["date"] == "2026-03-03")
    ]
    report = run(tmp_path, spec, min_coverage=0.7, min_security_coverage=0.7)
    assert report["status"] == "WARN"
    assert report["thresholds"]["min_coverage"] == 0.7
    assert "coverage_below_threshold" not in findings(report)


def test_unexpected_observation_not_a_member_that_day(tmp_path):
    spec = spec_copy()
    extra = dict(
        spec["observations"][0],
        security_id="SEC0004",
        date="2026-03-05",
        available_at="2026-03-05T22:00:00Z",
    )
    spec["observations"].append(extra)
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["unexpected_observations"]["severity"] == "warning"
    row = report["structural_checks"]["coverage_by_date"][3]
    assert row["unexpected"] == 1
    assert report["status"] == "WARN"


def test_observation_security_not_in_master_blocks(tmp_path):
    spec = spec_copy()
    spec["observations"].append(dict(spec["observations"][0], security_id="SEC0777"))
    report = run(tmp_path, spec)
    assert "observation_security_unmapped" in blocking_codes(report)


def test_observation_outside_calendar_warns(tmp_path):
    spec = spec_copy()
    spec["observations"].append(
        dict(spec["observations"][0], date="2026-03-07", available_at="2026-03-07T22:00:00Z")
    )
    report = run(tmp_path, spec)
    assert findings(report)["observation_outside_calendar"]["severity"] == "warning"


def test_empty_roster_session_blocks(tmp_path):
    spec = spec_copy()
    for row in spec["membership"]:
        row["start_date"] = "2026-03-04"
        row["end_date"] = ""
    report = run(tmp_path, spec)
    assert "empty_roster_session" in blocking_codes(report)


def test_examples_are_capped_and_ordered(tmp_path):
    spec = spec_copy()
    spec["observations"] = [o for o in spec["observations"] if o["security_id"] != "SEC0001"]
    report = run(tmp_path, spec, max_examples=2)
    finding = findings(report)["missing_observations"]
    assert finding["count"] == 5
    assert len(finding["examples"]) == 2
    assert finding["examples"][0]["date"] == "2026-03-02"
    assert report["thresholds"]["max_examples"] == 2


# ---------------------------------------------------------------------------
# Late data
# ---------------------------------------------------------------------------


def test_late_data_blocks_next_session_open(tmp_path):
    spec = spec_copy()
    # Mar 3 session available 15:00Z on Mar 4; decision at Mar 4 09:30 EST = 14:30Z.
    spec["observations"][4]["available_at"] = "2026-03-04T15:00:00Z"
    report = run(tmp_path, spec)
    finding = findings(report)["late_data"]
    assert finding["severity"] == "blocking"
    assert finding["count"] == 1
    assert report["status"] == "INSUFFICIENT_DATA"


def test_available_exactly_at_decision_time_is_not_late(tmp_path):
    spec = spec_copy()
    spec["observations"][4]["available_at"] = "2026-03-04T14:30:00Z"
    assert "late_data" not in findings(run(tmp_path, spec))


def test_same_day_close_rule(tmp_path):
    spec = spec_copy()
    spec["manifest"]["as_of_clock"]["decision_rule"] = "same_day_close"
    spec["manifest"]["as_of_clock"]["decision_time"] = "16:00"
    # 22:00Z = 17:00 EST, after the 16:00 same-day decision time.
    report = run(tmp_path, spec)
    assert findings(report)["late_data"]["count"] == len(spec["observations"])
    for row in spec["observations"]:
        row["available_at"] = f"{row['date']}T20:00:00Z"
    assert "late_data" not in findings(run(tmp_path / "ok", spec))


def test_naive_available_at_uses_declared_timezone(tmp_path):
    spec = spec_copy()
    spec["observations"][4]["available_at"] = "2026-03-04 09:00:00"
    assert "late_data" not in findings(run(tmp_path, spec))
    spec["observations"][4]["available_at"] = "2026-03-04 09:45:00"
    assert "late_data" in findings(run(tmp_path / "late", spec))


def test_availability_column_declared_but_absent(tmp_path):
    fields = ["date", "security_id", "open", "high", "low", "close", "volume"]
    report = run(tmp_path, spec_copy(), obs_fields=fields)
    assert "csv_missing_columns" in blocking_codes(report)


def test_blank_or_invalid_available_at_blocks(tmp_path):
    spec = spec_copy()
    spec["observations"][0]["available_at"] = ""
    spec["observations"][1]["available_at"] = "not-a-time"
    report = run(tmp_path, spec)
    assert findings(report)["availability_invalid"]["count"] == 2
    assert report["status"] == "INSUFFICIENT_DATA"


# ---------------------------------------------------------------------------
# Invalid prices
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"close": "nan"}, "not_finite"),
        ({"close": "inf"}, "not_finite"),
        ({"open": ""}, "not_numeric"),
        ({"open": "abc"}, "not_numeric"),
        ({"low": "0"}, "non_positive"),
        ({"close": "-1"}, "non_positive"),
        ({"high": "9.0", "low": "9.4", "open": "9.2", "close": "9.3"}, "high_below_low"),
        ({"open": "12.00"}, "open_outside_range"),
        ({"close": "9.00"}, "close_outside_range"),
        ({"volume": "-5"}, "negative_volume"),
    ],
)
def test_invalid_price_reasons_on_members_block(tmp_path, changes, reason):
    spec = spec_copy()
    spec["observations"][0].update(changes)
    report = run(tmp_path, spec)
    finding = findings(report)["invalid_prices_members"]
    assert finding["severity"] == "blocking"
    assert finding["details"]["by_reason"][reason] >= 1
    assert report["status"] == "INSUFFICIENT_DATA"


def test_zero_volume_is_valid(tmp_path):
    spec = spec_copy()
    spec["observations"][0]["volume"] = "0"
    assert run(tmp_path, spec)["status"] == "PASS"


def test_invalid_prices_on_non_members_only_warn(tmp_path):
    spec = spec_copy()
    bad = dict(
        spec["observations"][0],
        security_id="SEC0004",
        date="2026-03-06",
        close="-1",
        available_at="2026-03-06T22:00:00Z",
    )
    spec["observations"].append(bad)
    report = run(tmp_path, spec)
    f = findings(report)
    assert f["invalid_prices_non_members"]["severity"] == "warning"
    assert "invalid_prices_members" not in f


# ---------------------------------------------------------------------------
# Terminal outcomes
# ---------------------------------------------------------------------------


def test_delisting_without_terminal_outcome_blocks(tmp_path):
    spec = spec_copy()
    spec["master"][3]["terminal_outcome"] = ""
    report = run(tmp_path, spec)
    finding = findings(report)["unresolved_terminal_outcome"]
    assert finding["severity"] == "blocking"
    assert "SEC0004" in json.dumps(finding["examples"])


@pytest.mark.parametrize(
    "value", ["unknown", "pending", "banana", "-1.5", "nan", "11", "1e999", "-1.01"]
)
def test_unresolved_or_invalid_terminal_values_block(tmp_path, value):
    spec = spec_copy()
    spec["master"][3]["terminal_outcome"] = value
    assert "unresolved_terminal_outcome" in blocking_codes(run(tmp_path, spec))


@pytest.mark.parametrize("value", ["0.05", "-1", "-0.35", "10"])
def test_numeric_terminal_values_pass(tmp_path, value):
    spec = spec_copy()
    spec["master"][3]["terminal_outcome"] = value
    assert run(tmp_path, spec)["status"] == "PASS"


@pytest.mark.parametrize("value", ["bankrupt", "acquired_cash", "other_resolved"])
def test_code_terminal_values_pass_only_when_delisting_returns_not_included(tmp_path, value):
    spec = spec_copy()
    spec["master"][3]["terminal_outcome"] = value
    assert "unresolved_terminal_outcome" in blocking_codes(run(tmp_path / "inc", spec))
    spec["manifest"]["corporate_actions"]["delisting_returns"] = "excluded"
    report = run(tmp_path / "exc", spec)
    assert "unresolved_terminal_outcome" not in findings(report)


def test_membership_end_in_period_without_outcome_blocks(tmp_path):
    spec = spec_copy()
    spec["membership"][1]["end_date"] = "2026-03-04"
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (o["security_id"] == "SEC0002" and o["date"] > "2026-03-04")
    ]
    report = run(tmp_path, spec)
    finding = findings(report)["unresolved_terminal_outcome"]
    assert "SEC0002" in json.dumps(finding["examples"])
    spec["master"][1]["terminal_outcome"] = "continues_trading"
    # The exit needs prices after it; restore them (they become post-exit info).
    spec["observations"].extend(
        dict(o, security_id="SEC0002")
        for o in spec_copy()["observations"]
        if o["security_id"] == "SEC0001" and o["date"] > "2026-03-04"
    )
    report = run(tmp_path / "ok", spec)
    assert report["status"] == "PASS", report["blocking_reasons"]
    assert "post_exit_observations" in findings(report)


def test_membership_ended_before_period_start_is_out_of_scope(tmp_path):
    spec = spec_copy()
    spec["membership"].append(
        {
            "security_id": "SEC0005",
            "start_date": "2025-01-02",
            "end_date": "2025-06-30",
            "industry": "Banks",
        }
    )
    spec["master"].append(
        dict(spec["master"][1], security_id="SEC0005", symbol="ECHO", terminal_outcome="")
    )
    assert run(tmp_path, spec)["status"] == "PASS"


def test_observations_stop_before_membership_end_without_delisting(tmp_path):
    spec = spec_copy()
    spec["observations"] = [
        o
        for o in spec["observations"]
        if not (o["security_id"] == "SEC0003" and o["date"] > "2026-03-03")
    ]
    report = run(tmp_path, spec)
    finding = findings(report)["observations_stop_without_delisting"]
    assert finding["severity"] == "blocking"
    assert "SEC0003" in json.dumps(finding["examples"])


def test_observations_stopping_with_delisting_record_is_fine(tmp_path):
    spec = spec_copy()
    spec["membership"][3]["end_date"] = ""
    report = run(tmp_path, spec)
    # SEC0004 is delisted on Mar 4 (record present), so the stop is explained.
    assert "observations_stop_without_delisting" not in findings(report)


# ---------------------------------------------------------------------------
# Survivorship and corporate actions
# ---------------------------------------------------------------------------


def test_zero_delistings_over_multi_year_period_warns(tmp_path):
    spec = spec_copy()
    spec["master"][3].update(delisting_date="", delisting_reason="", terminal_outcome="")
    spec["membership"][3]["end_date"] = ""
    spec["observations"] = [o for o in spec["observations"]]
    for sid_date in ("2026-03-05", "2026-03-06"):
        spec["observations"].append(
            dict(
                spec["observations"][0],
                security_id="SEC0004",
                date=sid_date,
                available_at=f"{sid_date}T22:00:00Z",
            )
        )
    short = run(tmp_path / "short", spec)
    assert "no_delistings_over_long_period" not in findings(short)
    spec["manifest"]["period"] = {"start": "2026-03-02", "end": "2026-03-06"}
    report = run(tmp_path / "long", spec, min_delisting_period_days=3)
    assert findings(report)["no_delistings_over_long_period"]["severity"] == "warning"
    assert report["status"] == "WARN"


def test_delisting_returns_excluded_warns(tmp_path):
    spec = spec_copy()
    spec["manifest"]["corporate_actions"]["delisting_returns"] = "excluded"
    report = run(tmp_path, spec)
    assert findings(report)["delisting_returns_excluded"]["severity"] == "warning"
    assert report["status"] == "WARN"


def test_total_return_on_raw_prices_warns(tmp_path):
    spec = spec_copy()
    spec["manifest"]["corporate_actions"]["price_adjustment"] = "raw"
    report = run(tmp_path, spec)
    assert findings(report)["total_return_without_dividend_adjustment"]["severity"] == "warning"


def test_observation_outside_listing_window_warns(tmp_path):
    spec = spec_copy()
    spec["master"][0]["listing_date"] = "2026-03-04"
    report = run(tmp_path, spec)
    assert findings(report)["observation_outside_listing_window"]["severity"] == "warning"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_pass_writes_reports_and_exits_zero(tmp_path, capsys):
    manifest = write_panel(tmp_path / "p", spec_copy())
    out = tmp_path / "out"
    code = crp.main(["--manifest", str(manifest), "--output-dir", str(out)])
    assert code == 0
    json_path = next(out.glob("research_panel_check_Test_Universe_2026-03-06_*.json"))
    md_path = json_path.with_suffix(".md")
    assert md_path.exists()
    report = json.loads(json_path.read_text(encoding="utf-8"))
    assert json_path.stem.endswith(report["check_hash"][:12])
    assert report["status"] == "PASS"
    text = md_path.read_text(encoding="utf-8")
    assert "PASS" in text and "Provider verification" in text and "not performed" in text.lower()
    assert report["inputs"]["input_hash"] in text


def test_cli_insufficient_data_exits_one(tmp_path):
    spec = spec_copy()
    spec["observations"][0]["close"] = "-1"
    manifest = write_panel(tmp_path / "p", spec)
    assert crp.main(["--manifest", str(manifest), "--output-dir", str(tmp_path / "o")]) == 1


def test_cli_warn_exits_zero(tmp_path):
    spec = spec_copy()
    spec["manifest"]["corporate_actions"]["delisting_returns"] = "excluded"
    manifest = write_panel(tmp_path / "p", spec)
    assert crp.main(["--manifest", str(manifest), "--output-dir", str(tmp_path / "o")]) == 0


def test_cli_missing_manifest_exits_two_with_stderr(tmp_path, capsys):
    code = crp.main(["--manifest", str(tmp_path / "nope.json"), "--output-dir", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "Error" in captured.err


def test_cli_invalid_json_manifest_exits_two(tmp_path, capsys):
    path = tmp_path / "manifest.json"
    path.write_text("{not json", encoding="utf-8")
    assert crp.main(["--manifest", str(path), "--output-dir", str(tmp_path / "o")]) == 2
    assert "Error" in capsys.readouterr().err


def test_cli_non_object_manifest_exits_two(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text("[1, 2]", encoding="utf-8")
    assert crp.main(["--manifest", str(path), "--output-dir", str(tmp_path / "o")]) == 2


@pytest.mark.parametrize("value", ["0", "1.5", "-0.1", "abc"])
def test_cli_rejects_bad_min_coverage(tmp_path, value, capsys):
    manifest = write_panel(tmp_path / "p", spec_copy())
    code = crp.main(
        ["--manifest", str(manifest), "--min-coverage", value, "--output-dir", str(tmp_path)]
    )
    assert code == 2


def test_cli_rejects_bad_max_examples(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    assert (
        crp.main(
            ["--manifest", str(manifest), "--max-examples", "0", "--output-dir", str(tmp_path)]
        )
        == 2
    )


def test_cli_generated_at_is_echoed_only_when_given(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    out = tmp_path / "o"
    crp.main(
        [
            "--manifest",
            str(manifest),
            "--output-dir",
            str(out),
            "--generated-at",
            "2026-03-10T00:00:00Z",
        ]
    )
    report = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    assert report["generated_by"]["generated_at"] == "2026-03-10T00:00:00Z"


def test_cli_output_is_byte_identical_across_runs(tmp_path):
    manifest = write_panel(tmp_path / "p", spec_copy())
    a, b = tmp_path / "a", tmp_path / "b"
    crp.main(["--manifest", str(manifest), "--output-dir", str(a)])
    crp.main(["--manifest", str(manifest), "--output-dir", str(b)])
    for name in sorted(p.name for p in a.iterdir()):
        assert (a / name).read_bytes() == (b / name).read_bytes()


def test_cli_unsafe_universe_name_is_sanitised(tmp_path):
    spec = spec_copy()
    spec["manifest"]["universe"]["name"] = "../evil name/x"
    manifest = write_panel(tmp_path / "p", spec)
    out = tmp_path / "o"
    crp.main(["--manifest", str(manifest), "--output-dir", str(out)])
    names = [p.name for p in out.iterdir()]
    assert all("/" not in n and not n.startswith("..") for n in names)
    assert len(names) == 2


def test_cli_invalid_manifest_still_writes_report(tmp_path):
    spec = spec_copy()
    spec["manifest"].pop("period")
    manifest = write_panel(tmp_path / "p", spec)
    out = tmp_path / "o"
    assert crp.main(["--manifest", str(manifest), "--output-dir", str(out)]) == 1
    names = sorted(p.name for p in out.iterdir())
    assert len(names) == 2
    assert all(n.startswith("research_panel_check_Test_Universe_unknown_") for n in names)


# ---------------------------------------------------------------------------
# Bundled synthetic example
# ---------------------------------------------------------------------------


def test_clean_example_passes():
    report = crp.run_check(EXAMPLE_DIR / "clean" / "manifest.json")
    assert report["status"] == "PASS", report["blocking_reasons"]
    codes = {f["code"] for f in report["structural_checks"]["findings"]}
    assert {"symbol_shared_across_security_ids", "industry_changes"} <= codes
    assert len(report["structural_checks"]["coverage_by_date"]) == 60


def test_broken_example_exercises_each_finding():
    report = crp.run_check(EXAMPLE_DIR / "broken" / "manifest.json")
    assert report["status"] == "INSUFFICIENT_DATA"
    codes = {f["code"] for f in report["structural_checks"]["findings"]}
    expected = {
        "master_duplicate_security_id",
        "roster_security_not_in_master",
        "security_type_not_allowed",
        "roster_interval_overlap",
        "roster_industry_missing",
        "duplicate_keys_identical",
        "duplicate_keys_conflicting",
        "missing_observations",
        "coverage_below_threshold",
        "pre_inclusion_observations",
        "observation_outside_calendar",
        "late_data",
        "invalid_prices_members",
        "unresolved_terminal_outcome",
        "observations_stop_without_delisting",
        "delisting_returns_excluded",
    }
    assert expected <= codes, expected - codes


def test_example_files_are_small():
    for path in EXAMPLE_DIR.rglob("*"):
        if path.is_file():
            assert path.stat().st_size < 500 * 1024, path
    text = "".join(p.read_text(encoding="utf-8") for p in EXAMPLE_DIR.rglob("*") if p.is_file())
    assert "/Users/" not in text
