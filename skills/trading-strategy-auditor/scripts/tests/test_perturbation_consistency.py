"""Self-contradictory perturbation evidence is rejected, parser level and through the CLI."""

from datetime import date

import auditor_imports as imp
import evidence_builder as eb
import fixture_builder as fb
import pytest
import shadow_builder as sb

CTX = dict(eb.CTX)
CTX["period"] = {"start": date(2024, 1, 2), "end": date(2024, 12, 31)}


def parse(doc):
    return imp.parse_perturbation(doc, CTX)


def test_a_clean_document_still_parses():
    value, reason = parse(eb.perturbation_doc())
    assert reason is None and value["window"]["start"] == date(2024, 1, 2)


@pytest.mark.parametrize(
    "key,tol_key", [("max_abs_nav_rel_diff", "nav_rel"), ("max_abs_weight_diff", "weight_abs")]
)
def test_diff_above_own_tolerance_with_zero_counts_is_schema_invalid(key, tol_key):
    doc = eb.perturbation_doc()
    doc["result"][key] = doc["tolerance"][tol_key] * 10 + 1e-6
    value, reason = parse(doc)
    assert value is None and reason


def test_diff_equal_to_tolerance_is_allowed():
    doc = eb.perturbation_doc()
    doc["result"]["max_abs_nav_rel_diff"] = doc["tolerance"]["nav_rel"]
    assert parse(doc)[0] is not None


def test_nonzero_counts_may_carry_large_diffs():
    doc = eb.perturbation_doc()
    doc["result"].update(
        decisions_changed=2, first_changed_date="2024-03-04", max_abs_nav_rel_diff=0.5
    )
    assert parse(doc)[0] is not None


@pytest.mark.parametrize(
    "start,end",
    [("2023-01-02", "2023-06-14"), ("2025-02-03", "2025-03-14")],
)
def test_window_entirely_outside_the_claim_period_is_rejected(start, end):
    doc = eb.perturbation_doc(comparison_window={"start": start, "end": end})
    doc["cutoff_date"] = "2026-01-01"
    value, reason = parse(doc)
    assert value is None and reason


def test_window_overlapping_the_claim_period_is_accepted():
    doc = eb.perturbation_doc(comparison_window={"start": "2023-11-01", "end": "2024-02-14"})
    assert parse(doc)[0] is not None


def test_input_both_perturbed_and_untested_is_rejected():
    doc = eb.perturbation_doc(perturbed_inputs=["close_price"], untested_inputs=["close_price"])
    value, reason = parse(doc)
    assert value is None and reason


def _cli(tmp_path, doc):
    case = sb.shadow_case(tmp_path / "c")
    case.add_file("per", "perturbation_evidence", "per.json", eb.dumps(doc))
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    return report


def test_contradictory_evidence_is_quarantined_and_cannot_pass(tmp_path):
    doc = eb.perturbation_doc()
    doc["result"]["max_abs_nav_rel_diff"] = 0.2
    report = _cli(tmp_path, doc)
    art = next(a for a in report["artifacts"] if a["id"] == "per")
    assert art["status"] == "quarantined" and art["reasons"] == ["schema_invalid"]
    assert report["disposition"] != "SHADOW_REVIEW_CANDIDATE"


def test_overlap_of_perturbed_and_untested_is_quarantined_through_the_cli(tmp_path):
    report = _cli(tmp_path, eb.perturbation_doc(untested_inputs=["close_price"]))
    art = next(a for a in report["artifacts"] if a["id"] == "per")
    assert art["status"] == "quarantined"
