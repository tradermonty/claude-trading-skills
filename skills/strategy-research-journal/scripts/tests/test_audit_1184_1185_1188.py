"""Regression tests for the 2026-12-20 audit fixes (#1184, #1185, #1188)."""

import json
import subprocess
import sys
from pathlib import Path

import journal_counts as counts
import journal_fixtures as jf
import journal_io as io
import journal_model as model
import journal_state as state_mod
import journal_store as store
import pytest
import test_review_fixes as rf
from journal_io import StoreError

SCRIPTS = Path(__file__).resolve().parents[1]


def _copy(event):
    return json.loads(json.dumps(event))


def _partial_scope(event_id="ev-scope-1", covers_since="2020-01-01"):
    scope = _copy(next(e for e in jf.declarations() if e["type"] == "history_scope_declared"))
    scope["event_id"] = event_id
    scope["payload"].update(
        trials_completeness="partial",
        holdout_access_completeness="partial",
        covers_since=covers_since,
    )
    return scope


def _declarations_with(scope):
    decl = jf.declarations()
    decl[1] = scope
    return decl


# ---------------------------------------------------------------------------
# #1184: the latest effective record is ranked by where its deciding value was last set
# ---------------------------------------------------------------------------


def test_corrected_scope_wins_over_a_later_declared_scope(tmp_path):
    path = tmp_path / "log"
    scope1 = _partial_scope("ev-scope-1", "2020-01-01")
    scope2 = _partial_scope("ev-scope-2", "2021-01-01")
    clock = jf.FakeClock(step=0)
    rf.make(path, _declarations_with(scope1) + [scope2], clock=clock)
    fix = rf.corrected(scope1, "ev-scope-fix")
    fix["payload"].update(
        trials_completeness="complete",
        holdout_access_completeness="complete",
        covers_since="2019-01-01",
    )
    rf.add(path, fix, clock=clock)

    fam = rf.family(rf.snap(path))
    assert fam["completeness"] == {
        "trials": "complete",
        "holdout_access": "complete",
        "covers_since": "2019-01-01",
        "declared": True,
        "effective": "complete",
    }
    scope = counts.family_scope(store.fold(store.read_journal(str(path)).events), jf.FAMILY)
    assert scope["event_id"] == "ev-scope-fix"
    assert scope["seq"] == 9


def test_corrected_estimate_wins_over_a_later_declared_estimate(tmp_path):
    path = tmp_path / "log"
    est1 = jf.ev(
        "effective_trials_estimated",
        {"estimate_id": "est1", "family_id": jf.FAMILY, "value": 3, "method": "method-x"},
        "ev-est-1",
    )
    est2 = jf.ev(
        "effective_trials_estimated",
        {"estimate_id": "est2", "family_id": jf.FAMILY, "value": 5, "method": "method-y"},
        "ev-est-2",
    )
    clock = jf.FakeClock(step=0)
    rf.make(path, jf.declarations() + [est1, est2], clock=clock)
    fix = rf.corrected(est1, "ev-est-fix")
    fix["payload"]["value"] = 9
    rf.add(path, fix, clock=clock)

    estimate = rf.family(rf.snap(path))["counts"]["effective_trials_estimate"]
    assert estimate["value"] == 9 and estimate["method"] == "method-x"


def _child_revision(budget):
    return jf.ev(
        "revision_declared",
        {
            "revision_id": "r2",
            "hypothesis_id": jf.HYP,
            "parent_revision_id": "r1",
            "content": jf.content(budget=budget),
            "change": {
                "reason": "Tighten the search budget",
                "triggering_event_ids": [],
                "trigger_note": "Budget review",
                "affected_trial_ids": [],
                "declared_kinds": ["search"],
            },
        },
        "ev-r2",
    )


def test_corrected_revision_budget_wins_over_a_later_revision(tmp_path):
    path = tmp_path / "log"
    decl = jf.declarations()
    r1 = _copy(next(e for e in decl if e["event_id"] == "ev-r1"))
    clock = jf.FakeClock(step=0)
    rf.make(path, decl + [_child_revision(10)], clock=clock)
    fix = rf.corrected(r1, "ev-r1-fix")
    fix["payload"]["content"]["search"]["trial_budget"] = 20
    rf.add(path, fix, clock=clock)

    budget = rf.family(rf.snap(path))["counts"]["budget"]
    assert budget["declared"] == 20 and budget["source"] == "r1"


def test_unrelated_correction_of_a_revision_does_not_win_the_budget(tmp_path):
    path = tmp_path / "log"
    decl = jf.declarations()
    r1 = _copy(next(e for e in decl if e["event_id"] == "ev-r1"))
    clock = jf.FakeClock(step=0)
    rf.make(path, decl + [_child_revision(10)], clock=clock)
    fix = rf.corrected(r1, "ev-r1-fix", reason="comparator wording")
    fix["payload"]["content"]["comparator"] = "equal-weight basket (reworded)"
    rf.add(path, fix, clock=clock)

    budget = rf.family(rf.snap(path))["counts"]["budget"]
    assert budget["declared"] == 10 and budget["source"] == "r2"


def _pause_then_resume():
    paused = jf.ev(
        "paused",
        {"decision_id": "d-pause", "target_id": jf.FAMILY, "reason": "Pause the family"},
        "ev-pause",
    )
    resumed = jf.ev(
        "resumed",
        {"decision_id": "d-resume", "target_id": jf.FAMILY, "reason": "Resume the family"},
        "ev-resume",
    )
    return paused, resumed


def test_reason_only_correction_of_a_decision_does_not_win_over_a_later_decision(tmp_path):
    path = tmp_path / "log"
    paused, resumed = _pause_then_resume()
    clock = jf.FakeClock(step=0)
    rf.make(path, jf.declarations() + [paused, resumed], clock=clock)
    fix = rf.corrected(paused, "ev-pause-fix")
    fix["payload"]["reason"] = "Pause the family (typo fixed)"
    rf.add(path, fix, clock=clock)

    assert rf.family(rf.snap(path))["status"] == "active"


def test_decision_retargeted_by_a_correction_wins_over_a_later_decision(tmp_path):
    path = tmp_path / "log"
    paused, resumed = _pause_then_resume()
    other = jf.ev(
        "paused",
        {"decision_id": "d-hyp", "target_id": jf.HYP, "reason": "Pause the hypothesis"},
        "ev-hyp-pause",
    )
    clock = jf.FakeClock(step=0)
    rf.make(path, jf.declarations() + [other, paused, resumed], clock=clock)
    assert rf.family(rf.snap(path))["status"] == "active"
    fix = rf.corrected(other, "ev-hyp-pause-fix")
    fix["payload"]["target_id"] = jf.FAMILY
    rf.add(path, fix, clock=clock)

    assert rf.family(rf.snap(path))["status"] == "paused"


def _contradictions(report):
    return [f["entity_id"] for f in report["findings"] if f["code"] == "completeness_contradicted"]


def _scope_of(path):
    return counts.family_scope(store.fold(store.read_journal(str(path)).events), jf.FAMILY)


def test_note_only_scope_correction_keeps_the_contradiction(tmp_path):
    path = tmp_path / "log"
    scope = _copy(next(e for e in jf.declarations() if e["type"] == "history_scope_declared"))
    assert scope["payload"]["trials_completeness"] == "complete"
    clock = jf.FakeClock(step=0)
    rf.make(path, jf.declarations(), clock=clock)
    store.write_events(str(path), jf.trial_and_run(1), capture="retrospective_import", clock=clock)
    before = _scope_of(path)
    assert rf.family(rf.snap(path))["counts"]["history_completeness"] == "partial"

    fix = rf.corrected(scope, "ev-scope-fix", reason="add a note")
    fix["payload"]["note"] = "note only"
    rf.add(path, fix, clock=clock)

    report = rf.snap(path)
    assert rf.family(report)["counts"]["history_completeness"] == "partial"
    assert _contradictions(report) == ["BT-2026.05:r1"]
    assert _scope_of(path) == before
    assert before["event_id"] == scope["event_id"]


def test_note_only_scope_correction_does_not_win_over_a_later_scope(tmp_path):
    path = tmp_path / "log"
    scope1 = _partial_scope("ev-scope-1", "2020-01-01")
    scope2 = _partial_scope("ev-scope-2", "2021-01-01")
    clock = jf.FakeClock(step=0)
    rf.make(path, _declarations_with(scope1) + [scope2], clock=clock)
    fix = rf.corrected(scope1, "ev-scope-fix")
    fix["payload"]["note"] = "wording only"
    rf.add(path, fix, clock=clock)

    assert rf.family(rf.snap(path))["completeness"]["covers_since"] == "2021-01-01"


def test_scope_boundary_stays_where_the_deciding_value_last_changed(tmp_path):
    path = tmp_path / "log"
    scope1 = _partial_scope("ev-scope-1", "2020-01-01")
    clock = jf.FakeClock(step=0)
    rf.make(path, _declarations_with(scope1), clock=clock)
    store.write_events(str(path), jf.trial_and_run(1), capture="retrospective_import", clock=clock)
    fix = rf.corrected(scope1, "ev-scope-fix")
    fix["payload"].update(
        trials_completeness="complete",
        holdout_access_completeness="complete",
        covers_since="2015-01-01",
    )
    rf.add(path, fix, clock=clock)
    store.write_events(str(path), jf.trial_and_run(2), capture="retrospective_import", clock=clock)
    note = rf.corrected(fix, "ev-scope-note")
    note["payload"]["note"] = "wording only"
    rf.add(path, note, clock=clock)

    report = rf.snap(path)
    assert rf.family(report)["counts"]["history_completeness"] == "partial"
    assert _contradictions(report) == ["BT-2026.05:r2"]
    assert _scope_of(path)["event_id"] == "ev-scope-fix"


def test_as_of_before_a_scope_correction_keeps_the_earlier_value(tmp_path):
    path = tmp_path / "log"
    scope1 = _partial_scope("ev-scope-1", "2020-01-01")
    clock = jf.FakeClock(step=60)
    rf.make(path, _declarations_with(scope1), clock=clock)
    before = store.read_journal(str(path)).events[-1]["recorded_at"]
    fix = rf.corrected(scope1, "ev-scope-fix")
    fix["payload"].update(trials_completeness="complete")
    rf.add(path, fix, clock=clock)

    assert rf.family(rf.snap(path))["completeness"]["trials"] == "complete"
    assert rf.family(rf.snap(path, as_of=before))["completeness"]["trials"] == "partial"


def _entity(*payloads, retract_last=False):
    versions = [
        {"event_id": f"e{i}", "seq": i, "payload": p, "retraction": False}
        for i, p in enumerate(payloads, start=1)
    ]
    if retract_last:
        versions.append(
            {"event_id": "e-ret", "seq": len(versions) + 1, "payload": {}, "retraction": True}
        )
    return {"versions": versions}


def test_ranking_version_is_where_the_deciding_value_last_changed():
    rank = state_mod.State.ranking_version

    def value(payload):
        return payload["v"]

    assert rank(_entity({"v": 1}), value)["seq"] == 1
    assert rank(_entity({"v": 1}, {"v": 1, "note": "x"}), value)["seq"] == 1
    assert rank(_entity({"v": 1}, {"v": 2}, {"v": 2, "note": "x"}), value)["seq"] == 2
    # A value that changed and came back was last set by the version that restored it.
    assert rank(_entity({"v": 1}, {"v": 2}, {"v": 1}), value)["seq"] == 3
    # A retraction marker carries no payload and never ranks.
    assert rank(_entity({"v": 1}, {"v": 1}, retract_last=True), value)["seq"] == 1


def test_corrected_scope_covers_records_before_its_correction(tmp_path):
    path = tmp_path / "log"
    scope1 = _partial_scope("ev-scope-1", "2020-01-01")
    clock = jf.FakeClock(step=0)
    rf.make(path, _declarations_with(scope1), clock=clock)
    store.write_events(str(path), jf.trial_and_run(1), capture="retrospective_import", clock=clock)
    fix = rf.corrected(scope1, "ev-scope-fix")
    fix["payload"].update(
        trials_completeness="complete",
        holdout_access_completeness="complete",
        covers_since="2015-01-01",
    )
    rf.add(path, fix, clock=clock)
    assert rf.family(rf.snap(path))["counts"]["history_completeness"] == "complete"

    store.write_events(str(path), jf.trial_and_run(2), capture="retrospective_import", clock=clock)
    report = rf.snap(path)
    assert rf.family(report)["counts"]["history_completeness"] == "partial"
    assert [
        f["entity_id"] for f in report["findings"] if f["code"] == "completeness_contradicted"
    ] == ["BT-2026.05:r2"]


# ---------------------------------------------------------------------------
# #1185: a chain-consistent but schema-invalid log is integrity_broken, not KeyError
# ---------------------------------------------------------------------------


def _reseal_log(path, mutate):
    log = Path(path, "events.jsonl")
    events = [json.loads(line) for line in log.read_text().splitlines()]
    mutate(events)
    prev, lines = io.ZERO_HASH, []
    for ev in events:
        if "payload" in ev and "content_sha256" in ev:
            core = {
                k: ev[k]
                for k in (
                    "type",
                    "occurred_at",
                    "actor",
                    "source",
                    "supersedes",
                    "correction_reason",
                    "payload",
                )
            }
            ev["content_sha256"] = model.content_hash(core)
        ev["prev_line_sha256"] = prev
        line_core = {k: v for k, v in ev.items() if k != "line_sha256"}
        ev["line_sha256"] = io.sha256_hex(io.canonical_bytes(line_core))
        prev = ev["line_sha256"]
        lines.append(io.canonical_bytes(ev) + b"\n")
    log.write_bytes(b"".join(lines))


def _cli(path, mode, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "journal.py"), mode, "--journal", str(path), *args],
        capture_output=True,
        timeout=60,
    )


def test_schema_invalid_payload_is_integrity_broken(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.declarations(), clock=jf.FakeClock(step=0))
    _reseal_log(path, lambda events: events[1]["payload"].pop("mechanism"))
    for mode, extra in (
        ("validate", ()),
        ("snapshot", ("--output-dir", str(tmp_path / "out"))),
    ):
        proc = _cli(path, mode, *extra)
        assert proc.returncode == 1
        assert b"integrity_broken" in proc.stderr and b"payload.mechanism" in proc.stderr
        assert b"internal failure" not in proc.stderr


def test_missing_writer_field_is_integrity_broken(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.declarations(), clock=jf.FakeClock(step=0))
    _reseal_log(path, lambda events: events[0].pop("recorded_at"))
    for mode, extra in (
        ("validate", ()),
        ("snapshot", ("--output-dir", str(tmp_path / "out"))),
    ):
        proc = _cli(path, mode, *extra)
        assert proc.returncode == 1
        assert b"integrity_broken" in proc.stderr and b"recorded_at" in proc.stderr
        assert b"internal failure" not in proc.stderr
    with pytest.raises(StoreError) as exc:
        store.read_journal(str(path))
    assert exc.value.code == "integrity_broken"


def test_missing_envelope_key_is_integrity_broken(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.declarations(), clock=jf.FakeClock(step=0))
    _reseal_log(path, lambda events: events[1].pop("payload"))
    proc = _cli(path, "validate")
    assert proc.returncode == 1
    assert b"integrity_broken" in proc.stderr and b"missing payload" in proc.stderr


def _log_with_corrected_note(path):
    rf.make(path, jf.declarations(), clock=jf.FakeClock(step=0))
    note = jf.ev("note", {"note_id": "n1", "text": "hello"}, "ev-n1")
    rf.add(path, note)
    rf.add(path, rf.corrected(note, "ev-n1-fix"))
    return len(store.read_journal(str(path)).events)


def test_dangling_supersedes_is_integrity_broken(tmp_path):
    path = tmp_path / "log"
    last = _log_with_corrected_note(path)

    def forge(events):
        events[-1]["supersedes"] = "ev-does-not-exist"

    _reseal_log(path, forge)
    for mode, extra in (
        ("validate", ()),
        ("snapshot", ("--output-dir", str(tmp_path / "out"))),
        ("query", ("--family", jf.FAMILY)),
    ):
        proc = _cli(path, mode, *extra)
        assert proc.returncode == 1
        assert b"integrity_broken" in proc.stderr
        assert f"line {last} fails verification (supersedes".encode() in proc.stderr
        assert b"internal failure" not in proc.stderr
    with pytest.raises(StoreError) as exc:
        store.read_journal(str(path))
    assert exc.value.code == "integrity_broken"


def test_supersedes_naming_a_later_event_is_integrity_broken(tmp_path):
    path = tmp_path / "log"
    last = _log_with_corrected_note(path)

    def forge(events):
        events[-2]["supersedes"] = "ev-n1-fix"
        events[-2]["correction_reason"] = "forward reference"
        events[-1]["supersedes"] = None
        events[-1]["correction_reason"] = None

    _reseal_log(path, forge)
    with pytest.raises(StoreError) as exc:
        store.read_journal(str(path))
    assert exc.value.code == "integrity_broken"
    assert f"line {last - 1} fails verification (supersedes" in str(exc.value)


def test_correction_of_another_event_type_is_integrity_broken(tmp_path):
    path = tmp_path / "log"
    last = _log_with_corrected_note(path)

    def forge(events):
        family = next(e for e in events if e["type"] == "family_declared")
        events[-1]["supersedes"] = family["event_id"]

    _reseal_log(path, forge)
    for mode, extra in (
        ("validate", ()),
        ("snapshot", ("--output-dir", str(tmp_path / "out"))),
    ):
        proc = _cli(path, mode, *extra)
        assert proc.returncode == 1
        assert f"line {last} fails verification (supersedes".encode() in proc.stderr
        assert b"internal failure" not in proc.stderr


def test_retraction_may_supersede_any_event_type(tmp_path):
    path = tmp_path / "log"
    _log_with_corrected_note(path)
    retraction = {
        "type": "event_retracted",
        "payload": {},
        "event_id": "ev-n1-gone",
        "supersedes": "ev-n1-fix",
        "correction_reason": "not needed",
    }
    rf.add(path, retraction)
    assert store.read_journal(str(path)).events[-1]["type"] == "event_retracted"


def test_stored_keys_are_the_model_input_keys():
    assert store.STORED_KEYS is model.INPUT_KEYS


# ---------------------------------------------------------------------------
# #1188: non-finite or negative lock timeouts are rejected
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["nan", "inf", "-1", "1_0", "1_000.5", "0x10", ""])
def test_cli_rejects_bad_lock_timeout(tmp_path, value):
    path = tmp_path / "log"
    rf.make(path, jf.declarations(), clock=jf.FakeClock(step=0))
    event = tmp_path / "e.json"
    event.write_text(json.dumps(jf.ev("note", {"note_id": "n-lock", "text": "x"})))
    proc = _cli(path, "append", "--event", str(event), "--lock-timeout", value)
    assert proc.returncode == 2
    assert b"lock timeout must be a finite nonnegative number" in proc.stderr


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1.0, True])
def test_journal_lock_rejects_bad_timeout(tmp_path, value):
    path = tmp_path / "log"
    path.mkdir()
    with pytest.raises(StoreError) as exc:
        with store.journal_lock(str(path), exclusive=True, timeout=value):
            pass
    assert exc.value.code == "lock_timeout_invalid"


@pytest.mark.parametrize(
    "event_type,field,target",
    [
        ("holdout_declared", "holdout_id", "missing"),
        ("holdout_viewed", "holdout_id", "missing"),
        ("selection_made", "selected_trial_id", "missing"),
        ("holdout_viewed", "holdout_id", jf.FAMILY),
        ("selection_made", "selected_trial_id", jf.FAMILY),
    ],
)
def test_dangling_view_reference_reports_source_line(tmp_path, event_type, field, target):
    path = tmp_path / "log"
    jf.make_journal(path, one_by_one=False)

    def forge(events):
        next(e for e in events if e["type"] == event_type)["payload"][field] = target

    _reseal_log(path, forge)
    events = store.read_journal(str(path)).events
    source = "holdout_viewed" if field == "holdout_id" else "selection_made"
    seq = next(e["seq"] for e in events if e["type"] == source)
    validation = _cli(path, "validate")
    assert validation.returncode == 1 and b"validation_failed" in validation.stderr
    assert json.loads(validation.stdout)["rule_violations"]
    for command in (
        ("snapshot", "--output-dir", str(tmp_path / "out")),
        ("query", "--family", jf.FAMILY),
    ):
        proc = _cli(path, *command)
        assert proc.returncode == 1 and b"validation_failed" in proc.stderr, proc.stderr
        assert f"line {seq}".encode() in proc.stderr and field.encode() in proc.stderr
        assert b"internal failure" not in proc.stderr
