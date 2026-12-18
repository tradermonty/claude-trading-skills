"""Historical result exposure, import completeness and validation access regressions."""

import journal_fixtures as jf
import journal_store as store
import journal_views as views
import pytest
import test_review_fixes as rf


def _revision():
    rev = next(e for e in jf.ten_variant() if e["event_id"] == "ev-r2")
    rev["payload"]["change"].update(
        reason="Change the objective after the first run",
        triggering_event_ids=["ev-run-1"],
        affected_trial_ids=["t01"],
    )
    return rev


def _failed(run):
    run["payload"]["status"] = "failed_pre_score"
    del run["payload"]["metrics"], run["payload"]["sharpe"]
    return run


@pytest.mark.parametrize("action", ["retract", "downgrade", "move_trial"])
def test_result_exposure_survives_changes_to_effective_counts(tmp_path, action):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    rf.make(
        path, jf.declarations() + rf.second_family_hypothesis_events() + [trial, run, _revision()]
    )
    if action == "retract":
        event = jf.ev(
            "event_retracted", {}, "fix", supersedes="ev-run-1", correction_reason="bad run"
        )
    elif action == "downgrade":
        event = _failed(rf.corrected(run, "fix"))
    else:
        event = rf.corrected(trial, "fix")
        event["payload"]["revision_id"] = "r-b"
    rf.add(path, event)
    assert not store.validate_journal(str(path))["rule_violations"]
    report = rf.snap(path, family=jf.FAMILY)
    assert rf.family(report)["counts"]["scored_trials"] == 0
    rev = report["hypotheses"][0]["revisions"][-1]
    assert rev["predeclaration"] == "after_results"
    assert rev["diff_from_parent"]["after_results_seen"] == "yes"
    diff = views.build_diff(store.read_journal(str(path)), "r1", "r2")
    assert diff["from"]["predeclaration"] == "before_results"
    assert diff["to"]["predeclaration"] == "after_results"


def test_first_score_recorded_by_correction_does_not_backdate_exposure(tmp_path):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    scored = rf.corrected(run, "fix")
    rev = _revision()
    rev["payload"]["change"]["reason"] = "Change the objective after a failed attempt"
    rf.make(path, jf.declarations() + [trial, _failed(run), rev], clock=jf.FakeClock(step=0))
    rf.add(path, scored, clock=jf.FakeClock(step=0))
    report = rf.snap(path)
    assert rf.family(report)["counts"]["scored_trials"] == 1
    assert report["hypotheses"][0]["revisions"][-1]["predeclaration"] == "before_results"


@pytest.mark.parametrize("scope_first", [True, False])
def test_dated_import_covers_its_own_runs_but_not_later_imports(tmp_path, scope_first):
    path = tmp_path / "log"
    declarations = jf.declarations()
    scope = declarations.pop(1)
    clock = jf.FakeClock(step=0)
    rf.make(path, declarations, clock=clock)
    runs = jf.trial_and_run(1)
    batch = [scope] + runs if scope_first else runs + [scope]
    store.write_events(str(path), batch, capture="retrospective_import", clock=clock)
    counts = rf.family(rf.snap(path))["counts"]
    assert counts["history_completeness"] == "complete"
    assert counts["scored_trials"] == 1
    assert counts["budget"]["remaining"] == 11

    store.write_events(str(path), jf.trial_and_run(2), capture="retrospective_import", clock=clock)
    report = rf.snap(path)
    assert rf.family(report)["counts"]["history_completeness"] == "partial"
    assert [
        f["entity_id"] for f in report["findings"] if f["code"] == "completeness_contradicted"
    ] == ["BT-2026.05:r2"]


def test_later_complete_declaration_covers_a_previous_dated_import(tmp_path):
    path = tmp_path / "log"
    declarations = jf.declarations()
    scope = declarations.pop(1)
    clock = jf.FakeClock(step=0)
    rf.make(path, declarations, clock=clock)
    store.write_events(str(path), jf.trial_and_run(1), capture="retrospective_import", clock=clock)
    rf.add(path, scope, clock=clock)
    assert rf.family(rf.snap(path))["counts"]["history_completeness"] == "complete"


@pytest.mark.parametrize("initial_role, accesses", [("validation", 0), ("holdout", 1)])
@pytest.mark.parametrize("explicit", [True, False])
def test_view_uses_original_role_and_always_marks_the_period_seen(
    tmp_path, initial_role, accesses, explicit
):
    path = tmp_path / "log"
    declarations = jf.declarations()
    ho = declarations[3]
    ho["payload"]["role"] = initial_role
    view = rf.view_event()
    if explicit:
        view["payload"]["period"] = {"start": "2023-01-01", "end": "2023-06-30"}
    rf.make(path, declarations + [view])
    before = rf.family(rf.snap(path))["holdouts"][0]
    assert before["access_count_journal"] == accesses
    assert before["freshness"] == "used"

    correction = rf.corrected(ho, "new-role")
    new_role = "validation" if initial_role == "holdout" else "holdout"
    correction["payload"]["role"] = new_role
    rf.add(path, correction)
    after = rf.family(rf.snap(path))["holdouts"][0]
    assert after["role"] == new_role
    assert after["access_count_journal"] == accesses
    assert after["freshness"] == "used"

    second = rf.view_event(view_id="v2")
    second["event_id"] = "ev-view-v2"
    rf.add(path, second)
    assert rf.family(rf.snap(path))["holdouts"][0]["access_count_journal"] == 1
