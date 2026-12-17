"""Fifth-round review fixes for PR #1086: retraction never cuts lineage; overreach is visible."""

import journal_fixtures as jf
import journal_redact as redact
import journal_rules as rules
import pytest
import test_review_fixes as rf
import test_review_round3 as r3
import test_review_round4 as r4

B_PERIOD = {"start": "2023-07-01", "end": "2024-06-30"}


def hyp(hid, fam, name):
    return jf.ev(
        "hypothesis_declared",
        {"hypothesis_id": hid, "family_id": fam, "name": name},
        "ev-" + hid,
    )


def family6():
    fam = rf.second_family("f6")
    fam[0]["payload"]["name"] = "Junk family"
    return fam + [hyp("h-j1", "f6", "Junk one"), hyp("h-j2", "f6", "Junk two")]


def bridge_journal(path):
    events = (
        jf.ten_variant()
        + rf.second_family()
        + rf.f2_hypothesis(B_PERIOD, hyp="h-b", ho="ho-b")
        + family6()
        + [hyp("h-xb", jf.FAMILY, "Bridge")]
        + [rf.pivot("h-xb", decision_id="p1"), rf.pivot("h-b", decision_id="p2", from_hyp="h-xb")]
    )
    rf.make(path, events)
    assert r3.holdouts(path, "f2")["ho-b"]["freshness"] == "used"


def retract(event_id, new_id):
    return jf.ev("event_retracted", {}, new_id, supersedes=event_id, correction_reason="oops")


def break_the_chain(path):
    for decision, new_id, frm, to in (
        ("p1", "fix-p1", jf.HYP, "h-j1"),
        ("p2", "fix-p2", "h-j2", "h-b"),
    ):
        item = rf.corrected(rf.pivot(to, decision_id=decision, from_hyp=frm), new_id)
        item["payload"]["from_hypothesis_id"] = frm
        item["payload"]["to_hypothesis_id"] = to
        rf.add(path, item)


def test_p1_bridge_retraction_never_cuts_the_lineage(tmp_path, monkeypatch):
    path = tmp_path / "log"
    bridge_journal(path)
    break_the_chain(path)
    assert r3.holdouts(path, "f2")["ho-b"]["freshness"] == "used"
    try:
        rf.add(path, retract("ev-h-xb", "retract-xb"))
    except Exception:  # refused is acceptable, checked below
        pass
    assert r3.holdouts(path, "f2")["ho-b"]["freshness"] == "used"


def test_p1_retracting_a_referenced_hypothesis_is_refused(tmp_path):
    path = tmp_path / "log"
    bridge_journal(path)
    break_the_chain(path)
    assert rf.code_of(path, retract("ev-h-xb", "retract-xb")) == "retraction_has_dependents"


def test_p1_lineage_walks_retracted_hypotheses(tmp_path, monkeypatch):
    path = tmp_path / "log"
    bridge_journal(path)
    break_the_chain(path)
    monkeypatch.setattr(rules, "_check_retraction_edges", lambda *a, **k: None)
    rf.add(path, retract("ev-h-xb", "retract-xb"))
    assert r3.holdouts(path, "f2")["ho-b"]["freshness"] == "used"


def test_p1_retracting_an_unreferenced_hypothesis_is_fine(tmp_path):
    path = tmp_path / "log"
    bridge_journal(path)
    rf.add(path, retract("ev-h-j2", "retract-j2"))


# ---------------------------------------------------------------------------
# P2 the overreach is visible
# ---------------------------------------------------------------------------


def test_p2_o1_a_misfiled_trial_keeps_marking_the_old_family_and_says_why(tmp_path):
    path = tmp_path / "log"
    trial, run = r4.trial_2026(11, "r1")
    r4.base(path, [trial, run])
    fix = rf.corrected(trial, "fix-t11")
    fix["payload"]["revision_id"] = "r-junk"
    rf.add(path, fix)
    ho = r3.holdouts(path)["ho-26"]
    assert ho["freshness"] == "used"
    assert "membership_corrected_seen_periods_kept" in r3.codes(ho)


@pytest.mark.parametrize("idx,field,value", [(1, "hypothesis_id", "h-z"), (0, "family_id", "f3")])
def test_p2_o2_o3_misfiled_revision_or_hypothesis_say_why(tmp_path, idx, field, value):
    path = tmp_path / "log"
    events = r4.y_events()
    r4.base(path, events)
    fix = rf.corrected(events[idx], "fix-" + field)
    fix["payload"][field] = value
    rf.add(path, fix)
    assert "membership_corrected_seen_periods_kept" in r3.codes(r3.holdouts(path)["ho-26"])


def test_p2_pivot_typo_marks_the_wrong_target_and_says_why(tmp_path):
    path = tmp_path / "log"
    r3.pivot_journal(path)
    item = rf.corrected(rf.pivot("h-b"), "fix-p1")
    item["payload"]["to_hypothesis_id"] = "h-junk"
    rf.add(path, item)
    junk = r3.holdouts(path, "f3")["ho-junk"]
    assert "pivot_corrected_seen_periods_kept" in r3.codes(junk)
    assert junk["freshness"] == "used"


def test_p2_docs_state_the_conservative_choice_and_the_remedy():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "references/holdout-protection.md").read_text()
    assert "time-blind" in text
    assert "declare a new holdout or family" in text


@pytest.mark.parametrize(
    "key", ["max_new_tokens", "tokens_per_second", "tokenization", "secretariat"]
)
def test_nit_more_allowlisted_keys(key):
    assert redact.is_sensitive_key(key) is False


def test_nit_secret_santa_stays_masked():
    assert redact.is_sensitive_key("secret_santa") is True
