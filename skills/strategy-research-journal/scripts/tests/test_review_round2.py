"""Second-round review fixes for PR #1086: frozen view periods, unknown context,
final-state invariants, symmetric lineage pools, batch coverage and small nits.
"""

import json

import journal_fixtures as jf
import journal_rules as rules
import journal_store as store
import journal_views as views
import pytest
import test_review_fixes as rf
from journal_io import Rejected

DAY = {"start": "2022-01-01", "end": "2023-12-31"}


def corrected(event, new_id, reason="fix"):
    return rf.corrected(event, new_id, reason)


def holdouts(path, fam=jf.FAMILY):
    return {h["holdout_id"]: h for h in rf.family(rf.snap(path), fam)["holdouts"]}


# ---------------------------------------------------------------------------
# P1-1 a holdout correction must not un-see a view
# ---------------------------------------------------------------------------


def holdout_correction(period):
    item = corrected(jf.declarations()[3], "fix-ho-2022", "Moved the holdout")
    item["payload"]["period"] = period
    return item


def new_holdout(period=DAY):
    return jf.ev(
        "holdout_declared",
        {
            "holdout_id": "ho-new",
            "family_id": jf.FAMILY,
            "hypothesis_id": jf.HYP,
            "role": "holdout",
            "period": period,
        },
        "ev-ho-new",
    )


def test_p1_view_period_is_frozen_when_the_holdout_is_corrected(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    rf.add(path, holdout_correction({"start": "2030-01-01", "end": "2030-12-31"}))
    rf.add(path, new_holdout())
    ho = holdouts(path)["ho-new"]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1
    # 2015-2021 (runs) and the viewed 2022-2023 merge into one interval
    assert rf.family(rf.snap(path))["seen_periods"]["periods"] == [
        {"start": "2015-01-01", "end": "2023-12-31"}
    ]


def test_p1_correction_that_orphans_an_explicit_view_period_is_rejected(tmp_path):
    path = tmp_path / "log"
    rf.make(
        path,
        jf.declarations() + [rf.view_event(period={"start": "2022-03-01", "end": "2022-06-30"})],
    )
    item = holdout_correction({"start": "2030-01-01", "end": "2030-12-31"})
    assert rf.code_of(path, item) == "correction_breaks_dependent"
    ok = holdout_correction({"start": "2022-05-01", "end": "2023-12-31"})
    rf.add(path, ok)  # still overlaps the explicit view period


def test_p1_ancestor_holdout_correction_does_not_reset_the_destination(tmp_path):
    path = tmp_path / "log"
    rf.cross_family_journal(path, DAY)
    assert holdouts(path, "f2")["ho-f2"]["freshness"] == "used"
    rf.add(path, holdout_correction({"start": "2030-01-01", "end": "2030-12-31"}))
    ho = holdouts(path, "f2")["ho-f2"]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1


# ---------------------------------------------------------------------------
# P2-1 an unscored trial's open period is unknown, not a difference
# ---------------------------------------------------------------------------


def open_period_journal(path, second_runs=()):
    a, run_a = jf.trial_and_run(1)
    b, _ = jf.trial_and_run(2)
    b["payload"]["params"] = a["payload"]["params"]
    for trial in (a, b):
        del trial["payload"]["data_period"]
        del trial["payload"]["data_fingerprint"]
    extra = []
    for status in second_runs:
        run = jf.trial_and_run(2)[1]
        run["payload"].update(status=status, run_id="BT-2026.05:f2")
        run["payload"].pop("metrics")
        run["payload"].pop("sharpe")
        extra.append(run)
    rf.make(path, jf.declarations() + [a, run_a, b] + extra)


def selection():
    sel = next(e for e in jf.ten_variant() if e["type"] == "selection_made")
    sel["payload"].update(
        candidate_trial_ids=["t01", "t02"], selected_trial_id="t01", selected_run_id="BT-2026.05:r1"
    )
    return sel


@pytest.mark.parametrize("second_runs", [(), ("failed_pre_score",)])
def test_p2_unscored_open_trial_does_not_block_a_selection(tmp_path, second_runs):
    path = tmp_path / "log"
    open_period_journal(path, second_runs)
    rf.add(path, selection())


# ---------------------------------------------------------------------------
# P2-2 final-state invariants after a correction
# ---------------------------------------------------------------------------


def test_p2_correcting_an_earlier_run_to_scored_is_rejected(tmp_path):
    path = tmp_path / "log"
    trial, first = jf.trial_and_run(1)
    failed = json.loads(json.dumps(first))
    failed["event_id"] = "ev-run-f"
    failed["payload"].update(run_id="BT-f", status="failed_pre_score")
    failed["payload"].pop("metrics")
    failed["payload"].pop("sharpe")
    rf.make(path, jf.declarations() + [trial, failed, first])
    item = corrected(failed, "fix-f")
    item["payload"] = json.loads(json.dumps(first["payload"]))
    item["payload"]["run_id"] = "BT-f"
    assert rf.code_of(path, item) == "correction_breaks_dependent"


def test_p2_correcting_a_revision_into_a_second_root_is_rejected(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.declarations() + jf.branch_events())
    item = corrected(jf.declarations()[4], "fix-r1")
    item["payload"]["hypothesis_id"] = jf.BRANCH
    assert rf.code_of(path, item) == "correction_breaks_dependent"


def test_p2_correction_that_creates_unclassified_variation_in_a_selection(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    item = corrected(jf.trial_and_run(2)[0], "fix-t02")
    item["payload"]["params"] = jf.trial_and_run(7)[0]["payload"]["params"]
    item["payload"]["seed"] = 5
    assert rf.code_of(path, item) == "correction_breaks_dependent"


def test_p2_validate_checks_the_final_state(tmp_path, monkeypatch):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant() + rf.second_family() + rf.second_family_hypothesis_events()[2:])
    monkeypatch.setattr(rules, "_check_dependents", lambda *a, **k: None)
    item = corrected(jf.trial_and_run(7)[0], "fix-7")
    item["payload"]["revision_id"] = "r-b"
    rf.add(path, item)
    monkeypatch.undo()
    codes = [v["code"] for v in store.validate_journal(str(path))["rule_violations"]]
    assert "reference_other_family" in codes


def test_p2_validate_is_clean_on_the_ten_variant_story(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    assert store.validate_journal(str(path))["rule_violations"] == []


# ---------------------------------------------------------------------------
# P2-3 symmetric pools across pivot links
# ---------------------------------------------------------------------------

H2 = {"start": "2024-07-01", "end": "2024-12-31"}


def sibling_pool_journal(path):
    child = rf.f2_hypothesis(H2, hyp="h-b", ho="ho-b")
    child[2]["payload"]["revision_id"] = "r-b"
    view = rf.view_event(view_id="vb", holdout_id="ho-b", hypothesis_id="h-b")
    view["event_id"] = "ev-view-vb"
    h3 = jf.ev(
        "hypothesis_declared",
        {
            "hypothesis_id": "h-a3",
            "family_id": jf.FAMILY,
            "name": "Third branch",
            "parent_hypothesis_id": jf.HYP,
        },
        "ev-h-a3",
    )
    ho3 = jf.ev(
        "holdout_declared",
        {
            "holdout_id": "ho-a3",
            "family_id": jf.FAMILY,
            "hypothesis_id": "h-a3",
            "role": "holdout",
            "period": H2,
        },
        "ev-ho-a3",
    )
    events = jf.declarations() + rf.second_family() + child + [rf.pivot("h-b"), view, h3, ho3]
    rf.make(path, events)


def test_p2_view_in_a_descendant_family_counts_for_a_sibling_back_in_the_source(tmp_path):
    path = tmp_path / "log"
    sibling_pool_journal(path)
    ho = holdouts(path)["ho-a3"]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1


def test_p2_unconnected_family_stays_independent(tmp_path):
    path = tmp_path / "log"
    child = rf.f2_hypothesis(H2, hyp="h-b", ho="ho-b")
    view = rf.view_event(view_id="vb", holdout_id="ho-b", hypothesis_id="h-b")
    view["event_id"] = "ev-view-vb"
    rf.make(path, jf.declarations() + rf.second_family() + child + [view])
    assert holdouts(path)["ho-2022"]["freshness"] == "fresh"


def test_p2_retracted_pivot_keeps_the_inheritance_and_says_so(tmp_path):
    path = tmp_path / "log"
    rf.cross_family_journal(path, {"start": "2023-07-01", "end": "2024-06-30"})
    rf.add(
        path,
        jf.ev("event_retracted", {}, "ev-retract", supersedes="ev-p1", correction_reason="mistake"),
    )
    ho = holdouts(path, "f2")["ho-f2"]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1
    codes = [f["code"] for f in ho["findings"]]
    assert "pivot_retracted_seen_periods_kept" in codes


# ---------------------------------------------------------------------------
# P2-4 batch coverage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scope_first", [True, False])
def test_p2_runs_in_the_same_batch_as_the_complete_declaration_are_covered(tmp_path, scope_first):
    path = tmp_path / "log"
    decl = jf.declarations()
    clock = jf.FakeClock(step=0)
    store.init_journal(str(path), "jr", "T", clock=clock)
    store.write_events(
        str(path), [decl[0], decl[2], decl[3], decl[4]], capture="contemporaneous", clock=clock
    )
    runs = jf.trial_and_run(1)
    for item in runs:
        item.pop("occurred_at")
    scope = json.loads(json.dumps(decl[1]))
    scope.pop("occurred_at")
    batch = [scope] + runs if scope_first else runs + [scope]
    store.write_events(str(path), batch, capture="retrospective_import", clock=clock)
    counts = rf.family(rf.snap(path))["counts"]
    assert counts["history_completeness"] == "complete" and counts["scored_trials"] == 1


def test_p2_run_in_a_later_batch_still_contradicts(tmp_path):
    path = tmp_path / "log"
    clock = jf.FakeClock(step=0)
    rf.make(path, jf.declarations(), clock=clock)
    runs = jf.trial_and_run(1)
    for item in runs:
        item.pop("occurred_at")
    store.write_events(str(path), runs, capture="retrospective_import", clock=clock)
    assert rf.family(rf.snap(path))["counts"]["history_completeness"] == "partial"


# ---------------------------------------------------------------------------
# Nits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key,sensitive",
    [
        ("pass", True),
        ("pwd", True),
        ("passwd", True),
        ("passphrase", True),
        ("db_pwd", True),
        ("user.pass", True),
        ("bypass", False),
        ("compass", False),
        ("passes", False),
        ("lookback", False),
    ],
)
def test_nit_password_like_keys(key, sensitive):
    import journal_redact as redact

    assert redact.is_sensitive_key(key) is sensitive


def test_nit_family_scoped_entity_queries_reject_other_families(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant() + rf.second_family())
    journal = store.read_journal(str(path))
    for kwargs in ({"trial": "t01"}, {"hypothesis": jf.HYP}):
        with pytest.raises(Rejected) as exc:
            views.run_query(journal, family="f2", **kwargs)
        assert exc.value.code == "family_mismatch"
        views.run_query(journal, family=jf.FAMILY, **kwargs)
    assert rf.cli(path, "query", "--family", "f2", "--trial", "t01").returncode == 2


def test_nit_append_to_an_empty_log_is_a_store_error(tmp_path):
    (tmp_path / "events.jsonl").touch()
    event = json.dumps(jf.ev("note", {"note_id": "n1", "text": "x"})).encode()
    proc = rf.cli(tmp_path, "append", "--event", "-", data=event)
    assert proc.returncode == 1 and b"journal_not_initialized" in proc.stderr
    proc = rf.cli(tmp_path, "validate")
    assert proc.returncode == 1 and b"journal_not_initialized" in proc.stderr


def test_corrected_view_resolves_moved_holdout_at_each_version(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    moved = {"start": "2030-01-01", "end": "2030-12-31"}
    rf.add(path, holdout_correction(moved))
    view = next(e for e in jf.ten_variant() if e["event_id"] == "ev-view-v1")
    rf.add(path, corrected(view, "fix-v1"))
    rf.add(path, new_holdout(moved))
    assert holdouts(path)["ho-new"]["freshness"] == "used"
    assert rf.family(rf.snap(path))["seen_periods"]["periods"] == [
        {"start": "2015-01-01", "end": "2023-12-31"},
        moved,
    ]
