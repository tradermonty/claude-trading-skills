"""export-ledger Codex review round (#1077): torn logs, replays, holdout binding, stale estimates,
completeness, withheld Sharpe, units, strategy version, redaction, publishing and size limits."""

import json
import os

import journal_fixtures as jf
import journal_store as store
import pytest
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


# 4. stale estimate ------------------------------------------------------------------------


def test_estimate_is_dropped_when_a_score_changed_after_it(jdir, tmp_path, capsys):  # noqa: F811
    estimate = jf.ev(
        "effective_trials_estimated",
        {"estimate_id": "est-1", "family_id": jf.FAMILY, "value": 4, "method": "clusters"},
        "ev-est-1",
    )
    payload = dict(jf.trial_and_run(3)[1]["payload"])
    payload["sharpe"] = {"value": 3.3, "unit": "annualized", "periods_per_year": 252}
    fix = jf.ev(
        "run_recorded", payload, "ev-run-3-fix", supersedes="ev-run-3", correction_reason="typo"
    )
    append_all(jdir, [estimate, fix])
    capsys.readouterr()
    doc, _ = exported(jdir, tmp_path)
    assert doc["effective_trials"] is None
    assert "left out" in capsys.readouterr().err


def test_estimate_is_kept_when_nothing_changed(jdir, tmp_path):  # noqa: F811
    estimate = jf.ev(
        "effective_trials_estimated",
        {"estimate_id": "est-1", "family_id": jf.FAMILY, "value": 4, "method": "clusters"},
        "ev-est-1",
    )
    append_all(jdir, [estimate, _replay(3, 7.5)])
    doc, _ = exported(jdir, tmp_path)
    assert doc["effective_trials"] == 4


# 5. validation view promoted to holdout ----------------------------------------------------


def test_validation_view_then_holdout_view_is_reuse(tmp_path):
    events = [e for e in jf.ten_variant() if e["type"] != "holdout_viewed"]
    events = [e for e in events if e.get("event_id") != "ev-r2"]
    for e in events:
        if e.get("event_id") == "ev-ho-2022":
            e["payload"]["role"] = "validation"
    view = lambda n: jf.ev(  # noqa: E731
        "holdout_viewed",
        {
            "view_id": n,
            "holdout_id": "ho-2022",
            "purpose": "final_evaluation",
            "hypothesis_id": jf.HYP,
        },
        "ev-view-" + n,
    )
    events.append(view("va"))
    events.append(
        jf.ev(
            "holdout_declared",
            {
                **[e for e in events if e.get("event_id") == "ev-ho-2022"][0]["payload"],
                "role": "holdout",
            },
            "ev-ho-2022-fix",
            supersedes="ev-ho-2022",
            correction_reason="it is the holdout",
        )
    )
    events.append(view("vb"))
    doc, _ = exported(make(tmp_path, events), tmp_path)
    assert doc["holdout"]["reused"] is True


# 6. completeness --------------------------------------------------------------------------


def test_trials_before_covers_since_make_the_ledger_partial(tmp_path, capsys):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "history_scope_declared":
            e["payload"]["covers_since"] = "2026-05-10"
    doc, _ = exported(make(tmp_path, events), tmp_path)
    assert doc["history_completeness"] == "partial"
    assert "covers_since" in capsys.readouterr().err


def test_backfill_after_as_of_makes_the_ledger_partial(jdir, tmp_path, capsys):  # noqa: F811
    late = jf.trial_and_run(12, day=5)
    clock = jf.FakeClock("2026-07-01T00:00:00Z")
    store.write_events(jdir, late, capture="retrospective_import", clock=clock)
    capsys.readouterr()
    doc, _ = exported(jdir, tmp_path, "--as-of", "2026-06-15")
    assert doc["history_completeness"] == "partial"
    assert "back-filled" in capsys.readouterr().err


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


# 8. never-run trials ----------------------------------------------------------------------


def test_never_run_trial_is_left_out_and_reported(jdir, tmp_path, capsys):  # noqa: F811
    append_all(jdir, [jf.trial_and_run(11)[0]])
    capsys.readouterr()
    doc, _ = exported(jdir, tmp_path)
    cap = capsys.readouterr()
    assert len(doc["trials"]) == 10
    assert json.loads(cap.out)["never_run_trials_left_out"] == 1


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


# 11. redaction ----------------------------------------------------------------------------


def test_account_ids_and_named_secrets_are_redacted_in_free_text(jdir, tmp_path):  # noqa: F811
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
                    "selection_rule": "acct U1234567 and client_secret=EXAMPLE",
                    "candidate_trial_ids": ["t07"],
                },
                "ev-sel-risky",
            )
        ],
    )
    doc, _ = exported(jdir, tmp_path)
    assert "U1234567" not in doc["selection_rule"] and "EXAMPLE" not in doc["selection_rule"]


def test_numeric_ids_in_params_are_masked(tmp_path):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "trial_registered" and e["payload"]["trial_id"] == "t01":
            e["payload"]["params"] = {"account_id": 12345678, "lookback": 20}
    _, out = exported(make(tmp_path, events), tmp_path, "--include-params")
    text = out.read_text()
    assert "12345678" not in text
    t01 = next(t for t in json.loads(text)["trials"] if t["trial_id"] == "t01")
    assert t01["params"]["lookback"] == 20


@pytest.mark.parametrize("label", ["U1234567", "client_secret=EXAMPLE"])
def test_sensitive_looking_labels_are_refused(jdir, tmp_path, label):  # noqa: F811
    assert export(jdir, tmp_path / "o", version=label) == 2


# 12. publishing ---------------------------------------------------------------------------


def test_symlink_at_the_target_path_is_never_followed_or_accepted(jdir, tmp_path):  # noqa: F811
    _, real = exported(jdir, tmp_path / "first")
    out = tmp_path / "second"
    out.mkdir()
    (out / real.name).symlink_to(real)
    assert export(jdir, out) == 1
    assert (out / real.name).is_symlink()


def test_file_created_before_publishing_is_not_overwritten(jdir, tmp_path, monkeypatch):  # noqa: F811
    import journal

    real_link = os.link
    out = tmp_path / "o"

    def racing_link(src, dst, *a, **k):
        with open(dst, "wb") as handle:
            handle.write(b"someone else")
        return real_link(src, dst, *a, **k)

    monkeypatch.setattr(journal.os, "link", racing_link)
    assert export(jdir, out) == 1
    assert next(out.glob("strategy_trial_ledger_*.json")).read_bytes() == b"someone else"
    assert not list(out.glob(".ledger-*"))


# 13. size ---------------------------------------------------------------------------------


def test_oversized_ledger_is_refused_before_writing(jdir, tmp_path, capsys, monkeypatch):  # noqa: F811
    import journal_export as je

    monkeypatch.setattr(je, "MAX_BYTES", 100)
    assert export(jdir, tmp_path / "o") == 2
    assert "16 MiB" in capsys.readouterr().err and not (tmp_path / "o").exists()


def test_exported_doc_still_parses_in_the_auditor(jdir, tmp_path):  # noqa: F811
    doc, _ = exported(jdir, tmp_path)
    assert auditor_parse(doc)[1] is None
