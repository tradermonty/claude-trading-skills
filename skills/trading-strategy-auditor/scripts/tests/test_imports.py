"""JSON evidence imports (plan 6.1-6.4): valid shapes and the untrusted-input matrix."""

import math
from datetime import date

import auditor_imports as imp
import evidence_builder as eb
import pytest
from auditor_series import Calendar

CTX = dict(eb.CTX)

BUILDERS = {
    "ledger": (eb.ledger_doc, imp.parse_trial_ledger),
    "perturbation": (eb.perturbation_doc, imp.parse_perturbation),
    "replay": (eb.replay_doc, imp.parse_replay),
    "sensitivity": (eb.sensitivity_doc, imp.parse_sensitivity),
}

BAD_VALUES = [
    None,
    [],
    {},
    5,
    -1,
    True,
    False,
    "",
    "not-allowed",
    ["x"],
    {"a": 1},
    float("inf"),
    float("nan"),
    10**400,
    -(10**400),
]


@pytest.mark.parametrize("name", sorted(BUILDERS))
def test_valid_document_is_accepted(name):
    build, parse = BUILDERS[name]
    value, reason = parse(build(), CTX)
    assert reason is None and value is not None


@pytest.mark.parametrize("name", sorted(BUILDERS))
def test_non_object_documents_are_rejected(name):
    _, parse = BUILDERS[name]
    for doc in (None, [], "text", 5, True, [{"schema": "x"}]):
        value, reason = parse(doc, CTX)
        assert value is None and isinstance(reason, str)


def _cases():
    for name, (build, _parse) in sorted(BUILDERS.items()):
        for key in sorted(build()):
            yield name, key


@pytest.mark.parametrize("name,key", list(_cases()))
def test_every_top_level_field_survives_every_wrong_type(name, key):
    """Never raises; a replaced or removed required field is rejected, not accepted."""
    build, parse = BUILDERS[name]
    for bad in BAD_VALUES:
        doc = build()
        doc[key] = bad
        value, reason = parse(doc, CTX)
        assert (value is None) == (reason is not None)
    doc = build()
    del doc[key]
    value, reason = parse(doc, CTX)
    assert (value is None) == (reason is not None)


HEADER_KEYS = ("schema", "schema_version", "run_id", "strategy_version")


@pytest.mark.parametrize("name", sorted(BUILDERS))
@pytest.mark.parametrize("key", HEADER_KEYS)
def test_header_fields_are_required_and_bound_to_the_manifest(name, key):
    build, parse = BUILDERS[name]
    for bad in (None, [], {}, 5, True, "other"):
        doc = build()
        doc[key] = bad
        assert parse(doc, CTX)[0] is None
    doc = build()
    del doc[key]
    assert parse(doc, CTX)[0] is None


def test_enum_fields_reject_non_strings_before_the_allowlist():
    for bad in ([], {}, 5, True, None, ["complete"], {"complete": 1}):
        assert imp.parse_trial_ledger(eb.ledger_doc(history_completeness=bad), CTX)[0] is None
        assert imp.parse_trial_ledger(eb.ledger_doc(sharpe_unit=bad), CTX)[0] is None
        assert imp.parse_perturbation(eb.perturbation_doc(perturbation_method=bad), CTX)[0] is None
        assert imp.parse_replay(eb.replay_doc(replay_kind=bad), CTX)[0] is None


def test_numbers_reject_bool_nan_inf_and_huge_ints():
    for bad in (True, False, float("nan"), float("inf"), 10**400, "0.1", None):
        doc = eb.sensitivity_doc()
        doc["base_improvement"] = bad
        assert imp.parse_sensitivity(doc, CTX)[0] is None
        doc = eb.sensitivity_doc()
        doc["variants"][0]["improvement"] = bad
        assert imp.parse_sensitivity(doc, CTX)[0] is None
        trial = eb.ledger_doc()
        trial["trials"][0]["sharpe"] = bad
        value, _ = imp.parse_trial_ledger(trial, CTX)
        assert (bad is None) == (value is not None)


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


def test_ledger_needs_exactly_one_selected_trial():
    doc = eb.ledger_doc()
    for t in doc["trials"]:
        t["selected"] = False
    assert imp.parse_trial_ledger(doc, CTX)[0] is None
    doc = eb.ledger_doc()
    for t in doc["trials"]:
        t["selected"] = True
    assert imp.parse_trial_ledger(doc, CTX)[0] is None


def test_ledger_annualized_needs_periods_per_year():
    assert imp.parse_trial_ledger(eb.ledger_doc(sharpe_unit="annualized"), CTX)[0] is None
    ok = eb.ledger_doc(sharpe_unit="annualized", periods_per_year=252)
    assert imp.parse_trial_ledger(ok, CTX)[0]["periods_per_year"] == 252


def test_ledger_effective_trials_need_a_method():
    assert imp.parse_trial_ledger(eb.ledger_doc(effective_trials=3), CTX)[0] is None
    ok = eb.ledger_doc(effective_trials=3, effective_trials_method="clustering")
    assert imp.parse_trial_ledger(ok, CTX)[0]["effective_trials"] == 3


def test_ledger_never_echoes_params():
    value, _ = imp.parse_trial_ledger(eb.ledger_doc(), CTX)
    assert "params" not in repr(value) and "lookback" not in repr(value)


def test_ledger_too_many_trials_rejected():
    doc = eb.ledger_doc()
    doc["trials"] = doc["trials"] * 1000
    assert imp.parse_trial_ledger(doc, CTX)[0] is None


# ---------------------------------------------------------------------------
# Perturbation
# ---------------------------------------------------------------------------


def test_perturbation_counts_zero_iff_no_first_changed_date():
    doc = eb.perturbation_doc()
    doc["result"]["first_changed_date"] = "2024-03-04"
    assert imp.parse_perturbation(doc, CTX)[0] is None
    doc = eb.perturbation_doc()
    doc["result"]["decisions_changed"] = 2
    assert imp.parse_perturbation(doc, CTX)[0] is None
    doc["result"]["first_changed_date"] = "2024-03-04"
    value, _ = imp.parse_perturbation(doc, CTX)
    assert value["result"]["counts"]["decisions_changed"] == 2


def test_perturbation_lag_must_equal_the_declared_clock():
    assert imp.parse_perturbation(eb.perturbation_doc(execution_lag_sessions=0), CTX)[0] is None
    assert imp.parse_perturbation(eb.perturbation_doc(execution_lag_sessions=2), CTX)[0] is None


def test_perturbation_window_must_end_before_cutoff_minus_lag_sessions():
    cal = Calendar("weekdays")
    ctx = dict(CTX, calendar=cal)
    # cutoff Monday 2024-07-01, lag 1: the window must end before Friday 2024-06-28.
    ok = eb.perturbation_doc(comparison_window={"start": "2024-01-02", "end": "2024-06-27"})
    assert imp.parse_perturbation(ok, ctx)[0] is not None
    late = eb.perturbation_doc(comparison_window={"start": "2024-01-02", "end": "2024-06-28"})
    assert imp.parse_perturbation(late, ctx)[0] is None
    end_at_cutoff = eb.perturbation_doc(
        comparison_window={"start": "2024-01-02", "end": "2024-07-01"}
    )
    assert imp.parse_perturbation(end_at_cutoff, ctx)[0] is None


def test_perturbation_without_a_calendar_falls_back_to_end_before_cutoff():
    ok = eb.perturbation_doc(comparison_window={"start": "2024-01-02", "end": "2024-06-30"})
    value, _ = imp.parse_perturbation(ok, CTX)
    assert value is not None and value["calendar_checked"] is False


def test_perturbation_negative_or_bool_tolerance_rejected():
    for bad in (-1.0, True, "x", None):
        doc = eb.perturbation_doc()
        doc["tolerance"]["nav_rel"] = bad
        assert imp.parse_perturbation(doc, CTX)[0] is None


def test_perturbation_empty_inputs_rejected_but_empty_untested_allowed():
    assert imp.parse_perturbation(eb.perturbation_doc(perturbed_inputs=[]), CTX)[0] is None
    assert imp.parse_perturbation(eb.perturbation_doc(untested_inputs=[]), CTX)[0] is not None


# ---------------------------------------------------------------------------
# Replay and sensitivity
# ---------------------------------------------------------------------------


def test_replay_code_ref_null_is_allowed_and_bad_ref_is_not():
    assert imp.parse_replay(eb.replay_doc(code_ref=None), CTX)[0] is not None
    assert imp.parse_replay(eb.replay_doc(code_ref={"repo": 5, "commit": "abc"}), CTX)[0] is None


def test_sensitivity_must_match_the_claim_metric_and_comparator():
    assert imp.parse_sensitivity(eb.sensitivity_doc(primary_metric="sharpe"), CTX)[0] is None
    assert imp.parse_sensitivity(eb.sensitivity_doc(comparator_series_id="x"), CTX)[0] is None


def test_sensitivity_needs_at_least_one_variant():
    assert imp.parse_sensitivity(eb.sensitivity_doc(variants=[]), CTX)[0] is None


def test_sensitivity_variant_kind_is_an_allowlist():
    doc = eb.sensitivity_doc()
    doc["variants"][0]["kind"] = "made_up"
    assert imp.parse_sensitivity(doc, CTX)[0] is None


def test_is_num_helper_semantics():
    assert imp.is_num(1) and imp.is_num(0.5) and not imp.is_num(True)
    assert not imp.is_num(math.inf) and not imp.is_num(10**400) and not imp.is_num("1")
    assert imp.is_int(0) and not imp.is_int(True) and not imp.is_int(-1) and not imp.is_int(1.0)
    assert isinstance(date(2024, 1, 1), date)
