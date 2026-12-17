"""Issue #1077 acceptance rows 1, 2 and 4 (journal part), in the order of the plan table."""

import json
import subprocess
import sys
from pathlib import Path

import journal_fixtures as jf
import journal_store as store
import journal_views as views
import pytest
from journal_io import Rejected, StoreError

SCRIPTS = Path(__file__).resolve().parents[1]


@pytest.fixture()
def jdir(tmp_path):
    path = tmp_path / "journal"
    jf.make_journal(path)
    return str(path)


def snap(jdir, **kw):
    return views.build_snapshot(store.read_journal(jdir), **kw)


def family(snapshot, fid=jf.FAMILY):
    return next(f for f in snapshot["families"] if f["family_id"] == fid)


def append(jdir, event, clock=None, capture="contemporaneous"):
    return store.write_events(
        jdir, [event], capture=capture, clock=clock or jf.FakeClock("2026-07-01T00:00:00Z")
    )


# ---- Row 1 -----------------------------------------------------------------


def test_ten_variant_counts(jdir):
    s = snap(jdir)
    counts = family(s)["counts"]
    assert counts["scored_trials"] == 10  # ten measured variants
    assert counts["attempted_runs"] == 11  # plus the extra replay run
    assert counts["exact_replays"] == 1
    assert counts["discarded_variants"] == 9
    assert s["rejection_summary"]["by_category"] == {
        "costs": 3,
        "no_benefit": 2,
        "risk": 2,
        "redundancy": 1,
        "inconclusive": 1,
    }
    assert sum(s["rejection_summary"]["by_category"].values()) == 9
    hyp = next(h for h in s["hypotheses"] if h["hypothesis_id"] == jf.HYP)
    r2 = next(r for r in hyp["revisions"] if r["revision_id"] == "r2")
    assert r2["diff_from_parent"]["triggering_event_ids"] == ["ev-view-v1"]
    assert r2["diff_from_parent"]["after_holdout_seen"] == "yes"
    ho = next(h for h in family(s)["holdouts"] if h["holdout_id"] == "ho-2022")
    assert ho["access_count_journal"] == 1


def test_restart_same_snapshot_bytes(jdir, tmp_path):
    out1, out2 = tmp_path / "o1", tmp_path / "o2"
    cmd = [sys.executable, str(SCRIPTS / "journal.py"), "snapshot", "--journal", jdir]
    for out in (out1, out2):
        subprocess.run(cmd + ["--output-dir", str(out)], check=True, capture_output=True)
    first = sorted(out1.iterdir())
    assert [p.name for p in first] == [p.name for p in sorted(out2.iterdir())]
    assert len(first) == 2
    for p in first:
        assert p.read_bytes() == (out2 / p.name).read_bytes()
    in_process = views.snapshot_json_bytes(snap(jdir))
    json_file = next(p for p in first if p.suffix == ".json")
    assert json_file.read_bytes() == in_process


def test_reimport_idempotent(jdir, tmp_path):
    fresh = tmp_path / "fresh"
    jf.make_journal(fresh, events=[])
    src = jf.ten_variant()
    clock = jf.FakeClock("2026-07-01T00:00:00Z")
    first = store.write_events(str(fresh), src, capture="retrospective_import", clock=clock)
    assert len(first["appended"]) == len(src)
    before = (fresh / "events.jsonl").read_bytes()
    again = store.write_events(str(fresh), src, capture="retrospective_import", clock=clock)
    assert again["appended"] == [] and again["duplicates_skipped"] == len(src)
    # the journal's own log fed back through import is also a no-op
    own = [json.loads(line) for line in (fresh / "events.jsonl").read_text().splitlines()]
    third = store.write_events(str(fresh), own, capture="retrospective_import", clock=clock)
    assert third["appended"] == [] and third["duplicates_skipped"] == len(own)
    assert (fresh / "events.jsonl").read_bytes() == before


def test_conflicting_event_id_rejected(jdir):
    before = Path(jdir, "events.jsonl").read_bytes()
    bad = jf.ev(
        "family_declared",
        {"family_id": "other-family", "name": "Other", "mechanism": "other mechanism"},
        "ev-family",
    )
    with pytest.raises(Rejected) as exc:
        append(jdir, bad)
    assert exc.value.code == "conflicting_event_id"
    assert Path(jdir, "events.jsonl").read_bytes() == before


def test_failed_pre_score_counts(jdir):
    before = family(snap(jdir))["counts"]
    failed = jf.ev(
        "run_recorded",
        {
            "run_id": "BT-2026.05:fail1",
            "trial_id": "t03",
            "status": "failed_pre_score",
            "failure_note": "data feed timed out before scoring",
        },
    )
    append(jdir, failed)
    after = family(snap(jdir))["counts"]
    assert after["attempted_runs"] == before["attempted_runs"] + 1
    assert after["failed_attempts"] == before["failed_attempts"] + 1
    for key in before:
        if key not in ("attempted_runs", "failed_attempts"):
            assert after[key] == before[key], key


def test_alias_query_sees_full_history(jdir):
    by_id = views.run_query(store.read_journal(jdir), family=jf.FAMILY)
    by_alias = views.run_query(store.read_journal(jdir), family="trend-tilt")
    assert by_alias["family"]["counts"] == by_id["family"]["counts"]
    assert by_alias["family"]["family_id"] == jf.FAMILY


def test_run_id_manifest_regex(jdir):
    ok = jf.trial_and_run(11)
    append(jdir, ok[0])
    append(jdir, ok[1])  # BT-2026.05:r11
    clash = dict(ok[1])
    clash["payload"] = dict(ok[1]["payload"], run_id="bt-2026.05:R11")
    clash["event_id"] = "ev-clash"
    with pytest.raises(Rejected) as exc:
        append(jdir, clash)
    assert exc.value.code == "id_conflict"


# ---- Row 2 -----------------------------------------------------------------


def _correct_rejection(jdir, clock):
    new = jf.ev(
        "variant_rejected",
        {
            "rejection_id": "rej-t01",
            "scope": "variant",
            "target_ids": ["t01"],
            "category": "risk",
            "reason": "Reclassified: the drawdown breached the limit",
            "reopen_criteria": ["Reconsider with a lower leverage cap"],
        },
        "ev-rej-t01-v2",
        supersedes="ev-rej-t01",
        correction_reason="The first category was a mistake",
    )
    return store.write_events(jdir, [new], capture="contemporaneous", clock=clock)


def _rej(snapshot, rid="rej-t01"):
    return next(r for r in snapshot["rejection_summary"]["items"] if r["rejection_id"] == rid)


def test_snapshot_before_correction_shows_original(jdir):
    before_ts = store.read_journal(jdir).events[-1]["recorded_at"]
    _correct_rejection(jdir, jf.FakeClock("2026-07-01T00:00:00Z"))
    early = snap(jdir, as_of=before_ts)
    late = snap(jdir)
    assert _rej(early)["category"] == "costs"
    assert "Rejected on costs" in _rej(early)["reason"]
    assert _rej(late)["category"] == "risk"
    assert late["corrections"][0]["supersedes"] == "ev-rej-t01"
    assert late["corrections"][0]["reason"] == "The first category was a mistake"
    assert early["corrections"] == []


def test_correction_chain_and_retraction(jdir):
    clock = jf.FakeClock("2026-07-01T00:00:00Z")
    _correct_rejection(jdir, clock)
    with pytest.raises(Rejected) as exc:  # the old head was already superseded
        store.write_events(
            jdir,
            [
                jf.ev(
                    "variant_rejected",
                    {
                        "rejection_id": "rej-t01",
                        "scope": "variant",
                        "target_ids": ["t01"],
                        "category": "costs",
                        "reason": "again",
                        "reopen_criteria": ["x"],
                    },
                    supersedes="ev-rej-t01",
                    correction_reason="second try",
                )
            ],
            capture="contemporaneous",
            clock=clock,
        )
    assert exc.value.code == "conflicting_correction"
    retract = {
        "type": "event_retracted",
        "payload": {},
        "supersedes": "ev-rej-t01-v2",
        "correction_reason": "Entered in error",
    }
    store.write_events(jdir, [retract], capture="contemporaneous", clock=clock)
    late = snap(jdir)
    assert all(r["rejection_id"] != "rej-t01" for r in late["rejection_summary"]["items"])
    assert family(late)["counts"]["discarded_variants"] == 8
    assert any(c["type"] == "event_retracted" for c in late["corrections"])


def test_retraction_with_dependents_rejected(jdir):
    retract = {
        "type": "event_retracted",
        "payload": {},
        "supersedes": "ev-t01",
        "correction_reason": "wrong trial",
    }
    with pytest.raises(Rejected) as exc:
        append(jdir, retract)
    assert exc.value.code == "retraction_has_dependents"


def test_backdated_record_excluded_from_as_of(jdir):
    cutoff = store.read_journal(jdir).events[-1]["recorded_at"]
    late = jf.ev(
        "note",
        {"note_id": "n-late", "text": "recorded late but dated long ago"},
        occurred_at="2020-01-01",
    )
    append(jdir, late)
    early = snap(jdir, as_of=cutoff)
    full = snap(jdir)
    assert early["excluded_later_records"] == 1
    assert full["excluded_later_records"] == 0
    assert all(t["type"] != "note" for t in early["timeline"])
    row = next(t for t in full["timeline"] if t["type"] == "note")
    assert row["flags"]["backdated"] is True


def test_revision_diff_classes_and_predeclaration(jdir):
    d = views.build_diff(store.read_journal(jdir), "r1", "r2")
    assert d["classes"] == ["evaluation_protocol", "objective"] or d["classes"] == ["objective"]
    assert "objective" in d["classes"]
    assert d["after_results_seen"] == "yes" and d["after_holdout_seen"] == "yes"
    assert d["to"]["predeclaration"] == "after_results"
    assert d["from"]["predeclaration"] == "before_results"
    assert d["reason"].startswith("Drawdown matters")
    assert d["affected_trial_ids"][0] == "t01"
    assert d["declared_kinds"] == ["objective"]
    assert d["declared_kinds_mismatch"] == (d["classes"] != ["objective"])
    path = [c["path"] for c in d["changes"]]
    assert "objective.primary_metric" in path and "objective.direction" in path


def test_retrospective_predeclaration_is_tri_state(tmp_path):
    path = tmp_path / "j"
    jf.make_journal(path, events=jf.declarations())
    body = jf.content(objective="max_drawdown", direction="lower_is_better")
    change = {
        "reason": "legacy change",
        "triggering_event_ids": [],
        "trigger_note": "from an old notebook",
        "affected_trial_ids": [],
        "declared_kinds": ["objective"],
    }
    dated = jf.ev(
        "revision_declared",
        {
            "revision_id": "r-dated",
            "hypothesis_id": jf.HYP,
            "parent_revision_id": "r1",
            "content": body,
            "change": change,
        },
        occurred_at="2026-05-10",
    )
    undated = jf.ev(
        "revision_declared",
        {
            "revision_id": "r-undated",
            "hypothesis_id": jf.HYP,
            "parent_revision_id": "r-dated",
            "content": body,
            "change": change,
        },
    )
    store.write_events(
        str(path),
        [dated, undated],
        capture="retrospective_import",
        clock=jf.FakeClock("2026-07-01T00:00:00Z"),
    )
    s = snap(str(path))
    revs = {r["revision_id"]: r for h in s["hypotheses"] for r in h["revisions"]}
    assert revs["r-dated"]["predeclaration"] == "claimed_before_results"  # no results exist
    assert revs["r-undated"]["predeclaration"] in ("unknown", "claimed_before_results")
    assert revs["r-undated"]["capture"] == "retrospective_import"
    # a retrospective record is never labelled with the proven names
    for r in revs.values():
        if r["capture"] == "retrospective_import":
            assert r["predeclaration"] not in ("before_results", "after_results")


def test_renamed_branch_partial_overlap_flagged(jdir):
    s = snap(jdir)
    ho = next(h for h in family(s)["holdouts"] if h["holdout_id"] == "ho-2023")
    finding = next(f for f in ho["findings"] if f["code"] == "holdout_overlaps_seen_period")
    assert finding["overlap"] == [{"start": "2023-07-01", "end": "2023-12-31"}]
    assert ho["freshness"] == "used"
    assert any(f["code"] == "holdout_overlaps_seen_period" for f in s["findings"])


def test_unknown_period_view_makes_freshness_unknown(tmp_path):
    path = tmp_path / "j"
    jf.make_journal(path, events=jf.declarations())
    legacy_view = jf.ev(
        "holdout_viewed",
        {"view_id": "v-old", "purpose": "unknown", "hypothesis_id": jf.HYP},
    )
    store.write_events(
        str(path),
        [legacy_view],
        capture="retrospective_import",
        clock=jf.FakeClock("2026-07-01T00:00:00Z"),
    )
    ho = next(h for h in family(snap(str(path)))["holdouts"] if h["holdout_id"] == "ho-2022")
    assert ho["access_known"] is False
    assert ho["freshness"] != "fresh"
    assert any(f["code"] == "holdout_overlap_unknown" for f in ho["findings"])


def test_budget_overrun_recorded_and_flagged(jdir):
    for i in (11, 12, 13):
        for item in jf.trial_and_run(i):
            append(jdir, item)
    s = snap(jdir)
    budget = family(s)["counts"]["budget"]
    assert budget["declared"] == 12 and budget["used"] == 13
    assert budget["over_budget_by"] == 1 and budget["exhausted"] is True
    assert any(b["code"] == "budget_exhausted" for b in s["blockers"])
    assert family(s)["counts"]["scored_trials"] == 13  # nothing was refused


# ---- Row 4 (journal part) ---------------------------------------------------


def test_discarded_variant_does_not_block_siblings(jdir):
    s = snap(jdir)
    hyp = next(h for h in s["hypotheses"] if h["hypothesis_id"] == jf.HYP)
    status = {t["trial_id"]: t["status"] for t in hyp["trials"]}
    assert status["t01"] == "rejected" and status["t07"] == "selected"
    assert not any(
        b["scope"] in ("family", "hypothesis") for b in s["blockers"] if b["code"] == "rejection"
    )
    # an unrelated sibling rejected as a variant never appears as a family blocker
    assert not any(b["code"] in ("family_rejected", "family_blocked") for b in s["blockers"])


def test_explicit_family_block_survives(jdir):
    block = jf.ev(
        "family_blocked",
        {
            "block_id": "blk-1",
            "family_id": jf.FAMILY,
            "blocker": "Vendor data licence expired for the whole family",
            "category": "operational",
        },
    )
    append(jdir, block)
    s = snap(jdir)
    assert any(b["code"] == "family_blocked" and b["entity_id"] == "blk-1" for b in s["blockers"])


def test_torn_journal_read_excludes_fragment(jdir):
    with open(Path(jdir, "events.jsonl"), "ab") as handle:
        handle.write(b'{"partial":')
    j = store.read_journal(jdir)
    assert j.torn["fragment_bytes"] > 0
    s = views.build_snapshot(j)
    assert s["integrity"]["status"] == "torn_tail"
    with pytest.raises(StoreError):
        append(jdir, jf.ev("note", {"note_id": "n1", "text": "x"}))
