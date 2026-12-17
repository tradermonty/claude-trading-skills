"""Probes with no data source stay NOT_TESTED, and promotion via required_checks must block."""

import fixture_builder as fb
import pytest
import shadow_builder as sb

NO_SOURCE = (
    ("A2", "timestamp_trace"),
    ("A4", "price_availability"),
    ("A4", "capacity"),
    ("A4", "borrow"),
    ("A4", "financing"),
)


def _report(tmp_path, required):
    case = sb.shadow_case(tmp_path / "c", claim_over={"required_checks": required})
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    return report


def test_without_promotion_the_no_source_probes_never_block(tmp_path):
    report = _report(tmp_path, [])
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE"
    for check_id, pid in NO_SOURCE:
        assert fb.probe_of(report, check_id, pid)["class"] == "optional"


@pytest.mark.parametrize("check_id,pid", NO_SOURCE)
def test_promoted_probe_blocks_with_its_own_hold_blocker(tmp_path, check_id, pid):
    report = _report(tmp_path, [check_id])
    probe = fb.probe_of(report, check_id, pid)
    assert probe["class"] == "advancement" and probe["status"] == "NOT_TESTED"
    codes = fb.blocker_codes(report)
    assert f"{pid}_not_tested" in codes
    assert "disposition_fallback" not in codes
    assert report["disposition"] == "HOLD"
    floors = {b["code"]: b["floor"] for b in report["blocking_reasons"]}
    assert floors[f"{pid}_not_tested"] == "HOLD"


def test_all_promoted_at_once_still_has_no_fallback(tmp_path):
    report = _report(tmp_path, ["A2", "A4"])
    codes = fb.blocker_codes(report)
    for _, pid in NO_SOURCE:
        assert f"{pid}_not_tested" in codes
    assert "disposition_fallback" not in codes


def test_promoting_every_check_never_reaches_the_fallback(tmp_path):
    report = _report(tmp_path, [f"A{i}" for i in range(1, 11)])
    assert "disposition_fallback" not in fb.blocker_codes(report)
    assert report["disposition"] in ("HOLD", "INSUFFICIENT_EVIDENCE", "INVALID_BACKTEST")
