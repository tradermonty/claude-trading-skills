"""Fictional session grids, vintages and an actual research_panel_check gate."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from sig_panel import load_panel

CLOCK = {"calendar": "DEMO", "timezone": "America/New_York"}
GRID = """date,observed_at,decision_at
2026-03-06,2026-03-06T16:00:00-05:00,2026-03-06T16:05:00-05:00
2026-03-09,2026-03-09T16:00:00-04:00,2026-03-09T16:05:00-04:00
"""
HEADER = "date,security_id,open,high,low,close,volume,observed_at,available_at,price_basis,source_revision\n"
FIRST = "2026-03-06,A1,10,15,8,13,20,2026-03-06T21:00:00Z,2026-03-06T21:00:01Z,raw,v1\n"
SECOND = "2026-03-09,A1,11,12,7,10,0,2026-03-09T20:00:00Z,2026-03-09T20:05:00Z,raw,v1\n"
BARS = HEADER + FIRST + SECOND


def write_file(root, name, text):
    data = text.encode("utf-8")
    (root / name).write_bytes(data)
    return {"path": name, "sha256": hashlib.sha256(data).hexdigest()}


def panel(root, observations=BARS, grid=GRID, scope="single"):
    return {
        "scope": scope,
        "calendar": "DEMO",
        "price_basis": "raw",
        "source_revision": "v1",
        "sessions": write_file(root, "sessions.csv", grid),
        "observations": write_file(root, "observations.csv", observations),
    }


def test_dst_change_zero_volume_and_exact_cutoff(tmp_path):
    spec = panel(tmp_path)
    result = load_panel(tmp_path, spec, CLOCK)
    assert result.sessions[1]["session"] == "2026-03-09"
    assert result.bars["A1"][1]["volume"] == 0
    assert result.bars["A1"][1]["available_dt"].isoformat() == "2026-03-09T20:05:00+00:00"
    assert result.coverage["provider_verified"] is False
    assert result.coverage["universe_coverage"] == "unverified"
    assert result.digest == load_panel(tmp_path, dict(reversed(list(spec.items()))), CLOCK).digest
    changed = panel(tmp_path, BARS.replace("20:05:00Z", "20:05:01Z"))
    assert result.digest != load_panel(tmp_path, changed, CLOCK).digest


def test_instruments_never_fill_each_others_gaps(tmp_path):
    spec = panel(tmp_path, HEADER + SECOND.replace("A1", "B1") + FIRST)
    with pytest.raises(ValueError, match="panel.scope"):
        load_panel(tmp_path, spec, CLOCK)
    spec["scope"] = "independent"
    result = load_panel(tmp_path, spec, CLOCK)
    assert result.instruments == ["A1", "B1"]
    assert result.bars["A1"][1] is result.bars["B1"][0] is None
    assert result.bars["A1"][0]["close"] == 13
    assert result.bars["B1"][1]["close"] == 10
    assert result.coverage["universe_coverage"] == "unverified"


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (BARS + SECOND, "duplicate"),
        (HEADER + SECOND + FIRST, "increase"),
        (HEADER, "at least one"),
        (BARS.replace("2026-03-06,A1", "2026-03-07,A1"), "outside"),
        (BARS.replace("T21:00:00Z", "T20:00:00Z"), "observed_at"),
        (BARS.replace("21:00:01Z", "20:59:59Z"), "available_at"),
        (BARS.replace("21:00:01Z", "21:00:01"), "available_at"),
        (BARS.replace("21:00:01Z", "21:00:01-01:60"), "available_at"),
        (BARS.replace("T20:05:00Z", "T24:05:00Z"), "available_at"),
        (BARS.replace("raw,v1", "split_adjusted,v1", 1), "price_basis"),
        (BARS.replace("raw,v1", "raw,v2", 1), "source_revision"),
        (BARS.replace("2026-03-06,A1", "2026-03-06,"), "security_id"),
        (BARS.replace("open,high", "high,high"), "columns"),
        (BARS.replace("raw,v1", "raw,v1,ignored"), "column count"),
        (BARS.replace("10,15", "10,11"), "OHLC"),
        (BARS.replace("10,15", "NaN,15"), "open"),
        (BARS.replace("10,15", "0,15"), "open"),
        (BARS.replace("13,20,", "13,-1,"), "volume"),
        (BARS.replace("13,20,", "13,1e-700,"), "volume"),
    ],
)
def test_bad_observations(tmp_path, bad, reason):
    with pytest.raises(ValueError, match="panel.observations.*" + reason):
        load_panel(tmp_path, panel(tmp_path, bad), CLOCK)


@pytest.mark.parametrize(
    ("grid", "reason"),
    [
        (GRID.replace("-04:00", "-05:00"), "offset"),
        (GRID.replace("16:05:00", "15:59:59"), "decision_at"),
        (GRID.replace("2026-03-06,", "2026-03-05,"), "session date"),
        (GRID.replace("2026-03-06,", "2026-02-31,"), "YYYY-MM-DD"),
        (GRID + GRID.splitlines(True)[1], "strictly"),
        (GRID.splitlines()[0], "empty"),
    ],
)
def test_bad_grid(tmp_path, grid, reason):
    with pytest.raises(ValueError, match="panel.sessions.*" + reason):
        load_panel(tmp_path, panel(tmp_path, grid=grid), CLOCK)


def test_zone_and_calendar_must_match(tmp_path):
    spec = panel(tmp_path)
    for k, v in (("calendar", "WRONG"), ("timezone", "Missing/Timezone")):
        with pytest.raises(ValueError, match=k):
            load_panel(tmp_path, spec, {**CLOCK, k: v})


def test_file_pin_and_path(tmp_path):
    spec = panel(tmp_path)
    spec["observations"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="observations.sha256"):
        load_panel(tmp_path, spec, CLOCK)
    spec["sessions"]["path"] = "../sessions.csv"
    with pytest.raises(ValueError, match="sessions.path"):
        load_panel(tmp_path, spec, CLOCK)


def test_linked_input_is_not_followed(tmp_path):
    spec = panel(tmp_path)
    (tmp_path / "alias.csv").symlink_to("sessions.csv")
    spec["sessions"]["path"] = "alias.csv"
    with pytest.raises(ValueError, match="sessions.path"):
        load_panel(tmp_path, spec, CLOCK)


def historical(root, first_day="2026-03-09"):
    # Exercise the real upstream writer in the repository. Packaged commands use
    # only the pinned JSON and never import the checker or open its file paths.
    sys.path.insert(0, str(SCRIPTS.parents[1] / "data-quality-checker" / "scripts"))
    try:
        from check_research_panel import run_check
    finally:
        sys.path.pop(0)
    observations = BARS + (FIRST + SECOND).replace("A1", "B1")
    spec = panel(root, observations, scope="historical_universe")
    spec["membership"] = write_file(
        root,
        "membership.csv",
        f"security_id,start_date,end_date,industry\nA1,2026-03-06,,X\nB1,{first_day},,Y\n",
    )
    write_file(
        root,
        "master.csv",
        "security_id,symbol,security_type,listing_date,delisting_date,delisting_reason,terminal_outcome\n"
        "A1,DEMOA,common_stock,2020-01-01,,,\nB1,DEMOB,common_stock,2020-01-01,,,\n",
    )
    declarations = {
        "contract": "research_panel",
        "schema_version": "1.0",
        "source": {
            "provider": "fictional",
            "dataset": "test",
            "retrieved_at": "2026-03-11T01:00:00Z",
        },
        "as_of_clock": {
            "timezone": CLOCK["timezone"],
            "observation_time": "close",
            "decision_rule": "same_day_close",
            "decision_time": "16:05",
            "availability_column": "available_at",
        },
        "calendar_file": "sessions.csv",
        "observations_file": "observations.csv",
        "universe": {
            "name": "test",
            "membership_file": "membership.csv",
            "security_master_file": "master.csv",
            "allowed_security_types": ["common_stock"],
            "membership_kind": "point_in_time",
        },
        "corporate_actions": {
            "price_adjustment": "raw",
            "total_return": False,
            "delisting_returns": "included",
        },
        "period": {"start": "2026-03-06", "end": "2026-03-09"},
    }
    write_file(root, "declarations.json", json.dumps(declarations))
    report = run_check(root / "declarations.json")
    assert report["status"] in ("PASS", "WARN"), report["blocking_reasons"]
    spec["quality_report"] = write_file(root, "gate.json", json.dumps(report))
    spec["check_hash"] = report["check_hash"]
    return spec, report


@pytest.mark.parametrize("start", ["2026-03-06", "2026-03-09"])
def test_dated_roster_reconciles_to_quality_report(tmp_path, start):
    spec, report = historical(tmp_path, start)
    result = load_panel(tmp_path, spec, CLOCK)
    assert result.members["B1"] == [start == "2026-03-06", True]
    assert result.coverage["universe_coverage"] == "structurally_checked"
    assert not result.coverage["provider_verified"]
    assert result.coverage["quality_status"] == report["status"]
    if start == "2026-03-09":
        assert "pre_inclusion_observations" in result.coverage["quality_warnings"]


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("expected", True),
        ("observed", 1.0),
        ("missing", False),
        ("unexpected", True),
        ("ratio", True),
        ("ratio", 0.0),
    ],
)
def test_pinned_coverage_requires_consistent_counts_and_ratio(tmp_path, field, bad):
    spec, report = historical(tmp_path)
    report["structural_checks"]["coverage_by_date"][0][field] = bad
    spec["quality_report"] = write_file(tmp_path, "gate.json", json.dumps(report))
    with pytest.raises(ValueError, match="coverage_by_date"):
        load_panel(tmp_path, spec, CLOCK)


def test_quality_clock_distinguishes_repeated_fall_back_hour(tmp_path):
    from sig_quality import _declarations

    spec, report = historical(tmp_path)
    decl = report["declarations"]
    decl["period"] = {"start": "2026-11-01", "end": "2026-11-01"}
    decl["as_of_clock"]["decision_time"] = "01:30"
    grid = [{"session": "2026-11-01", "decision_at": "2026-11-01T01:30:00-04:00"}]
    _declarations(decl, spec, CLOCK, grid)
    grid[0]["decision_at"] = "2026-11-01T01:30:00-05:00"
    with pytest.raises(ValueError, match="decision_time"):
        _declarations(decl, spec, CLOCK, grid)


@pytest.mark.parametrize("field", ["membership", "observations", "sessions"])
def test_changed_data_cannot_reuse_previous_report(tmp_path, field):
    spec, _ = historical(tmp_path)
    name = spec[field]["path"]
    text = (tmp_path / name).read_text()
    spec[field] = write_file(tmp_path, name, text.replace("\n", "\r\n"))
    with pytest.raises(ValueError, match="digest mismatch"):
        load_panel(tmp_path, spec, CLOCK)


def test_overlapping_roster_rejected_before_report(tmp_path):
    spec, _ = historical(tmp_path)
    text = (tmp_path / "membership.csv").read_text(encoding="utf-8")
    spec["membership"] = write_file(tmp_path, "membership.csv", text + "A1,2026-03-09,,Z\n")
    with pytest.raises(ValueError, match="overlapping membership"):
        load_panel(tmp_path, spec, CLOCK)


def test_supplied_gate_pin_cannot_be_substituted(tmp_path):
    spec, _ = historical(tmp_path)
    spec["check_hash"] = "0" * 64
    with pytest.raises(ValueError, match="panel.check_hash"):
        load_panel(tmp_path, spec, CLOCK)


@pytest.mark.parametrize(
    ("path", "bad"),
    [
        ("checker_version", "99.0"),
        ("status", "INSUFFICIENT_DATA"),
        ("thresholds.min_coverage", 0.8),
        ("inputs.input_hash", "wrong"),
        ("gate_flags", ["survivorship_unchecked"]),
        ("blocking_reasons", ["late"]),
        ("structural_checks.checks_skipped", ["late_data"]),
        ("structural_checks.coverage_by_date", []),
        ("structural_checks.findings", [{"severity": "blocking"}]),
        ("declarations.period.end", "2026-03-10"),
        ("declarations.corporate_actions.price_adjustment", "split_adjusted"),
        ("declarations.as_of_clock.decision_time", "16:06"),
        ("declarations.as_of_clock.availability_column", None),
        ("declarations.universe.membership_kind", "fixed_basket"),
        ("declarations", None),
    ],
)
def test_invalid_quality_report(tmp_path, path, bad):
    spec, report = historical(tmp_path)
    target = report
    *keys, name = path.split(".")
    for key in keys:
        target = target[key]
    target[name] = bad
    spec["quality_report"] = write_file(tmp_path, "gate.json", json.dumps(report))
    with pytest.raises(ValueError, match="panel"):
        load_panel(tmp_path, spec, CLOCK)


@pytest.mark.parametrize("key", ["check_hash", "membership", "quality_report"])
def test_historical_universe_requires_evidence(tmp_path, key):
    spec = panel(tmp_path, scope="historical_universe")
    spec.update({"check_hash": "", "membership": {}, "quality_report": {}})
    del spec[key]
    with pytest.raises(ValueError, match=key):
        load_panel(tmp_path, spec, CLOCK)
