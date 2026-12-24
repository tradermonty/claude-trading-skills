"""export-ledger review round (#1077): torn logs, replays, holdout binding, withheld Sharpe,
units and strategy version."""

import os

import journal_fixtures as jf
import journal_store as store
from test_export_ledger import (
    VERSION,
    append_all,
    auditor_parse,
    export,
    exported,
    jdir,  # noqa: F401
    manifest_version,  # noqa: F401
)


def make(tmp_path, events):
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    return str(path)


def patch_runs(events, fn):
    for e in events:
        if e["type"] == "run_recorded":
            fn(e["payload"])
    return events


def no_output(tmp_path, capsys):
    assert capsys.readouterr().out == "" and not (tmp_path / "o").exists()


# 1. torn tail and rule violations ---------------------------------------------------------


def test_torn_tail_is_refused_with_exit_1(jdir, tmp_path, capsys):  # noqa: F811
    with open(os.path.join(jdir, "events.jsonl"), "ab") as handle:
        handle.write(b'{"schema": "strategy_research_journal_event", "seq"')
    assert export(jdir, tmp_path / "o") == 1
    assert "torn" in capsys.readouterr().err and not (tmp_path / "o").exists()


def test_rule_violations_are_refused_with_exit_1(jdir, tmp_path, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        store,
        "validate_journal",
        lambda d: {"rule_violations": [{"seq": 9, "code": "x"}], "torn_tail": None},
    )
    assert export(jdir, tmp_path / "o") == 1
    assert "violations" in capsys.readouterr().err and not (tmp_path / "o").exists()


# 2. replays -------------------------------------------------------------------------------


def _other_selection(trial, run_id):
    return jf.ev(
        "selection_made",
        {
            "selection_id": "s-other",
            "family_id": jf.FAMILY,
            "hypothesis_id": jf.HYP,
            "selected_trial_id": trial,
            "selected_run_id": run_id,
            "selection_rule": "other",
            "candidate_trial_ids": [trial],
        },
        "ev-sel-other",
    )


def _replay(i, sharpe):
    payload = dict(jf.trial_and_run(i)[1]["payload"])
    payload.update(run_id=f"BT-2026.05:r{i}-again", replay_of_run_id=f"BT-2026.05:r{i}")
    payload["sharpe"] = {"value": sharpe, "unit": "annualized", "periods_per_year": 252}
    return jf.ev("run_recorded", payload, f"ev-run-{i}-again")


def test_selected_unverified_replay_is_refused(jdir, tmp_path, capsys):  # noqa: F811
    append_all(jdir, [_replay(3, 7.5), _other_selection("t03", "BT-2026.05:r3-again")])
    assert export(jdir, tmp_path / "o", "--selection-id", "s-other") == 2
    assert "replay" in capsys.readouterr().err and not (tmp_path / "o").exists()


def test_selected_identical_replay_is_accepted(jdir, tmp_path):  # noqa: F811
    exported(jdir, tmp_path)  # the ten-variant replay of t07 is verified identical
    append_all(jdir, [_other_selection("t07", "BT-2026.05:r7b")])
    doc, _ = exported(jdir, tmp_path / "again", "--selection-id", "s-other")
    assert next(t for t in doc["trials"] if t["selected"])["trial_id"] == "t07"


# 3. holdout binding -----------------------------------------------------------------------


def test_holdout_of_another_hypothesis_is_refused(jdir, tmp_path, capsys):  # noqa: F811
    assert export(jdir, tmp_path / "o", holdout="ho-2023") == 2
    assert "holdout" in capsys.readouterr().err and not (tmp_path / "o").exists()


# 7, 14. withheld Sharpe and its labels ----------------------------------------------------


def _extra_trials(events):
    events += jf.trial_and_run(11, status="invalid_after_score")
    events += jf.trial_and_run(12)
    events[-1]["payload"].pop("sharpe")
    events += jf.trial_and_run(13, status="failed_pre_score")
    events[-1]["payload"].pop("sharpe")
    events[-1]["payload"].pop("metrics")
    events[-1]["payload"]["failure_note"] = "crashed"
    return events


def test_withheld_and_missing_sharpe_have_distinct_labels(tmp_path):
    doc, _ = exported(make(tmp_path, _extra_trials(jf.ten_variant())), tmp_path)
    rows = {t["trial_id"]: t for t in doc["trials"]}
    assert rows["t11"]["sharpe"] is None and "withheld" in rows["t11"]["discarded_reason"]
    assert rows["t12"]["sharpe"] is None and rows["t12"]["discarded_reason"] == "no Sharpe recorded"
    assert rows["t13"]["discarded_reason"] == "no scored run recorded"


def test_invalid_data_rejection_withholds_the_sharpe(jdir, tmp_path):  # noqa: F811
    rej = jf.ev(
        "variant_rejected",
        {
            "rejection_id": "rej-bad",
            "scope": "variant",
            "target_ids": ["t05"],
            "category": "invalid_data",
            "reason": "bad prices",
            "reopen_criteria": ["fixed data"],
        },
        "ev-rej-bad",
    )
    append_all(jdir, [rej])
    doc, _ = exported(jdir, tmp_path)
    assert next(t for t in doc["trials"] if t["trial_id"] == "t05")["sharpe"] is None


# 9. periods per year ----------------------------------------------------------------------


def test_per_period_runs_with_different_frequencies_are_refused(tmp_path, capsys):
    def per_period(p):
        n = int(p["trial_id"][1:])
        ppy = {1: 12, 2: 252}.get(n)
        p["sharpe"] = {"value": 0.1 * n, "unit": "per_period", "periods_per_year": ppy}

    path = make(tmp_path, patch_runs(jf.ten_variant(), per_period))
    assert export(path, tmp_path / "o") == 2
    assert "periods_per_year" in capsys.readouterr().err


# 10. strategy version ---------------------------------------------------------------------


def test_strategy_version_must_match_the_selected_run(jdir, tmp_path, capsys):  # noqa: F811
    assert export(jdir, tmp_path / "o", version="9.9.9") == 2
    assert "strategy_version" in capsys.readouterr().err and not (tmp_path / "o").exists()
    assert VERSION == "1.0.0"


def test_exported_doc_still_parses_in_the_auditor(jdir, tmp_path):  # noqa: F811
    doc, _ = exported(jdir, tmp_path)
    assert auditor_parse(doc)[1] is None
