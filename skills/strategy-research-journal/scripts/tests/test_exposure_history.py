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


@pytest.mark.parametrize(
    "original, corrected, partial",
    [
        ("2014-01-01", "2020-01-01", True),
        ("2014-12-31", "2015-01-01T00:00:00Z", True),
        ("2014-12-31", None, True),
        ("2020-01-01", "2014-12-31", False),
    ],
)
def test_import_completeness_uses_corrected_run_date(tmp_path, original, corrected, partial):
    path = tmp_path / "log"
    clock = rf.make(path, jf.declarations())
    trial, run = jf.trial_and_run(1)
    run["occurred_at"] = original
    store.write_events(str(path), [trial, run], capture="retrospective_import", clock=clock)
    cutoff = rf.snap(path)["as_of"]
    fix = rf.corrected(run, "fix-date")
    fix["occurred_at"] = corrected
    rf.add(path, fix, capture="retrospective_import", clock=clock)
    assert not store.validate_journal(str(path))["rule_violations"]

    before = rf.snap(path, as_of=cutoff)
    after = rf.snap(path)
    assert rf.family(after)["seen_periods"] == rf.family(before)["seen_periods"]
    for report, date, incomplete in [(before, original, not partial), (after, corrected, partial)]:
        hyp = report["hypotheses"][0]
        counts = rf.family(report)["counts"]
        assert counts["history_completeness"] == ("partial" if incomplete else "complete")
        assert hyp["trials"][0]["runs"][0]["occurred_at"] == date
        expected = {"observed_lower_bound": 1, "total": "unknown"} if incomplete else 1
        assert counts["scored_trials"] == hyp["counts"]["scored_trials"] == expected
        assert counts["budget"]["remaining"] == (None if incomplete else 11)
        assert counts["budget"]["remaining_reason"] == (
            "history_incomplete" if incomplete else None
        )
        hits = [f for f in report["findings"] if f["code"] == "completeness_contradicted"]
        assert [f["entity_id"] for f in hits] == ([run["payload"]["run_id"]] if incomplete else [])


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

    # A later date correction does not import the same run in a new batch.
    fix = rf.corrected(runs[1], "fix-date")
    fix["occurred_at"] = "2020-01-01"
    rf.add(path, fix, capture="retrospective_import", clock=clock)
    assert rf.family(rf.snap(path))["counts"]["history_completeness"] == "complete"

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


def _redesign_ids(report):
    holdout = rf.family(report)["holdouts"][0]
    return [
        entity
        for finding in holdout["findings"]
        if finding["code"] == "holdout_used_for_redesign"
        for entity in finding["evidence_ids"]
    ]


@pytest.mark.parametrize("revision_id", ["r1", "r2"])
def test_objective_corrected_after_final_view_warns_only_from_correction(tmp_path, revision_id):
    path = tmp_path / "log"
    events = jf.declarations() + jf.trial_and_run(1) + [_revision(), rf.view_event()]
    rf.make(path, events)
    revision = next(e for e in events if e["event_id"] == "ev-" + revision_id)
    correction = rf.corrected(revision, "fix-objective")
    correction["payload"]["content"]["objective"]["primary_metric"] = "sortino"
    correction["occurred_at"] = "2026-07-31"
    rf.add(path, correction)
    assert not store.validate_journal(str(path))["rule_violations"]

    before = rf.snap(path, as_of="2026-07-31T23:59:59Z")
    after = rf.snap(path)
    assert _redesign_ids(before) == []
    assert _redesign_ids(after) == [revision_id]
    assert rf.family(after)["seen_periods"] == rf.family(before)["seen_periods"]
    holdout = rf.family(after)["holdouts"][0]
    assert holdout["freshness"] == "used"
    assert holdout["access_count_journal"] == 1


def test_objective_corrected_before_view_and_reason_edited_after_is_not_redesign(tmp_path):
    path = tmp_path / "log"
    rev = _revision()
    rf.make(path, jf.declarations() + jf.trial_and_run(1) + [rev])
    change = rf.corrected(rev, "fix-objective")
    change["payload"]["content"]["objective"]["primary_metric"] = "sortino"
    rf.add(path, change)
    rf.add(path, rf.view_event())
    assert _redesign_ids(rf.snap(path)) == []
    note = rf.corrected(change, "fix-reason")
    note["payload"]["change"]["reason"] += "."
    rf.add(path, note)
    assert _redesign_ids(rf.snap(path)) == []


def test_corrected_view_does_not_backdate_a_newly_overlapping_period(tmp_path):
    path = tmp_path / "log"
    view = rf.view_event(period={"start": "2024-01-01", "end": "2024-06-30"})
    del view["payload"]["holdout_id"]
    rf.make(path, jf.declarations() + jf.trial_and_run(1) + [view, _revision()])
    correction = rf.corrected(view, "fix-view")
    correction["payload"]["period"] = {"start": "2022-01-01", "end": "2022-06-30"}
    rf.add(path, correction)
    report = rf.snap(path)
    assert _redesign_ids(report) == []
    assert rf.family(report)["seen_periods"]["periods"] == [
        {"start": "2015-01-01", "end": "2022-06-30"},
        {"start": "2024-01-01", "end": "2024-06-30"},
    ]
