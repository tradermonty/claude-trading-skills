"""Proposed regression tests for tradermonty/claude-trading-skills #1086.

Run from the repository root with python -m pytest -q test_pr1086_review.py.
Test data is synthetic. Only pytest temporary directories are used for journals.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

for root in (Path.cwd(), *Path(__file__).resolve().parents):
    scripts = root / "skills" / "strategy-research-journal" / "scripts"
    if (scripts / "tests" / "journal_fixtures.py").is_file():
        sys.path[:0] = [str(scripts / "tests"), str(scripts)]
        break
else:
    raise RuntimeError("Run from the repository root.")

import journal_fixtures as jf
import journal_io as io
import journal_store as store
import journal_views as views


def command(path, mode, *args, data=None):
    return subprocess.run(
        [sys.executable, str(scripts / "journal.py"), mode, "--journal", str(path), *args],
        capture_output=True,
        input=data,
        timeout=20,
    )


def initialize(path, events):
    return jf.make_journal(path, events, one_by_one=False)


def append(path, event):
    return command(path, "append", "--event", "-", data=json.dumps(event).encode())


def snapshot(path, family=None):
    return views.build_snapshot(store.read_journal(path), family=family)


def view_event():
    return next(e for e in jf.ten_variant() if e["type"] == "holdout_viewed")


def pivot():
    return jf.ev(
        "pivoted",
        dict(
            decision_id="p1",
            from_hypothesis_id=jf.HYP,
            to_hypothesis_id=jf.BRANCH,
            reason="Try a new mechanism",
        ),
        "ev-p1",
    )


def other_family():
    events = jf.declarations()[:2]
    events[0]["payload"].update(family_id="f2", name="Reversal", mechanism="Reversal")
    events[0]["event_id"] = "ev-f2"
    events[1]["payload"]["family_id"] = "f2"
    events[1]["event_id"] = "ev-scope-f2"
    return events


def test_r01_competing_initializers_cannot_replace_committed_events(tmp_path, monkeypatch):
    path = tmp_path / "log"
    real_lock = store.journal_lock

    def before_first_lock(*args, **kwargs):
        monkeypatch.setattr(store, "journal_lock", real_lock)
        store.init_journal(path, "first", "First writer")
        store.write_events(
            path, [jf.ev("note", {"note_id": "n1", "text": "Keep me"})], capture="contemporaneous"
        )
        return real_lock(*args, **kwargs)

    # Another writer initializes and appends just before the slow writer takes the lock.
    monkeypatch.setattr(store, "journal_lock", before_first_lock)
    try:
        store.init_journal(path, "slow", "Slow writer")
    except io.Rejected as exc:
        assert exc.code == "journal_exists"
    journal = store.read_journal(path)
    assert [x["type"] for x in journal.events] == ["journal_initialized", "note"]
    assert journal.events[0]["payload"]["journal_id"] == "first"


def test_r02_oversized_stdin_must_not_commit_a_valid_prefix(tmp_path):
    path = tmp_path / "log"
    initialize(path, [])
    before = (path / "events.jsonl").read_bytes()

    def line(i):
        item = jf.ev("note", {"note_id": f"n{i:05d}", "text": "x" * 1980})
        raw = json.dumps(item, separators=(",", ":")).encode()
        assert len(raw) <= 2047
        return raw.ljust(2047) + b"\n"

    # 8193 valid rows. The first 8192 rows end exactly at the 16 MiB cap.
    data = b"".join(line(i) for i in range(io.MAX_FILE_BYTES // 2048 + 1))
    p = command(path, "import", "--file", "-", data=data)
    assert (p.returncode, (path / "events.jsonl").read_bytes() == before) == (2, True)


def test_r03_implicit_event_key_cannot_destroy_a_trial(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.declarations() + jf.trial_and_run(1))
    p = append(path, jf.ev("alias_added", {"target_id": jf.FAMILY, "alias": "Price trend"}, "t01"))
    assert p.returncode in (0, 2)
    assert command(path, "validate").returncode == 0
    result = command(path, "snapshot", "--output-dir", str(tmp_path / "out"))
    assert result.returncode == 0, result.stderr
    assert snapshot(path)["hypotheses"][0]["trials"][0]["trial_id"] == "t01"


def test_r04_pivot_cannot_reset_seen_holdout(tmp_path):
    path = tmp_path / "log"
    child = jf.branch_events()
    child[0]["payload"].pop("parent_hypothesis_id")
    for item in child[:2]:
        item["payload"]["family_id"] = "f2"
    initialize(
        path, jf.declarations() + jf.trial_and_run(1) + [view_event()] + other_family() + child
    )
    decision = pivot()
    decision["payload"]["triggering_event_ids"] = ["ev-view-v1"]
    p = append(path, decision)
    if p.returncode == 2:
        return  # Also acceptable if cross-family pivots are explicitly unsupported.
    assert p.returncode == 0, p.stderr
    snap = snapshot(path, "f2")
    assert snap["families"][0]["holdouts"][0]["freshness"] != "fresh"
    assert snap["hypotheses"][0]["seen_periods"]["inherited"]


def test_r04_named_holdout_and_disjoint_view_are_inconsistent(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.declarations())
    item = view_event()
    item["payload"]["period"] = {"start": "2024-01-01", "end": "2024-12-31"}
    p = append(path, item)
    assert p.returncode == 2 or (
        p.returncode == 0 and snapshot(path)["families"][0]["holdouts"][0]["freshness"] != "fresh"
    )


def test_r04_same_family_pivot_after_view_flags_redesign(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.declarations() + jf.branch_events() + [view_event(), pivot()])
    ho = snapshot(path)["families"][0]["holdouts"][0]
    assert "holdout_used_for_redesign" in [item["code"] for item in ho["findings"]]


def test_r05_scope_and_undated_import_in_same_second(tmp_path):
    path = tmp_path / "log"
    clock = jf.make_journal(path, jf.declarations(), clock=jf.FakeClock(step=0))
    events = jf.trial_and_run(1)
    for e in events:
        e.pop("occurred_at")
    store.write_events(path, events, capture="retrospective_import", clock=clock)
    counts = snapshot(path)["families"][0]["counts"]
    assert counts["history_completeness"] == "partial"
    assert counts["budget"]["remaining"] is None


def trial_context(path):
    a, run_a = jf.trial_and_run(1)
    b, run_b = jf.trial_and_run(2)
    b["payload"]["params"] = a["payload"]["params"]
    for trial in (a, b):
        del trial["payload"]["data_period"]
        del trial["payload"]["data_fingerprint"]
    run_b["payload"]["data_period"]["start"] = "2016-01-01"
    initialize(path, jf.declarations() + [a, run_a, b, run_b])
    return a["payload"]["params"]


def test_r06_selection_checks_actual_run_period(tmp_path):
    path = tmp_path / "log"
    trial_context(path)
    s = next(e for e in jf.ten_variant() if e["type"] == "selection_made")
    s["payload"].update(
        candidate_trial_ids=["t01", "t02"], selected_trial_id="t02", selected_run_id="BT-2026.05:r2"
    )
    p = append(path, s)
    assert p.returncode == 2 and b"unclassified_variation_in_selection" in p.stderr


def test_r06_tried_query_uses_actual_run_period(tmp_path):
    path = tmp_path / "log"
    params = trial_context(path)
    p = command(
        path,
        "query",
        "--tried-params",
        "-",
        "--data-period",
        "2015-01-01..2021-12-31",
        data=json.dumps(params).encode(),
    )
    assert p.returncode == 0
    assert [m["trial_id"] for m in json.loads(p.stdout)["matches"]["exact"]] == ["t01"]


def test_r07_repeat_import_with_computed_estimate_count(tmp_path):
    path = tmp_path / "log"
    initialize(path, [])
    est = jf.ev(
        "effective_trials_estimated",
        {"estimate_id": "estim", "family_id": jf.FAMILY, "value": 1.5, "method": "manual"},
        "estimate",
    )
    events = (
        jf.declarations() + jf.trial_and_run(1) + jf.trial_and_run(2) + [est] + jf.trial_and_run(3)
    )
    data = json.dumps(events).encode()
    assert command(path, "import", "--file", "-", data=data).returncode == 0
    before = (path / "events.jsonl").read_bytes()
    p = command(path, "import", "--file", "-", data=data)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["duplicates_skipped"] == len(events)
    assert (path / "events.jsonl").read_bytes() == before


def test_r08_fix_original_ticket_after_replay(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.ten_variant())
    item = jf.trial_and_run(7)[1]
    item.update(event_id="fix-seven", supersedes="ev-run-7", correction_reason="Ticket typo")
    item["payload"]["ticket_id"] = "TKT-990"
    p = append(path, item)
    assert p.returncode == 0, p.stderr
    assert snapshot(path)["families"][0]["counts"]["exact_replays"] == 1


def test_r08_fix_root_revision_after_second_revision(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.ten_variant())
    item = jf.declarations()[4]
    item.update(event_id="fix-r1", supersedes="ev-r1", correction_reason="Fix punctuation")
    item["payload"]["content"]["hypothesis"] += "."
    p = append(path, item)
    assert p.returncode == 0, p.stderr


def test_r08_cannot_silently_move_selected_trial_out_of_family(tmp_path):
    path = tmp_path / "log"
    hyp, ho, rev = jf.declarations()[2:5]
    hyp.update(event_id="ev-hyp-b")
    hyp["payload"].update(family_id="f2", hypothesis_id="hyp-b", name="Reversal hypothesis")
    ho.update(event_id="ev-ho-b")
    ho["payload"].update(family_id="f2", hypothesis_id="hyp-b", holdout_id="ho-b")
    rev.update(event_id="ev-r-b")
    rev["payload"].update(
        revision_id="r-b", hypothesis_id="hyp-b", content=jf.content(holdout="ho-b")
    )
    initialize(path, jf.ten_variant() + other_family() + [hyp, ho, rev])
    item = jf.trial_and_run(7)[0]
    item.update(event_id="fix-7", supersedes="ev-t07", correction_reason="Wrong version")
    item["payload"]["revision_id"] = "r-b"
    p = append(path, item)
    if p.returncode == 2:
        return
    assert p.returncode == 0, p.stderr
    # An accepted change must at least invalidate the old cross-family selection.
    snap = snapshot(path)
    trial = next(t for h in snap["hypotheses"] for t in h["trials"] if t["trial_id"] == "t07")
    assert trial["status"] != "selected" or store.validate_journal(path)["rule_violations"]


@pytest.mark.parametrize("mode", ["rejected", "tried"])
def test_r09_unknown_family_never_returns_unrelated_rows(tmp_path, mode):
    path = tmp_path / "log"
    initialize(path, jf.ten_variant())
    args = ["--rejected", "--category", "costs"] if mode == "rejected" else ["--tried-params", "-"]
    data = json.dumps(jf.trial_and_run(1)[0]["payload"]["params"]).encode()
    p = command(path, "query", "--family", "typo", *args, data=data)
    assert p.returncode == 2, p.stdout


def test_r09_snapshot_honors_family_scope(tmp_path):
    path = tmp_path / "log"
    block = jf.ev(
        "family_blocked",
        dict(block_id="b2", family_id="f2", blocker="Data missing", category="risk"),
    )
    question = jf.ev(
        "question_opened", dict(question_id="q2", text="Check second family", target_id="f2")
    )
    initialize(path, jf.ten_variant() + other_family() + [block, question])
    snap = snapshot(path, jf.FAMILY)
    assert "b2" not in [b["entity_id"] for b in snap["blockers"]]
    assert snap["next_question"]["detail"] != "q2"


def test_r09_family_timeline_includes_its_decisions_and_views(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.ten_variant())
    types = {e["type"] for e in snapshot(path, jf.FAMILY)["timeline"]}
    assert {"holdout_viewed", "selection_made", "variant_rejected"} <= types


def test_r10_date_in_trial_id_can_be_queried(tmp_path):
    path = tmp_path / "log"
    t, run = jf.trial_and_run(1)
    tid = "trial-20261216"
    t["payload"]["trial_id"] = run["payload"]["trial_id"] = tid
    initialize(path, jf.declarations() + [t, run])
    p = command(path, "query", "--trial", tid, "--include-params")
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["trial"]["params"] == t["payload"]["params"]


def test_r10_nested_sensitive_param_is_masked(tmp_path):
    path = tmp_path / "log"
    t, run = jf.trial_and_run(1)
    marker = "FictionalMarkerXYZ"
    t["payload"]["params"] = {"provider": {"api_key": marker}, "lookback": 42}
    initialize(path, jf.declarations() + [t, run])
    p = command(path, "query", "--trial", "t01", "--include-params")
    assert p.returncode == 0
    assert marker.encode() not in p.stdout
    assert json.loads(p.stdout)["trial"]["params"]["lookback"] == 42


def test_r11_empty_file_is_not_a_valid_journal(tmp_path):
    (tmp_path / "events.jsonl").touch()
    p = command(tmp_path, "validate")
    assert p.returncode != 0, p.stdout


def test_control_normal_journal(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.ten_variant())
    counts = snapshot(path)["families"][0]["counts"]
    assert (counts["scored_trials"], counts["attempted_runs"], counts["exact_replays"]) == (
        10,
        11,
        1,
    )


def test_control_unseen_holdout(tmp_path):
    path = tmp_path / "log"
    initialize(path, jf.declarations())
    assert snapshot(path)["families"][0]["holdouts"][0]["freshness"] == "fresh"


def test_control_regular_reimport(tmp_path):
    path = tmp_path / "log"
    initialize(path, [])
    data = json.dumps(jf.declarations()).encode()
    p = command(path, "import", "--file", "-", data=data)
    assert p.returncode == 0
    q = command(path, "import", "--file", "-", data=data)
    assert q.returncode == 0
    assert json.loads(q.stdout)["duplicates_skipped"] == len(jf.declarations())
