"""Envelope, payload validation, IDs, corrections, graph rules and counting rules."""

import json

import journal_fixtures as jf
import journal_io
import journal_model as model
import journal_store as store
import journal_views as views
import pytest
from journal_io import JsonRejected, Rejected

LATER = "2026-07-01T00:00:00Z"


@pytest.fixture()
def jdir(tmp_path):
    path = tmp_path / "j"
    jf.make_journal(path, events=jf.declarations())
    return str(path)


def put(jdir, *events, capture="contemporaneous", clock=None):
    return store.write_events(
        jdir, list(events), capture=capture, clock=clock or jf.FakeClock(LATER)
    )


def code(jdir, *events, capture="contemporaneous"):
    with pytest.raises(Rejected) as exc:
        put(jdir, *events, capture=capture)
    return exc.value.code


def trial(tid="t01", **over):
    payload = {"trial_id": tid, "revision_id": "r1", "params": {"a": 1}, "origin": "manual"}
    payload.update(over)
    return jf.ev("trial_registered", payload, "ev-" + tid)


def run(rid, tid="t01", status="scored", **over):
    payload = {
        "run_id": rid,
        "trial_id": tid,
        "status": status,
        "metrics": {"cagr": 0.1},
        "data_period": {"start": "2015-01-01", "end": "2020-12-31"},
    }
    if status == "failed_pre_score":
        payload.pop("metrics")
    payload.update(over)
    return jf.ev("run_recorded", payload, "ev-" + rid.lower().replace(":", "-").replace(".", "-"))


# ---- strict input ----------------------------------------------------------


def test_strict_json_matrix():
    for bad in ('{"a": NaN}', '{"a": Infinity}', '{"a": 1, "a": 2}', "{", '{"a": 1e999}'):
        with pytest.raises(JsonRejected):
            journal_io.strict_loads(bad)
    assert journal_io.strict_loads_bytes(b"\xef\xbb\xbf{}") == {}


def test_unknown_keys_rejected(jdir):
    assert (
        code(jdir, jf.ev("note", {"note_id": "n1", "text": "x", "surprise": 1})) == "schema_invalid"
    )
    bad = jf.ev("note", {"note_id": "n1", "text": "x"})
    bad["unexpected"] = 1
    assert code(jdir, bad) == "schema_invalid"


def test_extra_object_kept_verbatim(jdir):
    put(jdir, jf.ev("note", {"note_id": "n1", "text": "x", "extra": {"subcause": "cost"}}))
    state = _state(jdir)
    assert state.ents["n1"]["payload"]["extra"] == {"subcause": "cost"}


def _state(jdir):
    from journal_state import fold

    return fold(store.read_journal(jdir).events)


def test_id_matrix(jdir):
    for bad in ("", "T_01X!", "A" * 65, "-lead", "UPPER", "sp ace"):
        assert code(jdir, trial(bad)) == "schema_invalid", bad
    put(jdir, trial("t_01"))
    assert code(jdir, trial("t-01")) == "id_conflict"  # normalized collision


def test_run_id_uses_run_rule_and_normalized_uniqueness(jdir):
    put(jdir, trial("t01"))
    put(jdir, run("BT-2026.05:r3"))
    clash = run("bt-2026.05:R3", "t01", "failed_pre_score")
    clash["event_id"] = "ev-clash"
    assert code(jdir, clash) == "id_conflict"
    assert code(jdir, run("bad id", "t01", "failed_pre_score")) == "schema_invalid"


def test_alias_and_name_collisions(jdir):
    assert (
        code(jdir, jf.ev("alias_added", {"target_id": jf.FAMILY, "alias": "Trend Tilt"}))
        == "name_conflict"
    )
    assert (
        code(
            jdir,
            jf.ev(
                "hypothesis_declared",
                {"hypothesis_id": "h-2", "family_id": jf.FAMILY, "name": "momentum hypothesis"},
            ),
        )
        == "name_conflict"
    )


def test_forward_reference_rejected(jdir):
    assert (
        code(
            jdir,
            jf.ev(
                "run_recorded", {"run_id": "r-x", "trial_id": "nope", "status": "failed_pre_score"}
            ),
        )
        == "reference_unresolved"
    )


def test_cycle_via_corrected_parent_link(jdir):
    put(
        jdir,
        jf.ev(
            "hypothesis_declared",
            {
                "hypothesis_id": "h-b",
                "family_id": jf.FAMILY,
                "name": "B",
                "parent_hypothesis_id": jf.HYP,
            },
            "ev-hb",
        ),
    )
    fix = jf.ev(
        "hypothesis_declared",
        {
            "hypothesis_id": jf.HYP,
            "family_id": jf.FAMILY,
            "name": "Momentum hypothesis",
            "parent_hypothesis_id": "h-b",
        },
        "ev-hyp-v2",
        supersedes="ev-hyp",
        correction_reason="wrong parent",
    )
    assert code(jdir, fix) == "cycle_detected"


def test_pivots_are_decision_edges_not_lineage(jdir):
    put(
        jdir,
        jf.ev(
            "hypothesis_declared",
            {"hypothesis_id": "h-b", "family_id": jf.FAMILY, "name": "B"},
            "ev-hb",
        ),
    )
    put(
        jdir,
        jf.ev(
            "pivoted",
            {
                "decision_id": "p1",
                "from_hypothesis_id": jf.HYP,
                "to_hypothesis_id": "h-b",
                "reason": "new idea",
            },
        ),
    )
    put(
        jdir,
        jf.ev(
            "pivoted",
            {
                "decision_id": "p2",
                "from_hypothesis_id": "h-b",
                "to_hypothesis_id": jf.HYP,
                "reason": "back again",
            },
        ),
    )
    state = _state(jdir)
    assert state.ancestors(jf.HYP) == ["h-b"] and state.ancestors("h-b") == [
        jf.HYP
    ]  # terminates on a loop


def test_seed_range_and_string(jdir):
    put(jdir, trial("t01", seed=2**64 - 1))
    put(jdir, trial("t02", seed="seed-abc"))
    assert code(jdir, trial("t03", seed=2**64)) == "schema_invalid"
    assert code(jdir, trial("t04", seed=True)) == "schema_invalid"


def test_integer_cap_outside_seed(jdir):
    assert code(jdir, trial("t01", params={"a": 10**13})) == "schema_invalid"


def test_strategy_version_whitespace_rejected(jdir):
    put(jdir, trial("t01"))
    assert code(jdir, run("r-a", strategy_version="v1 beta")) == "schema_invalid"
    put(jdir, run("r-b", strategy_version="v1.0.0"))


def test_metrics_lists_objects_and_bools_rejected(jdir):
    put(jdir, trial("t01"))
    for bad in ({"rows": [1, 2]}, {"nested": {"a": 1}}, {"flag": True}, {"s": "text"}):
        assert code(jdir, run("r-m", metrics=bad)) == "schema_invalid", bad
    assert code(jdir, run("r-m", metrics={f"k{i}": 1 for i in range(33)})) == "schema_invalid"


def test_scored_run_needs_metrics_and_contemporaneous_period(jdir):
    put(jdir, trial("t01"))
    bad = run("r-a")
    del bad["payload"]["metrics"]
    assert code(jdir, bad) == "schema_invalid"
    nop = run("r-b")
    del nop["payload"]["data_period"]
    assert code(jdir, nop) == "schema_invalid"
    put(jdir, nop, capture="retrospective_import")  # a legacy import may lack the period


# ---- reasons, categories and legacy rules -----------------------------------


def _rej(**over):
    payload = {
        "rejection_id": "rej-1",
        "scope": "variant",
        "target_ids": ["t01"],
        "category": "costs",
        "reason": "Turnover erased the gain",
        "reopen_criteria": ["Reconsider with lower turnover"],
    }
    payload.update(over)
    return jf.ev("variant_rejected", payload)


def test_contemporaneous_rejection_requires_reason_category_and_reopen(jdir):
    put(jdir, trial("t01"))
    assert code(jdir, _rej(reason=None)) == "missing_reason"
    assert code(jdir, _rej(reopen_criteria=[])) == "missing_reason"
    assert (
        code(jdir, _rej(category="legacy_unrecorded", reason=None, reopen_criteria=None))
        == "schema_invalid"
    )
    assert code(jdir, _rej(category="bogus")) == "schema_invalid"


def test_legacy_rejection_preserved_explicitly(jdir):
    put(jdir, trial("t01"))
    put(
        jdir,
        _rej(category="legacy_unrecorded", reason=None, reopen_criteria=None),
        capture="retrospective_import",
    )
    ent = _state(jdir).ents["rej-1"]
    assert ent["payload"]["reason"] is None and ent["payload"]["category"] == "legacy_unrecorded"
    s = views.build_snapshot(store.read_journal(jdir))
    assert s["rejection_summary"]["legacy_unrecorded"] == 1
    assert s["rejection_summary"]["items"][0]["reason"] == "reason not recorded"


def test_reopen_lifts_effect_but_keeps_history(jdir):
    put(jdir, trial("t01"))
    put(jdir, _rej())
    put(
        jdir,
        jf.ev(
            "reopened",
            {"reopen_id": "ro-1", "rejection_id": "rej-1", "criteria_met": ["turnover now lower"]},
        ),
    )
    assert (
        code(
            jdir,
            jf.ev(
                "reopened",
                {"reopen_id": "ro-2", "rejection_id": "rej-1", "criteria_met": ["again"]},
            ),
        )
        == "already_reopened"
    )
    s = views.build_snapshot(store.read_journal(jdir))
    assert s["rejection_summary"]["items"] == []


def test_exported_text_refuses_credentials_and_paths(jdir):
    put(jdir, trial("t01"))
    assert code(jdir, _rej(reason="api_key=abc123456789 leaked")) == "sensitive_text"
    home = "/" + "Users" + "/someone/notes.txt"
    assert code(jdir, _rej(reason="see " + home)) == "sensitive_text"


# ---- variation and replay rules --------------------------------------------


def test_variation_kind_required_when_seed_data_rule_or_period_changes(jdir):
    put(jdir, trial("t01", seed=1))
    assert code(jdir, trial("t02", derived_from_trial_id="t01", seed=2)) == "unclassified_variation"
    put(jdir, trial("t02", derived_from_trial_id="t01", seed=2, variation_kind="seed_robustness"))
    put(
        jdir, trial("t03", derived_from_trial_id="t01", seed=1)
    )  # a pure parameter edge needs no kind


def test_run_differs_from_trial_rejected_for_contemporaneous(jdir):
    period = {"start": "2015-01-01", "end": "2020-12-31"}
    put(jdir, trial("t01", data_period=period))
    other = {"start": "2016-01-01", "end": "2020-12-31"}
    assert code(jdir, run("r-a", data_period=other)) == "run_differs_from_trial"


def test_second_score_without_replay_rejected(jdir):
    put(jdir, trial("t01"))
    put(jdir, run("r-a"))
    assert code(jdir, run("r-b")) == "second_score_without_replay"
    put(jdir, run("r-c", status="failed_pre_score"))  # unscored attempts are always allowed
    put(jdir, run("r-d", replay_of_run_id="r-a"))


def test_replay_identical_vs_not_verified(jdir):
    fp = {"kind": "git_commit", "value": "abc1234"}
    put(jdir, trial("t01", data_fingerprint=jf.fp("d1")))
    put(jdir, run("r-a", code_fingerprint=fp, data_fingerprint=jf.fp("d1")))
    put(jdir, run("r-b", replay_of_run_id="r-a", code_fingerprint=fp, data_fingerprint=jf.fp("d1")))
    put(
        jdir,
        run(
            "r-c",
            replay_of_run_id="r-a",
            code_fingerprint=fp,
            data_fingerprint=jf.fp("d1"),
            metrics={"cagr": 0.2},
        ),
    )
    put(jdir, run("r-d", replay_of_run_id="r-a"))  # no code fingerprint: cannot be verified
    s = views.build_snapshot(store.read_journal(jdir))
    counts = s["families"][0]["counts"]
    assert counts["exact_replays"] == 1 and counts["unverified_reruns"] == 2
    assert any(f["code"] == "replay_mismatch" for f in s["findings"])


def test_selection_rejects_unclassified_variation_when_contemporaneous(jdir):
    put(jdir, trial("t01", seed=1), trial("t02", seed=2))  # same params, different seed, no kind
    put(jdir, run("r-a", "t01"))
    put(jdir, run("r-b", "t02"))
    sel = jf.ev(
        "selection_made",
        {
            "selection_id": "s1",
            "family_id": jf.FAMILY,
            "hypothesis_id": jf.HYP,
            "selected_trial_id": "t01",
            "selected_run_id": "r-a",
            "selection_rule": "best",
            "candidate_trial_ids": ["t01", "t02"],
        },
    )
    assert code(jdir, sel) == "unclassified_variation_in_selection"
    put(jdir, sel, capture="retrospective_import")  # legacy: recorded, then reported as a finding
    findings = views.build_snapshot(store.read_journal(jdir))["findings"]
    assert any(f["code"] == "unclassified_variation_in_selection" for f in findings)


# ---- hashes and writer fields -----------------------------------------------


def test_content_hash_includes_defaults_and_mismatch_rejected(jdir):
    raw = jf.ev("note", {"note_id": "n1", "text": "x"}, occurred_at="2026-05-01")
    core = model.normalize_event(raw, capture="contemporaneous", recorded_at=LATER)
    assert core["actor"] == {"kind": "unknown", "label": None}
    assert core["source"]["kind"] == "manual_entry"
    again = model.normalize_event(
        dict(raw, content_sha256=core["content_sha256"]),
        capture="contemporaneous",
        recorded_at=LATER,
    )
    assert again["content_sha256"] == core["content_sha256"]
    with pytest.raises(Rejected) as exc:
        model.normalize_event(
            dict(raw, content_sha256="0" * 64), capture="contemporaneous", recorded_at=LATER
        )
    assert exc.value.code == "content_hash_mismatch"


def test_occurred_defaults_by_capture(jdir):
    raw = jf.ev("note", {"note_id": "n1", "text": "x"})
    assert (
        model.normalize_event(raw, capture="contemporaneous", recorded_at=LATER)["occurred_at"]
        == LATER
    )
    assert (
        model.normalize_event(raw, capture="retrospective_import", recorded_at=LATER)["occurred_at"]
        is None
    )
    late = jf.ev("note", {"note_id": "n1", "text": "x"}, occurred_at="2030-01-01")
    with pytest.raises(Rejected):
        model.normalize_event(late, capture="contemporaneous", recorded_at=LATER)


def test_writer_fields_in_input_are_dropped_and_capture_cannot_be_set(jdir):
    raw = jf.ev("note", {"note_id": "n1", "text": "x"})
    raw.update(
        {
            "seq": 99,
            "capture": "contemporaneous",
            "recorded_at": "1999-01-01T00:00:00Z",
            "line_sha256": "x",
            "prev_line_sha256": "y",
            "batch": {},
        }
    )
    put(jdir, raw, capture="retrospective_import")
    last = store.read_journal(jdir).events[-1]
    assert (
        last["capture"] == "retrospective_import"
        and last["seq"] != 99
        and last["recorded_at"] == LATER
    )


def test_hash_chain_fields_present(jdir):
    events = store.read_journal(jdir).events
    assert events[0]["prev_line_sha256"] == "0" * 64
    for a, b in zip(events, events[1:]):
        assert b["prev_line_sha256"] == a["line_sha256"]
    json.dumps(events[0])


def test_effective_trials_estimate_gets_writer_base_count(jdir):
    put(jdir, trial("t01"))
    put(jdir, run("r-a"))
    put(
        jdir,
        jf.ev(
            "effective_trials_estimated",
            {
                "estimate_id": "est1",
                "family_id": jf.FAMILY,
                "value": 1.5,
                "method": "user supplied judgement",
            },
        ),
    )
    assert _state(jdir).ents["est1"]["payload"]["base_trial_count"] == 1
    assert (
        code(
            jdir,
            jf.ev(
                "effective_trials_estimated",
                {"estimate_id": "est2", "family_id": jf.FAMILY, "value": 0.5, "method": "x"},
            ),
        )
        == "schema_invalid"
    )
    assert (
        code(
            jdir,
            jf.ev(
                "effective_trials_estimated",
                {"estimate_id": "est3", "family_id": jf.FAMILY, "value": 2, "method": "m" * 201},
            ),
        )
        == "schema_invalid"
    )


def test_revision_requires_change_with_parent_and_full_before_after(jdir):
    body = jf.content()
    missing = jf.ev(
        "revision_declared",
        {
            "revision_id": "r-x",
            "hypothesis_id": jf.HYP,
            "parent_revision_id": "r1",
            "content": body,
        },
    )
    assert code(jdir, missing) == "missing_reason"
    orphan = jf.ev(
        "revision_declared", {"revision_id": "r-y", "hypothesis_id": jf.HYP, "content": body}
    )
    assert code(jdir, orphan) == "missing_parent"


def test_batch_cap_constant():
    assert model.MAX_BATCH == 12_000


def test_first_scored_run_binds_later_runs_when_trial_declares_nothing(jdir):
    put(jdir, trial("t01"), run("r-a"))
    other = {"start": "2016-01-01", "end": "2020-12-31"}
    replay = run("r-b", data_period=other, replay_of_run_id="r-a")
    assert code(jdir, replay) == "run_differs_from_trial"
    same = run("r-c", replay_of_run_id="r-a")
    put(jdir, same)
