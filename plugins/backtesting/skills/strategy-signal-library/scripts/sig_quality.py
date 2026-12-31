"""Verify the pinned research_panel_check v1 gate for historical universes."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from sig_common import canonical_hash, require

_FIELD = "panel.quality_report"


def _hashes(report, spec):
    inputs = report["inputs"]
    files = inputs["files"]
    for name, role in (
        ("observations", "observations_file"),
        ("sessions", "calendar_file"),
        ("membership", "membership_file"),
    ):
        require(
            files[role]["sha256"] == spec[name]["sha256"], f"{_FIELD}: panel.{name} digest mismatch"
        )
    # The manifest and security master are checked upstream. Only their hashes
    # enter the identity here. Never follow a path supplied inside the report.
    hashes = [inputs["manifest"]["sha256"], files["security_master_file"]["sha256"]]
    require(all(re.fullmatch(r"[a-f0-9]{64}", h) for h in hashes), f"{_FIELD}: invalid digest")
    hashes.extend(spec[k]["sha256"] for k in ("observations", "sessions", "membership"))
    combined = hashlib.sha256("\n".join(sorted(hashes)).encode("ascii")).hexdigest()
    require(inputs["input_hash"] == combined, f"{_FIELD}.inputs.input_hash: mismatch")
    thresholds = report["thresholds"]
    require(
        isinstance(thresholds, dict)
        and thresholds
        and all(type(x) in (int, float) for x in thresholds.values()),
        f"{_FIELD}.thresholds: expected numeric settings",
    )
    identity = {
        "checker_version": report["checker_version"],
        "gate_flags": report["gate_flags"],
        "input_hash": combined,
        "report_schema": report["schema"],
        "report_schema_version": report["schema_version"],
        "thresholds": {k: str(v) for k, v in thresholds.items()},
    }
    require(
        spec["check_hash"] == report["check_hash"] == canonical_hash(identity),
        "panel.check_hash: evidence identity mismatch",
    )


def _declarations(decl, spec, clock, grid):
    gate = decl["as_of_clock"]
    require(
        decl["contract"] == "research_panel"
        and decl["schema_version"] == "1.0"
        and decl["universe"].get("membership_kind", "point_in_time") == "point_in_time"
        and decl["corporate_actions"]["price_adjustment"] == spec["price_basis"]
        and decl["period"]["start"] == grid[0]["session"]
        and decl["period"]["end"] == grid[-1]["session"],
        f"{_FIELD}.declarations: require matching period, basis and dated membership",
    )
    zone = ZoneInfo(clock["timezone"])
    require(
        gate["availability_column"] == "available_at"
        and gate["decision_rule"] == "same_day_close"
        and gate["observation_time"] == "close"
        and gate["timezone"] == clock["timezone"],
        f"{_FIELD}.declarations.as_of_clock: incompatible decision clock",
    )
    for item in grid:
        when = datetime.fromisoformat(item["decision_at"].replace("Z", "+00:00")).astimezone(zone)
        # The checker resolves HH:MM to the first occurrence of a repeated hour.
        require(
            when.strftime("%H:%M") == gate["decision_time"]
            and when.fold == 0
            and when.second == when.microsecond == 0,
            f"{_FIELD}.declarations.as_of_clock.decision_time: grid mismatch",
        )


def _coverage(table, grid, bars, members):
    """A dated roster must reproduce the checker's effective universe each day."""
    field = f"{_FIELD}.structural_checks.coverage_by_date"
    require(isinstance(table, list) and len(table) == len(grid), f"{field}: incomplete grid")
    for i, row in enumerate(table):
        expected = {sid for sid in members if members[sid][i]}
        observed = {sid for sid in bars if bars[sid][i] is not None}
        matched = len(expected & observed)
        counts = {
            "expected": len(expected),
            "observed": matched,
            "missing": len(expected) - matched,
            "unexpected": len(observed) - matched,
        }
        require(
            expected
            and grid[i]["session"] == row["date"]
            and all(type(row[k]) is int and row[k] == v for k, v in counts.items())
            and type(row["ratio"]) in (int, float)
            and row["ratio"] == round(matched / len(expected), 6),
            f"{field}[{i}]: membership or observation mismatch",
        )


def check_quality(report, spec, clock, grid, bars, members):
    try:
        checks = report["structural_checks"]
        findings = checks["findings"]
        require(
            report["schema"] == "research_panel_check"
            and report["schema_version"] == "1.0"
            and report["checker_version"] == "1.2.0"
            and report["generated_by"]["tool"] == "check_research_panel.py"
            and report["generated_by"]["contract"] == "research_panel"
            and report["generated_by"]["contract_version"] == "1.0"
            and report["status"] in ("PASS", "WARN")
            and report["gate_flags"] == report["blocking_reasons"] == checks["checks_skipped"] == []
            and checks["summary"]["late_check_not_evaluable_rows"] == 0
            and isinstance(findings, list)
            and all(f["severity"] in ("warning", "info") for f in findings),
            f"{_FIELD}: require an unblocked, complete research_panel_check 1.0",
        )
        _hashes(report, spec)
        _declarations(report["declarations"], spec, clock, grid)
        _coverage(checks["coverage_by_date"], grid, bars, members)
        warnings = sorted({f["code"] for f in findings if f["severity"] == "warning"})
        require(
            all(re.fullmatch(r"[a-z_0-9]+", code) for code in warnings)
            and report["status"] == ("WARN" if warnings else "PASS"),
            f"{_FIELD}: inconsistent findings",
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"{_FIELD}: malformed research_panel_check report") from exc
    return {
        "universe_coverage": "structurally_checked",
        "quality_status": report["status"],
        "check_hash": report["check_hash"],
        "quality_report_sha256": spec["quality_report"]["sha256"],
        "quality_warnings": warnings,
    }
