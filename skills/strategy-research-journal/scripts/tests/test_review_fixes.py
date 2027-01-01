"""Regression tests for the external review of PR #1086 (R01 to R11).

Each test pins the behavior chosen for one review item, with the exact error code where a
write is rejected. All data is synthetic.
"""

import json
import subprocess
import sys
from pathlib import Path

import journal_fixtures as jf
import journal_holdout as holdout
import journal_io as io
import journal_redact as redact
import journal_store as store
import journal_views as views
import pytest
from journal_io import Rejected, StoreError

SCRIPTS = Path(__file__).resolve().parents[1]
CLOCK = "2026-07-01T00:00:00Z"


def cli(path, mode, *args, data=None):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "journal.py"), mode, "--journal", str(path), *args],
        capture_output=True,
        input=data,
        timeout=60,
    )


def make(path, events, **kw):
    return jf.make_journal(path, events, one_by_one=False, **kw)


def add(path, event, capture="contemporaneous", clock=None):
    return store.write_events(
        str(path), [event], capture=capture, clock=clock or jf.FakeClock("2026-08-01T00:00:00Z")
    )


def code_of(path, event, **kw):
    with pytest.raises(Rejected) as exc:
        add(path, event, **kw)
    return exc.value.code


def snap(path, **kw):
    return views.build_snapshot(store.read_journal(str(path)), **kw)


def family(snapshot, fid=jf.FAMILY):
    return next(f for f in snapshot["families"] if f["family_id"] == fid)


def view_event(**payload):
    item = next(e for e in jf.ten_variant() if e["type"] == "holdout_viewed")
    item["payload"].update(payload)
    return item


def second_family(fid="f2"):
    events = jf.declarations()[:2]
    events[0]["payload"].update(family_id=fid, name="Reversal", mechanism="Reversal")
    events[0]["event_id"] = "ev-" + fid
    events[1]["payload"]["family_id"] = fid
    events[1]["event_id"] = "ev-scope-" + fid
    return events


def f2_hypothesis(holdout_period, *, hyp="h-rev", ho="ho-f2"):
    """A hypothesis, holdout and revision in family f2 (no parent link)."""
    hyp_ev = jf.ev(
        "hypothesis_declared",
        {"hypothesis_id": hyp, "family_id": "f2", "name": "Reversal hypothesis"},
        "ev-" + hyp,
    )
    ho_ev = jf.ev(
        "holdout_declared",
        {
            "holdout_id": ho,
            "family_id": "f2",
            "hypothesis_id": hyp,
            "role": "holdout",
            "period": holdout_period,
        },
        "ev-" + ho,
    )
    rev_ev = jf.ev(
        "revision_declared",
        {"revision_id": "r-f2", "hypothesis_id": hyp, "content": jf.content(holdout=ho)},
        "ev-r-f2",
    )
    return [hyp_ev, ho_ev, rev_ev]


def pivot(to_hyp, trigger=None, decision_id="p1", from_hyp=jf.HYP):
    payload = dict(
        decision_id=decision_id,
        from_hypothesis_id=from_hyp,
        to_hypothesis_id=to_hyp,
        reason="Try a new mechanism",
    )
    if trigger:
        payload["triggering_event_ids"] = trigger
    return jf.ev("pivoted", payload, "ev-" + decision_id)


# ---------------------------------------------------------------------------
# R01 concurrent init
# ---------------------------------------------------------------------------


def test_r01_second_init_is_refused_and_bytes_unchanged(tmp_path):
    path = tmp_path / "log"
    store.init_journal(str(path), "first", "First")
    before = (path / "events.jsonl").read_bytes()
    with pytest.raises(Rejected) as exc:
        store.init_journal(str(path), "second", "Second")
    assert exc.value.code == "journal_exists"
    assert (path / "events.jsonl").read_bytes() == before


def test_r01_lock_wait_race_returns_journal_exists_and_keeps_bytes(tmp_path, monkeypatch):
    path = tmp_path / "log"
    real_lock = store.journal_lock

    def writer_wins_first(*args, **kwargs):
        monkeypatch.setattr(store, "journal_lock", real_lock)
        store.init_journal(str(path), "first", "First writer")
        store.write_events(
            str(path),
            [jf.ev("note", {"note_id": "n1", "text": "Keep me"})],
            capture="contemporaneous",
        )
        return real_lock(*args, **kwargs)

    monkeypatch.setattr(store, "journal_lock", writer_wins_first)
    with pytest.raises(Rejected) as exc:
        store.init_journal(str(path), "slow", "Slow writer")
    assert exc.value.code == "journal_exists"
    journal = store.read_journal(str(path))
    assert [e["type"] for e in journal.events] == ["journal_initialized", "note"]
    assert journal.events[0]["payload"]["journal_id"] == "first"


def test_r01_init_over_empty_file_still_works(tmp_path):
    path = tmp_path / "log"
    path.mkdir()
    (path / "events.jsonl").touch()
    store.init_journal(str(path), "jr", "T")
    assert store.read_journal(str(path)).events[0]["type"] == "journal_initialized"


# ---------------------------------------------------------------------------
# R02 stdin cap
# ---------------------------------------------------------------------------


def _padded_note(size, note_id="n-cap"):
    body = json.dumps([jf.ev("note", {"note_id": note_id, "text": "x"}, "ev-" + note_id)]).encode()
    return body + b" " * (size - len(body))


def test_r02_stdin_over_cap_is_rejected_before_parsing(tmp_path):
    path = tmp_path / "log"
    make(path, [])
    before = (path / "events.jsonl").read_bytes()
    proc = cli(path, "import", "--file", "-", data=_padded_note(io.MAX_FILE_BYTES + 1))
    assert proc.returncode == 2
    assert b"input_unreadable" in proc.stderr and b"too_large" in proc.stderr
    assert (path / "events.jsonl").read_bytes() == before


def test_r02_stdin_exactly_at_cap_is_accepted(tmp_path):
    path = tmp_path / "log"
    make(path, [])
    proc = cli(path, "import", "--file", "-", data=_padded_note(io.MAX_FILE_BYTES))
    assert proc.returncode == 0, proc.stderr
    assert [a["event_id"] for a in json.loads(proc.stdout)["appended"]] == ["ev-n-cap"]


def test_r02_file_over_cap_is_rejected_the_same_way(tmp_path):
    path = tmp_path / "log"
    make(path, [])
    big = tmp_path / "big.json"
    big.write_bytes(_padded_note(io.MAX_FILE_BYTES + 1))
    proc = cli(path, "import", "--file", str(big))
    assert proc.returncode == 2 and b"input_unreadable" in proc.stderr


# ---------------------------------------------------------------------------
# R03 implicit event-ID keys
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("event_id", ["t01", "h_momentum"])  # exact and normalized collision
def test_r03_alias_event_id_cannot_collide_with_a_trial(tmp_path, event_id):
    path = tmp_path / "log"
    make(path, jf.declarations() + jf.trial_and_run(1))
    item = jf.ev("alias_added", {"target_id": jf.FAMILY, "alias": "Price trend"}, event_id)
    assert code_of(path, item) == "id_conflict"
    assert cli(path, "validate").returncode == 0
    assert snap(path)["hypotheses"][0]["trials"][0]["trial_id"] == "t01"
    assert snap(path)["hypotheses"][0]["hypothesis_id"] == "h-momentum"


def test_r03_history_scope_event_id_cannot_collide_with_an_entity(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations() + jf.trial_and_run(1))
    scope = dict(
        family_id=jf.FAMILY,
        trials_completeness="partial",
        holdout_access_completeness="partial",
        covers_since="2016-01-01",
    )
    assert code_of(path, jf.ev("history_scope_declared", scope, "r1")) == "id_conflict"


def test_r03_resolution_and_unblock_event_ids_cannot_collide(tmp_path):
    path = tmp_path / "log"
    q = jf.ev("question_opened", {"question_id": "q1", "text": "Why?"})
    block = jf.ev(
        "family_blocked", dict(block_id="b1", family_id=jf.FAMILY, blocker="x", category="risk")
    )
    make(path, jf.declarations() + [q, block])
    res = jf.ev("question_resolved", {"question_id": "q1", "resolution": "done"}, "q1")
    assert code_of(path, res) == "id_conflict"
    unblock = jf.ev("family_unblocked", {"block_id": "b1", "reason": "ok"}, "b1")
    assert code_of(path, unblock) == "id_conflict"


def test_r03_a_fresh_implicit_key_still_works_and_corrections_are_not_blocked(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations() + jf.trial_and_run(1))
    add(path, jf.ev("alias_added", {"target_id": jf.FAMILY, "alias": "Price trend"}, "ev-new"))
    fix = jf.ev(
        "alias_added",
        {"target_id": jf.FAMILY, "alias": "Price drift"},
        "ev-new-fix",
        supersedes="ev-new",
        correction_reason="rename",
    )
    add(path, fix)
    assert "Price drift" in [a for a in snap(path)["families"][0]["aliases"]]


# ---------------------------------------------------------------------------
# R04 holdouts across families
# ---------------------------------------------------------------------------


def cross_family_journal(path, holdout_period, trigger=True):
    child = f2_hypothesis(holdout_period)
    events = (
        jf.declarations()
        + jf.trial_and_run(1)
        + [view_event()]
        + second_family()
        + child
        + [pivot("h-rev", ["ev-view-v1"] if trigger else None)]
    )
    make(path, events)


def test_r04_cross_family_pivot_inherits_scored_and_viewed_periods(tmp_path):
    path = tmp_path / "log"
    cross_family_journal(path, {"start": "2023-07-01", "end": "2024-06-30"})
    s = snap(path, family="f2")
    ho = family(s, "f2")["holdouts"][0]
    assert ho["freshness"] == "used"
    assert ho["access_count_journal"] == 1
    codes = [f["code"] for f in ho["findings"]]
    assert "holdout_overlaps_seen_period" in codes
    assert "holdout_used_for_redesign" in codes
    seen = s["hypotheses"][0]["seen_periods"]
    assert {"start": "2015-01-01", "end": "2023-12-31"} in seen["inherited"]


def test_r04_cross_family_pivot_without_a_trigger_still_inherits(tmp_path):
    path = tmp_path / "log"
    cross_family_journal(path, {"start": "2023-07-01", "end": "2024-06-30"}, trigger=False)
    ho = family(snap(path), "f2")["holdouts"][0]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1
    assert "holdout_used_for_redesign" in [f["code"] for f in ho["findings"]]


def test_r04_cross_family_disjoint_holdout_stays_fresh(tmp_path):
    path = tmp_path / "log"
    cross_family_journal(path, {"start": "2025-01-01", "end": "2025-12-31"})
    ho = family(snap(path), "f2")["holdouts"][0]
    assert ho["freshness"] == "fresh" and ho["access_known"] is True
    assert ho["findings"] == []


def test_r04_inherited_scored_run_without_period_makes_the_destination_unknown(tmp_path):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    for item in (trial, run):
        del item["payload"]["data_period"]
    clock = make(path, jf.declarations())
    store.write_events(str(path), [trial, run], capture="retrospective_import", clock=clock)
    events = (
        second_family()
        + f2_hypothesis({"start": "2025-01-01", "end": "2025-12-31"})
        + [pivot("h-rev")]
    )
    store.write_events(str(path), events, capture="contemporaneous", clock=clock)
    ho = family(snap(path), "f2")["holdouts"][0]
    assert ho["freshness"] == "unknown" and ho["access_known"] is False
    assert "scored_run_without_period" in ho["access_known_reason"]


def test_r04_ancestor_family_with_open_access_record_blocks_fresh(tmp_path):
    path = tmp_path / "log"
    declared = jf.declarations()
    declared[1]["payload"]["holdout_access_completeness"] = "partial"
    events = (
        declared
        + second_family()
        + f2_hypothesis({"start": "2025-01-01", "end": "2025-12-31"})
        + [pivot("h-rev")]
    )
    make(path, events)
    ho = family(snap(path), "f2")["holdouts"][0]
    assert ho["access_known"] is False
    assert ho["access_known_reason"] == ["lineage_holdout_access_not_declared_complete"]
    assert ho["freshness"] == "unknown"


def test_r04_inheritance_follows_a_chain_of_pivots_through_a_third_family(tmp_path):
    path = tmp_path / "log"
    third = second_family("f3")
    third[0]["payload"]["name"] = "Carry"
    h3 = f2_hypothesis({"start": "2023-07-01", "end": "2024-06-30"}, hyp="h-carry", ho="ho-f3")
    h3[0]["payload"]["name"] = "Carry hypothesis"
    for item in h3:
        if "family_id" in item["payload"]:
            item["payload"]["family_id"] = "f3"
        item["event_id"] += "-3"
    h3[2]["payload"]["revision_id"] = "r-f3"
    h3[2]["payload"]["content"] = jf.content(holdout="ho-f3")
    events = (
        jf.declarations()
        + [view_event()]
        + second_family()
        + f2_hypothesis({"start": "2025-01-01", "end": "2025-12-31"})
        + [pivot("h-rev")]
        + third
        + h3
        + [pivot("h-carry", decision_id="p2", from_hyp="h-rev")]
    )
    make(path, events)
    ho = family(snap(path), "f3")["holdouts"][0]
    assert ho["access_count_journal"] == 1 and ho["freshness"] == "used"


def test_r04_view_with_a_period_disjoint_from_its_holdout_is_rejected(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations())
    item = view_event(period={"start": "2024-01-01", "end": "2024-12-31"})
    assert code_of(path, item) == "view_period_outside_holdout"


def test_r04_partial_view_counts_on_its_stated_period(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations())
    # The holdout is 2022-01..2023-12. The view covered its last six months and beyond.
    add(path, view_event(period={"start": "2023-07-01", "end": "2024-03-31"}))
    ho = family(snap(path))["holdouts"][0]
    assert ho["access_count_journal"] == 1 and ho["freshness"] == "used"
    assert family(snap(path))["seen_periods"]["periods"] == [
        {"start": "2023-07-01", "end": "2024-03-31"}
    ]


def test_r04_same_family_pivot_after_a_view_flags_redesign_without_a_trigger(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations() + jf.branch_events() + [view_event(), pivot(jf.BRANCH)])
    ho = next(h for h in family(snap(path))["holdouts"] if h["holdout_id"] == "ho-2022")
    redesign = next(f for f in ho["findings"] if f["code"] == "holdout_used_for_redesign")
    assert redesign["evidence_ids"] == ["p1"]


def test_r04_pivot_recorded_before_the_view_is_not_a_redesign(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations() + jf.branch_events() + [pivot(jf.BRANCH), view_event()])
    ho = next(h for h in family(snap(path))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert "holdout_used_for_redesign" not in [f["code"] for f in ho["findings"]]


# ---------------------------------------------------------------------------
# R05 same-second ordering
# ---------------------------------------------------------------------------


def test_r05_undated_import_after_the_declaration_in_the_same_second_is_contradicting(tmp_path):
    path = tmp_path / "log"
    clock = make(path, jf.declarations(), clock=jf.FakeClock(step=0))
    events = jf.trial_and_run(1)
    for item in events:
        item.pop("occurred_at")
    store.write_events(str(path), events, capture="retrospective_import", clock=clock)
    counts = family(snap(path))["counts"]
    assert counts["history_completeness"] == "partial"
    assert counts["scored_trials"] == {"observed_lower_bound": 1, "total": "unknown"}
    assert counts["budget"]["remaining"] is None


def test_r05_undated_import_recorded_before_the_declaration_keeps_complete(tmp_path):
    path = tmp_path / "log"
    decl = jf.declarations()
    clock = jf.FakeClock(step=0)
    store.init_journal(str(path), "jr", "T", clock=clock)
    store.write_events(str(path), decl[:1] + decl[2:5], capture="contemporaneous", clock=clock)
    events = jf.trial_and_run(1)
    for item in events:
        item.pop("occurred_at")
    store.write_events(str(path), events, capture="retrospective_import", clock=clock)
    store.write_events(str(path), [decl[1]], capture="contemporaneous", clock=clock)
    counts = family(snap(path))["counts"]
    assert counts["history_completeness"] == "complete"
    assert counts["scored_trials"] == 1


# ---------------------------------------------------------------------------
# R06 one rule for a period fixed at the first scored run
# ---------------------------------------------------------------------------


def runtime_period_journal(path):
    a, run_a = jf.trial_and_run(1)
    b, run_b = jf.trial_and_run(2)
    b["payload"]["params"] = a["payload"]["params"]
    for trial in (a, b):
        del trial["payload"]["data_period"]
        del trial["payload"]["data_fingerprint"]
    run_b["payload"]["data_period"]["start"] = "2016-01-01"
    make(path, jf.declarations() + [a, run_a, b, run_b])
    return a["payload"]["params"]


def test_r06_selection_between_runtime_periods_needs_a_variation_kind(tmp_path):
    path = tmp_path / "log"
    runtime_period_journal(path)
    sel = next(e for e in jf.ten_variant() if e["type"] == "selection_made")
    sel["payload"].update(
        candidate_trial_ids=["t01", "t02"], selected_trial_id="t02", selected_run_id="BT-2026.05:r2"
    )
    assert code_of(path, sel) == "unclassified_variation_in_selection"


def test_r06_tried_query_matches_on_the_runtime_period(tmp_path):
    path = tmp_path / "log"
    params = runtime_period_journal(path)
    journal = store.read_journal(str(path))
    exact = views.run_query(
        journal, tried_params=params, data_period={"start": "2015-01-01", "end": "2021-12-31"}
    )["matches"]
    assert [m["trial_id"] for m in exact["exact"]] == ["t01"]
    assert [m["trial_id"] for m in exact["same_params_other_context"]] == ["t02"]
    other = views.run_query(
        journal, tried_params=params, data_period={"start": "2016-01-01", "end": "2021-12-31"}
    )["matches"]
    assert [m["trial_id"] for m in other["exact"]] == ["t02"]


def test_r06_derived_trial_compares_against_the_runtime_period(tmp_path):
    path = tmp_path / "log"
    a, run_a = jf.trial_and_run(1)
    del a["payload"]["data_period"]
    make(path, jf.declarations() + [a, run_a])
    child, _ = jf.trial_and_run(2)
    child["payload"]["derived_from_trial_id"] = "t01"
    child["payload"]["data_period"] = {"start": "2016-01-01", "end": "2021-12-31"}
    assert code_of(path, child) == "unclassified_variation"
    child["payload"]["data_period"] = {"start": "2015-01-01", "end": "2021-12-31"}
    add(path, child)  # the same period as the source's first scored run: no variation


# ---------------------------------------------------------------------------
# R07 idempotent re-import with an auto-filled base_trial_count
# ---------------------------------------------------------------------------


def estimate(event_id=None, **extra):
    payload = {"estimate_id": "estim", "family_id": jf.FAMILY, "value": 1.5, "method": "manual"}
    payload.update(extra)
    return jf.ev("effective_trials_estimated", payload, event_id)


def batch_with_estimate(event_id):
    return (
        jf.declarations()
        + jf.trial_and_run(1)
        + jf.trial_and_run(2)
        + [estimate(event_id)]
        + jf.trial_and_run(3)
    )


@pytest.mark.parametrize("event_id", ["estimate", None])
def test_r07_reimport_is_a_noop_and_keeps_the_first_count(tmp_path, event_id):
    path = tmp_path / "log"
    make(path, [])
    data = json.dumps(batch_with_estimate(event_id)).encode()
    assert cli(path, "import", "--file", "-", data=data).returncode == 0
    before = (path / "events.jsonl").read_bytes()
    proc = cli(path, "import", "--file", "-", data=data)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["duplicates_skipped"] == len(batch_with_estimate(event_id)) and out["appended"] == []
    assert (path / "events.jsonl").read_bytes() == before
    stored = family(snap(path))["counts"]["effective_trials_estimate"]
    assert stored["base_trial_count"] == 2  # as of the first import


def test_r07_a_changed_estimate_still_conflicts(tmp_path):
    path = tmp_path / "log"
    make(path, [])
    assert (
        cli(
            path, "import", "--file", "-", data=json.dumps(batch_with_estimate("estimate")).encode()
        ).returncode
        == 0
    )
    changed = batch_with_estimate("estimate")
    next(e for e in changed if e["type"] == "effective_trials_estimated")["payload"]["value"] = 2.5
    proc = cli(path, "import", "--file", "-", data=json.dumps(changed).encode())
    assert proc.returncode == 2 and b"conflicting_event_id" in proc.stderr


def test_r07_an_explicit_base_count_that_differs_still_conflicts(tmp_path):
    path = tmp_path / "log"
    make(path, [])
    assert (
        cli(
            path, "import", "--file", "-", data=json.dumps(batch_with_estimate("estimate")).encode()
        ).returncode
        == 0
    )
    changed = batch_with_estimate("estimate")
    next(e for e in changed if e["type"] == "effective_trials_estimated")["payload"][
        "base_trial_count"
    ] = 7
    proc = cli(path, "import", "--file", "-", data=json.dumps(changed).encode())
    assert proc.returncode == 2 and b"conflicting_event_id" in proc.stderr


def test_r07_the_journals_own_export_still_imports_as_a_noop(tmp_path):
    path = tmp_path / "log"
    make(path, batch_with_estimate("estimate"))
    raw = (path / "events.jsonl").read_bytes()
    proc = cli(path, "import", "--file", "-", data=raw)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["appended"] == []


# ---------------------------------------------------------------------------
# R08 corrections
# ---------------------------------------------------------------------------


def corrected(event, new_id, reason="fix"):
    event = json.loads(json.dumps(event))
    event.update(event_id=new_id, supersedes=event["event_id"], correction_reason=reason)
    return event


def test_r08_first_run_condition_is_judged_at_the_original_position(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    item = corrected(jf.trial_and_run(7)[1], "fix-seven")
    item["payload"]["ticket_id"] = "TKT-990"
    add(path, item)
    assert family(snap(path))["counts"]["exact_replays"] == 1


def test_r08_a_replay_corrected_to_a_second_scored_run_is_still_rejected(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    replay = next(e for e in jf.ten_variant() if e["event_id"] == "ev-run-7b")
    item = corrected(replay, "fix-7b")
    del item["payload"]["replay_of_run_id"]
    assert code_of(path, item) == "second_score_without_replay"


def test_r08_first_revision_condition_is_judged_at_the_original_position(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    item = corrected(jf.declarations()[4], "fix-r1")
    item["payload"]["content"]["hypothesis"] += "."
    add(path, item)


def test_r08_a_later_revision_still_needs_its_parent(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    r2 = next(e for e in jf.ten_variant() if e["event_id"] == "ev-r2")
    item = corrected(r2, "fix-r2")
    del item["payload"]["parent_revision_id"]
    del item["payload"]["change"]
    assert code_of(path, item) == "missing_parent"


def second_family_hypothesis_events():
    hyp, ho, rev = jf.declarations()[2:5]
    hyp.update(event_id="ev-hyp-b")
    hyp["payload"].update(family_id="f2", hypothesis_id="hyp-b", name="Reversal hypothesis")
    ho.update(event_id="ev-ho-b")
    ho["payload"].update(family_id="f2", hypothesis_id="hyp-b", holdout_id="ho-b")
    rev.update(event_id="ev-r-b")
    rev["payload"].update(
        revision_id="r-b", hypothesis_id="hyp-b", content=jf.content(holdout="ho-b")
    )
    return second_family() + [hyp, ho, rev]


def test_r08_moving_a_selected_trial_to_another_family_is_rejected(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant() + second_family_hypothesis_events())
    item = corrected(jf.trial_and_run(7)[0], "fix-7", "Wrong version")
    item["payload"]["revision_id"] = "r-b"
    assert code_of(path, item) == "correction_breaks_dependent"
    assert family(snap(path))["counts"]["selected"] == ["t07"]


def test_r08_an_unselected_trial_can_still_move_between_families(tmp_path):
    path = tmp_path / "log"
    make(
        path, jf.ten_variant() + second_family_hypothesis_events() + jf.trial_and_run(11)
    )  # t11 is in no selection
    item = corrected(jf.trial_and_run(11)[0], "fix-11", "Wrong version")
    item["payload"]["revision_id"] = "r-b"
    add(path, item)
    assert snap(path, family="f2")["hypotheses"][0]["trials"][0]["trial_id"] == "t11"


def test_r08_downgrading_a_selected_run_is_rejected(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    item = corrected(jf.trial_and_run(7)[1], "fix-run-7")
    item["payload"]["status"] = "invalid_after_score"
    assert code_of(path, item) == "correction_breaks_dependent"


def test_r08_moving_a_hypothesis_family_with_a_selection_is_rejected(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant() + second_family())
    hyp = jf.declarations()[2]
    item = corrected(hyp, "fix-hyp")
    item["payload"]["family_id"] = "f2"
    assert code_of(path, item) == "correction_breaks_dependent"


def test_r08_validate_reports_no_violation_after_accepted_corrections(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    item = corrected(jf.trial_and_run(7)[1], "fix-seven")
    item["payload"]["ticket_id"] = "TKT-990"
    add(path, item)
    assert store.validate_journal(str(path))["rule_violations"] == []


# ---------------------------------------------------------------------------
# R09 family scope
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"rejected": True},
        {"tried_params": {"lookback": 1}},
        {"open_questions": True},
        {"trial": "t01"},
        {"hypothesis": jf.HYP},
        {},
    ],
)
def test_r09_unknown_family_is_rejected_in_every_query_mode(tmp_path, kwargs):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    with pytest.raises(Rejected) as exc:
        views.run_query(store.read_journal(str(path)), family="typo", **kwargs)
    assert exc.value.code == "reference_unresolved"


def test_r09_unknown_family_exits_2_from_the_cli(tmp_path):
    path = tmp_path / "log"
    make(path, jf.ten_variant())
    proc = cli(path, "query", "--family", "typo", "--rejected", "--category", "costs")
    assert proc.returncode == 2
    proc = cli(path, "query", "--family", "typo", "--open-questions")
    assert proc.returncode == 2


def two_family_journal(path):
    block = jf.ev(
        "family_blocked",
        dict(block_id="b2", family_id="f2", blocker="Data missing", category="risk"),
    )
    question = jf.ev("question_opened", dict(question_id="q2", text="Check f2", target_id="f2"))
    reject = jf.ev(
        "variant_rejected",
        dict(
            rejection_id="rej-f2",
            scope="family",
            target_ids=["f2"],
            category="risk",
            reason="Too fragile",
            reopen_criteria=["Reconsider if risk changes"],
        ),
    )
    shared = jf.ev(
        "variant_rejected",
        dict(
            rejection_id="rej-both",
            scope="family",
            target_ids=[jf.FAMILY, "f2"],
            category="costs",
            reason="Costs dominate both",
            reopen_criteria=["Reconsider if costs change"],
        ),
    )
    make(path, jf.ten_variant() + second_family() + [block, question, reject, shared])


def test_r09_scoped_snapshot_excludes_other_families_blockers_and_questions(tmp_path):
    path = tmp_path / "log"
    two_family_journal(path)
    scoped = snap(path, family=jf.FAMILY)
    entities = [b["entity_id"] for b in scoped["blockers"]]
    assert "b2" not in entities and "rej-f2" not in entities
    assert "rej-both" in entities
    assert scoped["next_question"]["detail"] != "q2"
    other = snap(path, family="f2")
    assert "b2" in [b["entity_id"] for b in other["blockers"]]
    assert other["next_question"]["detail"] == "q2"
    full = snap(path)
    assert {"b2", "rej-f2", "rej-both"} <= {b["entity_id"] for b in full["blockers"]}


def test_r09_scoped_timeline_has_the_familys_own_decisions_views_and_rejections(tmp_path):
    path = tmp_path / "log"
    two_family_journal(path)
    scoped = snap(path, family=jf.FAMILY)
    types = {e["type"] for e in scoped["timeline"]}
    assert {
        "holdout_viewed",
        "selection_made",
        "variant_rejected",
        "history_scope_declared",
    } <= types
    ids = {e["entity_id"] for e in scoped["timeline"]}
    assert "rej-f2" not in ids and "rej-both" in ids and "q2" not in ids and "b2" not in ids
    assert len(snap(path)["timeline"]) > len(scoped["timeline"])
    items = [r["rejection_id"] for r in scoped["rejection_summary"]["items"]]
    assert "rej-f2" not in items and "rej-both" in items


@pytest.mark.parametrize("scope", [None, jf.FAMILY, "f2"])
def test_untargeted_question_stays_in_every_scope_until_resolved(tmp_path, scope):
    path = tmp_path / "log"
    opened = jf.ev("question_opened", dict(question_id="q1", text="Costs?"), "ev-q1")
    reworded = corrected(opened, "fix-q1", "Wording")
    reworded["payload"]["text"] = "Which costs apply?"
    make(path, jf.declarations() + second_family() + [opened, reworded])
    before = snap(path, family=scope)
    assert [e["event_id"] for e in before["timeline"] if e["entity_id"] == "q1"] == [
        "ev-q1",
        "fix-q1",
    ]
    assert [c["event_id"] for c in before["corrections"]] == ["fix-q1"]
    assert before["next_question"]["detail"] == "q1"

    add(path, jf.ev("question_resolved", dict(question_id="q1", resolution="10 bp"), "ev-done"))
    after = snap(path, family=scope)
    assert "ev-done" in [e["event_id"] for e in after["timeline"]]
    assert after["next_question"]["detail"] != "q1"
    earlier = snap(path, family=scope, as_of=before["as_of"])
    for key in ("timeline", "corrections", "next_question"):
        assert earlier[key] == before[key]


def test_r09_one_relation_helper_resolves_every_kind(tmp_path):
    path = tmp_path / "log"
    two_family_journal(path)
    state = views.View(store.read_journal(str(path))).state
    assert state.families_of("rej-both") == {jf.FAMILY, "f2"}
    assert state.families_of("v1") == {jf.FAMILY}
    assert state.families_of("s1") == {jf.FAMILY}
    assert state.families_of("q2") == {"f2"}
    assert state.families_of("b2") == {"f2"}
    assert state.families_of("t01") == {jf.FAMILY}
    assert state.families_of("nope") == set()


# ---------------------------------------------------------------------------
# R10 include-params
# ---------------------------------------------------------------------------


def test_r10_trial_id_that_redaction_rewrites_can_be_queried_with_params(tmp_path):
    path = tmp_path / "log"
    t, run = jf.trial_and_run(1)
    tid = "trial-20261216"
    t["payload"]["trial_id"] = run["payload"]["trial_id"] = tid
    make(path, jf.declarations() + [t, run])
    plain = cli(path, "query", "--trial", tid)
    assert plain.returncode == 0
    proc = cli(path, "query", "--trial", tid, "--include-params")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["trial"]["params"] == t["payload"]["params"]


def test_r10_sensitive_keys_are_masked_at_any_depth(tmp_path):
    path = tmp_path / "log"
    t, run = jf.trial_and_run(1)
    t["payload"]["params"] = {
        "provider": {"api_key": "FictionalMarkerXYZ", "retries": 3},  # pragma: allowlist secret
        "lookback": 42,
        "headers": [
            {"Authorization": "FictionalMarkerXYZ"},
            {"x": "plain"},
        ],  # pragma: allowlist secret
        "client_secret": {"a": 1, "b": ["FictionalMarkerXYZ"]},  # pragma: allowlist secret
        "Password": "FictionalMarkerXYZ",  # pragma: allowlist secret
    }
    make(path, jf.declarations() + [t, run])
    proc = cli(path, "query", "--trial", "t01", "--include-params")
    assert proc.returncode == 0, proc.stderr
    assert b"FictionalMarkerXYZ" not in proc.stdout
    params = json.loads(proc.stdout)["trial"]["params"]
    assert params["lookback"] == 42
    assert params["provider"] == {"api_key": redact.MARKER, "retries": 3}
    assert params["headers"][1] == {"x": "plain"}
    assert params["client_secret"] == {"a": redact.MARKER, "b": [redact.MARKER]}


@pytest.mark.parametrize(
    "key,sensitive",
    [
        ("api_key", True),
        ("apiKey", True),
        ("API-KEY", True),
        ("access_token", True),
        ("db_password", True),
        ("lookback", False),
        ("top_n", False),
    ],
)
def test_r10_key_classifier(key, sensitive):
    assert redact.is_sensitive_key(key) is sensitive


# ---------------------------------------------------------------------------
# R11 empty or headless logs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("content", [b"", b'{"partial'])
@pytest.mark.parametrize("mode", ["validate", "snapshot", "query"])
def test_r11_a_log_without_its_first_line_is_not_a_journal(tmp_path, content, mode):
    (tmp_path / "events.jsonl").write_bytes(content)
    extra = {
        "validate": [],
        "snapshot": ["--output-dir", str(tmp_path / "out")],
        "query": ["--open-questions"],
    }[mode]
    proc = cli(tmp_path, mode, *extra)
    assert proc.returncode == 1
    assert b"journal_not_initialized" in proc.stderr


def test_r11_read_journal_raises_a_store_error(tmp_path):
    (tmp_path / "events.jsonl").touch()
    with pytest.raises(StoreError) as exc:
        store.read_journal(str(tmp_path))
    assert exc.value.code == "journal_not_initialized"


def test_r11_init_and_repair_still_handle_an_empty_log(tmp_path):
    (tmp_path / "events.jsonl").touch()
    assert cli(tmp_path, "repair", "--truncate-torn-tail").returncode == 0
    # init creates the first line over the empty file; the log is then a valid journal.
    assert cli(tmp_path, "init", "--journal-id", "jr", "--title", "T").returncode == 0
    assert cli(tmp_path, "validate").returncode == 0


def test_r11_as_of_before_the_first_record_is_an_empty_view_not_an_error(tmp_path):
    path = tmp_path / "log"
    make(path, jf.declarations())
    s = snap(path, as_of="2000-01-01")
    assert s["last_seq_included"] == 0 and s["families"] == []
    assert cli(path, "validate", "--as-of", "2000-01-01").returncode == 0


def test_holdout_helpers_are_importable():
    assert (
        holdout.intersect(
            {"start": "2020-01-01", "end": "2020-12-31"},
            {"start": "2021-01-01", "end": "2021-12-31"},
        )
        is None
    )
