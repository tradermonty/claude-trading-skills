"""Third-round review fixes for PR #1086: holdout protection is monotonic in the log.

Once a period has been seen, no later write (correction, retraction, edit) may unsee it.
"""

import json

import journal_fixtures as jf
import journal_redact as redact
import journal_rules as rules
import journal_store as store
import pytest
import test_review_fixes as rf

B_PERIOD = {"start": "2023-07-01", "end": "2024-06-30"}
DAY = {"start": "2022-01-01", "end": "2023-12-31"}


def holdouts(path, fam=jf.FAMILY):
    return {h["holdout_id"]: h for h in rf.family(rf.snap(path), fam)["holdouts"]}


def codes(ho):
    return [f["code"] for f in ho["findings"]]


# ---------------------------------------------------------------------------
# P1-A a corrected pivot keeps every version's lineage edge
# ---------------------------------------------------------------------------


def third_family():
    fam = rf.second_family("f3")
    fam[0]["payload"]["name"] = "Carry"
    h3 = rf.f2_hypothesis(B_PERIOD, hyp="h-junk", ho="ho-junk")
    h3[0]["payload"]["name"] = "Junk hypothesis"
    for item in h3:
        if "family_id" in item["payload"]:
            item["payload"]["family_id"] = "f3"
        item["event_id"] += "-3"
    h3[2]["payload"]["revision_id"] = "r-junk"
    h3[2]["payload"]["content"] = jf.content(holdout="ho-junk")
    return fam + h3


def pivot_journal(path):
    events = (
        jf.ten_variant()
        + rf.second_family()
        + rf.f2_hypothesis(B_PERIOD, hyp="h-b", ho="ho-b")
        + third_family()
        + [rf.pivot("h-b")]
    )
    rf.make(path, events)


@pytest.mark.parametrize("field", ["to_hypothesis_id", "from_hypothesis_id"])
def test_p1a_correcting_a_pivot_does_not_unsee_the_source(tmp_path, field):
    path = tmp_path / "log"
    pivot_journal(path)
    assert holdouts(path, "f2")["ho-b"]["freshness"] == "used"
    item = rf.corrected(rf.pivot("h-b"), "fix-p1")
    item["payload"][field] = "h-junk"
    rf.add(path, item)
    ho = holdouts(path, "f2")["ho-b"]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1
    assert "pivot_corrected_seen_periods_kept" in codes(ho)


def test_p1a_an_uncorrected_pivot_has_no_corrected_finding(tmp_path):
    path = tmp_path / "log"
    pivot_journal(path)
    assert "pivot_corrected_seen_periods_kept" not in codes(holdouts(path, "f2")["ho-b"])


# ---------------------------------------------------------------------------
# P2-A the selection check sees only runs recorded before the selection
# ---------------------------------------------------------------------------


def test_p2a_a_later_scored_run_is_not_a_violation_of_an_earlier_selection(tmp_path):
    path = tmp_path / "log"
    a, run_a = jf.trial_and_run(1)
    b, run_b = jf.trial_and_run(2)
    b["payload"]["params"] = a["payload"]["params"]
    for trial in (a, b):
        del trial["payload"]["data_period"]
        del trial["payload"]["data_fingerprint"]
    rf.make(path, jf.declarations() + [a, run_a, b])
    sel = next(e for e in jf.ten_variant() if e["type"] == "selection_made")
    sel["payload"].update(
        candidate_trial_ids=["t01", "t02"], selected_trial_id="t01", selected_run_id="BT-2026.05:r1"
    )
    rf.add(path, sel)
    run_b["payload"]["data_period"]["start"] = "2016-01-01"
    rf.add(path, run_b)
    assert store.validate_journal(str(path))["rule_violations"] == []


# ---------------------------------------------------------------------------
# P2-B a trial correction cannot contradict its runs
# ---------------------------------------------------------------------------


def contradicting_trial():
    item = rf.corrected(jf.trial_and_run(7)[0], "fix-t07")
    item["payload"]["data_period"] = {"start": "2010-01-01", "end": "2012-12-31"}
    return item


def test_p2b_trial_correction_that_contradicts_its_runs_is_rejected(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    assert rf.code_of(path, contradicting_trial()) == "correction_breaks_dependent"


def test_p2b_validate_catches_the_same_case(tmp_path, monkeypatch):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    monkeypatch.setattr(rules, "_check_dependents", lambda *a, **k: None)
    rf.add(path, contradicting_trial())
    monkeypatch.undo()
    found = [v["code"] for v in store.validate_journal(str(path))["rule_violations"]]
    assert "run_differs_from_trial" in found


def test_p2b_a_matching_trial_correction_is_fine(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    item = rf.corrected(jf.trial_and_run(7)[0], "fix-t07")
    item["payload"]["batch_label"] = "relabelled"
    rf.add(path, item)
    assert store.validate_journal(str(path))["rule_violations"] == []


# ---------------------------------------------------------------------------
# P2-C views: every version stays seen
# ---------------------------------------------------------------------------


def new_holdout():
    return jf.ev(
        "holdout_declared",
        {
            "holdout_id": "ho-new",
            "family_id": jf.FAMILY,
            "hypothesis_id": jf.HYP,
            "role": "holdout",
            "period": DAY,
        },
        "ev-ho-new",
    )


def test_p2c_corrected_then_retracted_view_stays_seen(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    view = next(e for e in jf.ten_variant() if e["event_id"] == "ev-view-v1")
    fix = rf.corrected(view, "fix-v1")
    fix["payload"]["period"] = {"start": "2023-06-01", "end": "2023-06-30"}
    rf.add(path, fix)
    rf.add(
        path,
        jf.ev("event_retracted", {}, "retract-v1", supersedes="fix-v1", correction_reason="oops"),
    )
    rf.add(path, new_holdout())
    found = holdouts(path)
    assert found["ho-new"]["freshness"] == "used"
    assert found["ho-2022"]["freshness"] == "used"
    assert "view_corrected_or_retracted_seen_periods_kept" in codes(found["ho-new"])
    assert found["ho-new"]["access_count_journal"] == 1  # one view, counted once


def test_p2c_a_corrected_view_keeps_the_old_period_and_counts_once(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    view = next(e for e in jf.ten_variant() if e["event_id"] == "ev-view-v1")
    fix = rf.corrected(view, "fix-v1")
    fix["payload"]["period"] = {"start": "2023-06-01", "end": "2023-06-30"}
    rf.add(path, fix)
    rf.add(path, new_holdout())
    ho = holdouts(path)["ho-new"]
    assert ho["freshness"] == "used" and ho["access_count_journal"] == 1
    seen = rf.family(rf.snap(path))["seen_periods"]["periods"]
    assert seen == [{"start": "2015-01-01", "end": "2023-12-31"}]


def test_p2c_a_view_without_a_correction_has_no_kept_finding(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    assert "view_corrected_or_retracted_seen_periods_kept" not in codes(holdouts(path)["ho-2022"])


def test_p2c_a_moved_holdout_leaves_the_old_period_seen(tmp_path):
    path = tmp_path / "log"
    rf.make(path, jf.ten_variant())
    fix = rf.corrected(jf.declarations()[3], "fix-ho")
    fix["payload"]["period"] = {"start": "2030-01-01", "end": "2030-12-31"}
    rf.add(path, fix)
    rf.add(path, new_holdout())
    assert holdouts(path)["ho-new"]["freshness"] == "used"
    moved = holdouts(path)["ho-2022"]
    assert moved["period"] == {"start": "2030-01-01", "end": "2030-12-31"}


def test_p2c_a_corrected_run_period_stays_seen(tmp_path):
    path = tmp_path / "log"
    trial, run = jf.trial_and_run(1)
    del trial["payload"]["data_period"]
    run["payload"]["data_period"] = {"start": "2015-01-01", "end": "2022-06-30"}
    rf.make(path, jf.declarations() + [trial, run])
    assert "holdout_overlaps_seen_period" in codes(holdouts(path)["ho-2022"])
    fix = rf.corrected(run, "fix-run")
    fix["payload"]["data_period"] = {"start": "2015-01-01", "end": "2021-12-31"}
    rf.add(path, fix)
    ho = holdouts(path)["ho-2022"]
    assert ho["freshness"] == "used" and "holdout_overlaps_seen_period" in codes(ho)


# ---------------------------------------------------------------------------
# P2-D reason code
# ---------------------------------------------------------------------------


def test_p2d_the_lineage_reason_code_covers_descendant_families(tmp_path):
    path = tmp_path / "log"
    events = jf.declarations() + rf.second_family()
    events[-1]["payload"]["holdout_access_completeness"] = "partial"
    events += rf.f2_hypothesis({"start": "2025-01-01", "end": "2025-12-31"}) + [rf.pivot("h-rev")]
    rf.make(path, events)
    ho = holdouts(path)["ho-2022"]
    assert ho["access_known_reason"] == ["lineage_holdout_access_not_declared_complete"]
    assert ho["freshness"] == "unknown"


def test_p2d_docs_tell_users_to_declare_scope_before_pivoting():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for name in ("SKILL.md", "references/holdout-protection.md"):
        text = (root / name).read_text(encoding="utf-8")
        assert "before pivoting" in text.lower(), name
    assert "ancestor_holdout_access" not in (root / "references/holdout-protection.md").read_text()


# ---------------------------------------------------------------------------
# Nits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key,sensitive",
    [
        ("api_token", True),
        ("access_token", True),
        ("client_secret", True),
        ("secret_key", True),
        ("x-auth-token", True),
        ("apiToken", True),
        ("token", True),
        ("secret", True),
        ("tokenizer", False),
        ("max_tokens", False),
        ("secretary", False),
        ("lookback", False),
    ],
)
def test_nit_token_and_secret_match_by_segment(key, sensitive):
    assert redact.is_sensitive_key(key) is sensitive


def test_nit_docs_say_connected_lineage_and_view_time_resolution():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "references/holdout-protection.md").read_text()
    assert "connected lineage" in text.split("Freshness:")[0].split("## Access count")[1]
    assert "resolved at view time" in text
    assert json.dumps(DAY)  # keep json imported for payload helpers
