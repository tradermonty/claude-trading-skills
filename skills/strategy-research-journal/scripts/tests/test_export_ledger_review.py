"""export-ledger review round: reuse, file collisions, lineage, selection and rejection choices."""

import json

import journal_fixtures as jf
import pytest
import test_export_ledger as base
import test_review_fixes as rf
from test_export_ledger import append_all, auditor_parse, export, exported, jdir, manifest_version  # noqa: F401


def _without_redesign():
    return [e for e in jf.ten_variant() if e.get("event_id") != "ev-r2"]


def test_single_plain_holdout_view_is_not_reuse(tmp_path):
    path = tmp_path / "j"
    jf.make_journal(path, events=_without_redesign())
    doc, _ = exported(str(path), tmp_path)
    assert doc["holdout"]["access_count"] == 1 and doc["holdout"]["reused"] is False
    assert auditor_parse(doc)[1] is None


def test_second_view_is_reuse(tmp_path):
    events = _without_redesign()
    events.append(
        jf.ev(
            "holdout_viewed",
            {
                "view_id": "v2",
                "holdout_id": "ho-2022",
                "purpose": "final_evaluation",
                "hypothesis_id": jf.HYP,
            },
            "ev-view-v2",
        )
    )
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    doc, _ = exported(str(path), tmp_path)
    assert doc["holdout"]["access_count"] == 2 and doc["holdout"]["reused"] is True


def test_different_selectors_never_overwrite_each_other(jdir, tmp_path):  # noqa: F811
    out = tmp_path / "out"
    assert export(jdir, out, run_id="run-a") == 0
    assert export(jdir, out, run_id="run-b") == 0
    assert export(jdir, out, run_id="run-a") == 0
    files = sorted(out.glob("strategy_trial_ledger_*.json"))
    assert len(files) == 2
    assert {json.loads(f.read_text())["run_id"] for f in files} == {"run-a", "run-b"}
    assert not list(out.glob(".ledger-*"))


def test_existing_file_with_other_content_is_refused(jdir, tmp_path):  # noqa: F811
    out = tmp_path / "out"
    assert export(jdir, out) == 0
    target = next(out.glob("strategy_trial_ledger_*.json"))
    target.write_text("tampered")
    assert export(jdir, out) == 1
    assert target.read_text() == "tampered"


def _pivot_events():
    events = jf.ten_variant()
    events += rf.second_family()
    events += rf.f2_hypothesis({"start": "2024-01-01", "end": "2024-12-31"})
    events.append(rf.pivot("h-rev"))
    run = jf.trial_and_run(1)
    run[0]["payload"].update(trial_id="f2-t1", revision_id="r-f2")
    run[0]["event_id"] = "ev-f2-t1"
    run[1]["payload"].update(run_id="BT-f2:r1", trial_id="f2-t1")
    run[1]["event_id"] = "ev-f2-run1"
    events += run
    events.append(
        jf.ev(
            "selection_made",
            {
                "selection_id": "s-f2",
                "family_id": "f2",
                "hypothesis_id": "h-rev",
                "selected_trial_id": "f2-t1",
                "selected_run_id": "BT-f2:r1",
                "selection_rule": "only candidate",
                "candidate_trial_ids": ["f2-t1"],
            },
            "ev-sel-f2",
        )
    )
    return events


def test_pivot_lineage_downgrades_complete_to_partial(tmp_path, capsys):
    path = tmp_path / "j"
    jf.make_journal(path, events=_pivot_events())
    doc, _ = exported(str(path), tmp_path, "--family", "f2", holdout="ho-f2")
    assert [t["trial_id"] for t in doc["trials"]] == ["f2-t1"]
    assert doc["history_completeness"] == "partial"
    assert "lineage" in capsys.readouterr().err


def test_selected_run_must_be_an_effective_scored_run(jdir):  # noqa: F811
    import journal_export as je
    import journal_store
    import journal_views as jv

    view = jv.View(journal_store.read_journal(jdir))
    trial = view.state.get("t07", "trial")
    with pytest.raises(je.Rejected) as exc:
        je._selected_run(view.state, trial, "BT-missing", False)
    assert exc.value.code == "selection_unscored"


def test_latest_selection_of_the_same_trial_supplies_the_rule(jdir, tmp_path):  # noqa: F811
    again = jf.ev(
        "selection_made",
        {
            "selection_id": "s2",
            "family_id": jf.FAMILY,
            "hypothesis_id": jf.HYP,
            "selected_trial_id": "t07",
            "selected_run_id": "BT-2026.05:r7",
            "selection_rule": "reconfirmed rule",
            "candidate_trial_ids": ["t07"],
        },
        "ev-sel-s2",
    )
    append_all(jdir, [again])
    doc, _ = exported(jdir, tmp_path)
    assert doc["selection_rule"] == "reconfirmed rule"


def test_latest_rejection_of_a_trial_supplies_the_reason(jdir, tmp_path):  # noqa: F811
    later = jf.ev(
        "variant_rejected",
        {
            "rejection_id": "rej-t01-b",
            "scope": "variant",
            "target_ids": ["t01"],
            "category": "risk",
            "reason": "Second look found the drawdown too deep",
            "reopen_criteria": ["Reconsider if risk limits change"],
        },
        "ev-rej-t01-b",
    )
    append_all(jdir, [later])
    doc, _ = exported(jdir, tmp_path)
    t01 = next(t for t in doc["trials"] if t["trial_id"] == "t01")
    assert t01["discarded_reason"].startswith("risk: Second look")


def test_family_scope_rejection_never_marks_the_selected_trial(tmp_path):
    events = jf.ten_variant()
    events.append(
        jf.ev(
            "variant_rejected",
            {
                "rejection_id": "rej-fam",
                "scope": "family",
                "target_ids": [jf.FAMILY],
                "category": "no_benefit",
                "reason": "Family shows no benefit",
                "reopen_criteria": ["Reconsider with new data"],
            },
            "ev-rej-fam",
        )
    )
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    doc, _ = exported(str(path), tmp_path)
    t07 = next(t for t in doc["trials"] if t["trial_id"] == "t07")
    assert t07["discarded_reason"] is None and t07["selected"] is True
    assert all(t["discarded_reason"] for t in doc["trials"] if not t["selected"])


@pytest.mark.parametrize("value", [1, 11])
def test_estimate_outside_the_exported_count_is_warned(jdir, tmp_path, capsys, value):  # noqa: F811
    append_all(
        jdir,
        [
            jf.ev(
                "effective_trials_estimated",
                {"estimate_id": "est-x", "family_id": jf.FAMILY, "value": value, "method": "m"},
                "ev-est-x",
            )
        ],
    )
    capsys.readouterr()
    exported(jdir, tmp_path)
    assert "effective_trials" in capsys.readouterr().err


def test_refusals_write_nothing_and_print_nothing(tmp_path, capsys):
    events = [
        e for e in jf.ten_variant() if e["type"] not in ("selection_made", "variant_rejected")
    ]
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    out = tmp_path / "o"
    assert export(str(path), out) == 2
    assert capsys.readouterr().out == "" and not out.exists()
    assert export(str(path), out, run_id="bad id") == 2
    assert capsys.readouterr().out == "" and not out.exists()
    assert base.RUN_ID


def test_free_text_fields_are_redacted_and_capped(jdir, tmp_path):  # noqa: F811
    # Record-time checks (journal_model.py:130) reject credentials, e-mail and paths only,
    # so account-like IDs and long digit runs still reach the export unless it redacts.
    risky = "rank by acct AB-12345678 then 123456789012"
    append_all(
        jdir,
        [
            jf.ev(
                "selection_made",
                {
                    "selection_id": "s-risky",
                    "family_id": jf.FAMILY,
                    "hypothesis_id": jf.HYP,
                    "selected_trial_id": "t07",
                    "selected_run_id": "BT-2026.05:r7",
                    "selection_rule": risky,
                    "candidate_trial_ids": ["t07"],
                },
                "ev-sel-risky",
            ),
            jf.ev(
                "effective_trials_estimated",
                {
                    "estimate_id": "est-risky",
                    "family_id": jf.FAMILY,
                    "value": 4,
                    "method": "cluster " + "12345678 " * 20,
                },
                "ev-est-risky",
            ),
        ],
    )
    doc, _ = exported(jdir, tmp_path)
    assert "12345678" not in doc["selection_rule"] and "[REDACTED]" in doc["selection_rule"]
    assert "12345678" not in doc["effective_trials_method"]
    assert 0 < len(doc["effective_trials_method"]) <= 200
    assert auditor_parse(doc)[1] is None
