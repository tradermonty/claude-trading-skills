"""Every replay branch end to end through the CLI, plus a JSON-native guard on all reports."""

import datetime as dt
import json

import evidence_builder as eb
import fixture_builder as fb
import pytest
import shadow_builder as sb


def _walk(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert isinstance(k, str), (path, k)
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, obj


def assert_json_native(report):
    for path, value in _walk(report):
        assert value is None or type(value) in (str, int, float, bool), (path, type(value))
        assert not isinstance(value, (dt.date, dt.datetime)), path


def replay_case(tmp_path, kind, tail_factor, honest_claim=True):
    """A full-audit SHADOW case whose replayed series drifts by `tail_factor` after day 120."""
    case = sb.shadow_case(tmp_path / "c", full=True)
    dates, rs, _, _ = sb.make_returns(3, 0.0006)
    navs = sb._nav(rs)
    drifted = [n if i < 120 else n * tail_factor for i, n in enumerate(navs)]
    case.add_series("replayed", "replayed_strategy", dates, drifted)
    doc = eb.replay_doc(replay_kind=kind)
    case.add_file("rep", "replay_evidence", "rep.json", eb.dumps(doc))
    if honest_claim:
        # First pass: read the auditor's own recomputation, then let the producer claim it.
        _, first, _ = fb.run_cli(case.write(), tmp_path / "pass1")
        seen = fb.probe_of(first, "A1", "replay_divergence")["observed"][0]
        doc["producer_claimed_result"] = {
            "first_divergence_date": seen["first_divergence_date"],
            "max_abs_nav_rel_diff": seen["max_nav_rel_diff"],
        }
        case.add_file("rep", "replay_evidence", "rep.json", eb.dumps(doc))
    return case


def run(case, tmp_path):
    code, report, out = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0 and report is not None
    assert_json_native(report)
    return report


def codes(report):
    return fb.blocker_codes(report)


def test_same_code_divergence_is_invalid_backtest(tmp_path):
    report = run(replay_case(tmp_path, "same_code_replay", 1.01), tmp_path)
    probe = fb.probe_of(report, "A1", "replay_divergence")
    assert probe["status"] == "FAIL" and probe["evidence_origin"] == "replayed"
    assert isinstance(probe["observed"][0]["first_divergence_date"], str)
    assert report["disposition"] == "INVALID_BACKTEST"
    assert "replay_divergence_same_code" in codes(report)


def test_independent_small_difference_holds(tmp_path):
    report = run(replay_case(tmp_path, "independent_implementation", 1.003), tmp_path)
    probe = fb.probe_of(report, "A1", "replay_divergence")
    assert "replay_claim_mismatch" not in codes(report)
    assert probe["status"] == "WARN"
    assert "independent_replay_differs" in codes(report)
    assert report["disposition"] == "HOLD"


def test_independent_difference_beyond_materiality_is_insufficient(tmp_path):
    report = run(replay_case(tmp_path, "independent_implementation", 1.3), tmp_path)
    probe = fb.probe_of(report, "A1", "replay_divergence")
    assert probe["status"] == "FAIL"
    assert "independent_replay_disagrees" in codes(report)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert isinstance(probe["observed"][0]["first_divergence_date"], str)


def test_full_audit_with_an_agreeing_independent_replay(tmp_path):
    report = run(replay_case(tmp_path, "independent_implementation", 1.0), tmp_path)
    assert report["achieved_mode"] == "full_audit"
    assert fb.probe_of(report, "A1", "replay_divergence")["status"] == "PASS"
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE"


def test_full_audit_with_a_diverging_independent_replay_is_not_shadow(tmp_path):
    report = run(replay_case(tmp_path, "independent_implementation", 1.3), tmp_path)
    assert report["disposition"] != "SHADOW_REVIEW_CANDIDATE"


@pytest.mark.parametrize(
    "build",
    [
        lambda p: sb.shadow_case(p / "c"),
        lambda p: sb.shadow_case(p / "c", full=True),
        lambda p: sb.timing_case(p / "c"),
        lambda p: replay_case(p, "same_code_replay", 1.01),
        lambda p: replay_case(p, "independent_implementation", 1.003),
    ],
)
def test_every_observed_value_is_json_native(tmp_path, build):
    report = run(build(tmp_path), tmp_path)
    json.dumps(report, allow_nan=False)


def test_dishonest_producer_claim_is_a_mismatch_blocker(tmp_path):
    case = replay_case(tmp_path, "independent_implementation", 1.003, honest_claim=False)
    report = run(case, tmp_path)
    assert "replay_claim_mismatch" in codes(report)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
