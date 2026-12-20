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


@pytest.mark.parametrize(
    ("initial_date", "corrected_date", "before_state", "after_state"),
    [
        ("2014-01-01", "2020-01-01", "complete", "partial"),
        ("2020-01-01", "2014-01-01", "partial", "complete"),
    ],
)
def test_corrected_run_date_across_cutoff_updates_completeness(
    tmp_path, initial_date, corrected_date, before_state, after_state
):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    run["occurred_at"] = initial_date
    clock = jf.FakeClock("2026-06-01T09:00:00Z", step=0)
    rf.make(path, jf.declarations(), clock=clock)
    store.write_events(str(path), [trial, run], capture="retrospective_import", clock=clock)
    before = rf.family(rf.snap(path))["counts"]
    assert before["history_completeness"] == before_state
    if before_state == "complete":
        assert before["budget"]["remaining"] == 11
    else:
        assert before["budget"]["remaining"] is None

    fix = rf.corrected(run, "fix-run-date")
    fix["occurred_at"] = corrected_date
    store.write_events(
        str(path),
        [fix],
        capture="retrospective_import",
        clock=jf.FakeClock("2026-06-02T09:00:00Z", step=0),
    )

    prior = rf.snap(path, as_of="2026-06-01T09:00:00Z")
    assert rf.family(prior)["counts"]["history_completeness"] == before_state
    corrected = rf.snap(path)
    after = rf.family(corrected)["counts"]
    assert after["history_completeness"] == after_state
    run_view = corrected["hypotheses"][0]["trials"][0]["runs"][0]
    assert run_view["occurred_at"] == corrected_date
    contradicted = [f for f in corrected["findings"] if f["code"] == "completeness_contradicted"]
    if after_state == "partial":
        assert after["scored_trials"] == {"observed_lower_bound": 1, "total": "unknown"}
        assert after["budget"]["remaining"] is None
        assert after["budget"]["remaining_reason"] == "history_incomplete"
        assert [f["entity_id"] for f in contradicted] == ["BT-2026.05:r1"]
    else:
        assert after["budget"]["remaining"] == 11
        assert contradicted == []


def test_post_view_objective_correction_warns_redesign(tmp_path):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    revision = _revision()
    view = rf.view_event()
    rf.make(path, jf.declarations() + [trial, run, revision, view])
    assert [f for f in rf.snap(path)["findings"] if f["code"] == "holdout_used_for_redesign"] == []

    fix = rf.corrected(revision, "fix-r2-objective")
    fix["payload"]["content"]["objective"]["primary_metric"] = "sortino"
    fix["occurred_at"] = "2026-07-31"
    rf.add(path, fix)
    assert not store.validate_journal(str(path))["rule_violations"]
    corrected = rf.snap(path)
    redesign = [f for f in corrected["findings"] if f["code"] == "holdout_used_for_redesign"]
    assert [(f["entity_id"], f["family_id"]) for f in redesign] == [("ho-2022", jf.FAMILY)]
    prior = rf.snap(path, as_of="2026-06-01T09:00:00Z")
    assert [f for f in prior["findings"] if f["code"] == "holdout_used_for_redesign"] == []


def test_objective_correction_before_the_view_does_not_warn_redesign(tmp_path):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    revision = _revision()
    clock = jf.FakeClock("2026-06-01T09:00:00Z", step=60)
    rf.make(path, jf.declarations() + [trial, run, revision], clock=clock)
    fix = rf.corrected(revision, "fix-r2-before-view")
    fix["payload"]["content"]["objective"]["primary_metric"] = "sortino"
    rf.add(path, fix, clock=clock)
    rf.add(path, rf.view_event(), clock=clock)
    snapshot = rf.snap(path)
    assert [f for f in snapshot["findings"] if f["code"] == "holdout_used_for_redesign"] == []


@pytest.mark.parametrize("capture", ["retrospective_import", "contemporaneous"])
def test_non_date_correction_keeps_the_original_run_date(tmp_path, capture):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    run["occurred_at"] = "2014-01-01"
    clock = jf.FakeClock("2026-06-01T09:00:00Z", step=0)
    rf.make(path, jf.declarations(), clock=clock)
    store.write_events(str(path), [trial, run], capture="retrospective_import", clock=clock)

    fix = rf.corrected(run, "fix-run-ticket")
    fix["payload"]["ticket_id"] = "TKT-990"
    fix.pop("occurred_at")
    store.write_events(
        str(path),
        [fix],
        capture=capture,
        clock=jf.FakeClock("2026-06-02T09:00:00Z", step=0),
    )

    corrected = rf.snap(path)
    counts = rf.family(corrected)["counts"]
    assert counts["history_completeness"] == "complete"
    assert counts["budget"]["remaining"] == 11
    run_view = corrected["hypotheses"][0]["trials"][0]["runs"][0]
    assert run_view["occurred_at"] == "2014-01-01"
    assert [f for f in corrected["findings"] if f["code"] == "completeness_contradicted"] == []


def test_contemporaneous_correction_can_restate_the_run_date(tmp_path):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    run["occurred_at"] = "2014-01-01"
    clock = jf.FakeClock("2026-06-01T09:00:00Z", step=0)
    rf.make(path, jf.declarations(), clock=clock)
    store.write_events(str(path), [trial, run], capture="retrospective_import", clock=clock)

    fix = rf.corrected(run, "fix-run-date")
    fix["occurred_at"] = "2020-01-01"
    store.write_events(
        str(path),
        [fix],
        capture="contemporaneous",
        clock=jf.FakeClock("2026-06-02T09:00:00Z", step=0),
    )

    corrected = rf.snap(path)
    counts = rf.family(corrected)["counts"]
    assert counts["history_completeness"] == "partial"
    assert counts["budget"]["remaining"] is None
    run_view = corrected["hypotheses"][0]["trials"][0]["runs"][0]
    assert run_view["occurred_at"] == "2020-01-01"
    assert [
        f["entity_id"] for f in corrected["findings"] if f["code"] == "completeness_contradicted"
    ] == ["BT-2026.05:r1"]
