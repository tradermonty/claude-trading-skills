"""export-ledger: the strategy_trial_ledger 1.0 export for trading-strategy-auditor check A6 (#1077).

The round-trip tests feed the exported file to the real auditor code, never a mock.
"""

import json
import sys
from pathlib import Path

import journal
import journal_fixtures as jf
import journal_store as store
import pytest

REPO = Path(__file__).resolve().parents[4]
AUDITOR_SCRIPTS = REPO / "skills" / "trading-strategy-auditor" / "scripts"
AUDITOR_TESTS = AUDITOR_SCRIPTS / "tests"
needs_auditor = pytest.mark.skipif(
    not AUDITOR_TESTS.is_dir(), reason="trading-strategy-auditor is not in this checkout"
)

RUN_ID = "run-unit-001"
VERSION = "1.0.0"


@pytest.fixture(autouse=True)
def manifest_version(monkeypatch):
    """Runs record the strategy version the audit manifest names."""
    real = jf.trial_and_run

    def patched(*args, **kwargs):
        events = real(*args, **kwargs)
        events[1]["payload"]["strategy_version"] = VERSION
        return events

    monkeypatch.setattr(jf, "trial_and_run", patched)


@pytest.fixture()
def jdir(tmp_path):
    path = tmp_path / "journal"
    jf.make_journal(path)
    return str(path)


def export(jdir, out, *extra, run_id=RUN_ID, version=VERSION, holdout="ho-2022"):
    argv = ["export-ledger", "--journal", jdir, "--output-dir", str(out)]
    if run_id is not None:
        argv += ["--run-id", run_id]
    if version is not None:
        argv += ["--strategy-version", version]
    if holdout is not None:
        argv += ["--holdout-id", holdout]
    return journal.main(argv + list(extra))


def exported(jdir, tmp_path, *extra, **kw):
    out = tmp_path / "out"
    assert export(jdir, out, *extra, **kw) == 0
    files = sorted(out.glob("strategy_trial_ledger_*.json"))
    assert len(files) == 1
    return json.loads(files[0].read_text(encoding="utf-8")), files[0]


def auditor_parse(doc):
    sys.path.insert(0, str(AUDITOR_SCRIPTS))
    try:
        import auditor_imports as imp
    finally:
        sys.path.remove(str(AUDITOR_SCRIPTS))
    return imp.parse_trial_ledger(doc, {"run_id": RUN_ID, "strategy_version": VERSION})


def append_all(jdir, events):
    clock = jf.FakeClock("2026-07-01T00:00:00Z")
    for item in events:
        store.write_events(jdir, [item], capture="contemporaneous", clock=clock)


# ---------------------------------------------------------------------------
# Mapping
# ---------------------------------------------------------------------------


def test_ten_variant_maps_and_is_accepted_by_auditor_parser(jdir, tmp_path):
    doc, _ = exported(jdir, tmp_path)
    assert doc["schema"] == "strategy_trial_ledger" and doc["schema_version"] == "1.0"
    assert doc["run_id"] == RUN_ID and doc["strategy_version"] == VERSION
    assert doc["history_completeness"] == "complete"
    assert doc["sharpe_unit"] == "annualized" and doc["periods_per_year"] == 252
    assert doc["selection_rule"] == "lowest max drawdown among scored variants"
    assert len(doc["trials"]) == 10
    assert [t["trial_id"] for t in doc["trials"] if t["selected"]] == ["t07"]
    parsed, reason = auditor_parse(doc)
    assert reason is None
    assert parsed["history_completeness"] == "complete" and len(parsed["trials"]) == 10


def test_replay_is_not_a_second_trial_and_uses_the_original_run_sharpe(jdir, tmp_path):
    doc, _ = exported(jdir, tmp_path)
    t07 = next(t for t in doc["trials"] if t["trial_id"] == "t07")
    assert t07["sharpe"] == pytest.approx(0.4 + 7 / 20.0)
    assert sum(t["trial_id"] == "t07" for t in doc["trials"]) == 1


def test_rejected_trials_carry_category_and_reason(jdir, tmp_path):
    doc, _ = exported(jdir, tmp_path)
    t01 = next(t for t in doc["trials"] if t["trial_id"] == "t01")
    assert t01["discarded_reason"].startswith("costs")
    assert "Rejected on costs grounds" in t01["discarded_reason"]
    t07 = next(t for t in doc["trials"] if t["trial_id"] == "t07")
    assert t07["discarded_reason"] is None


def test_params_are_digest_only_unless_requested(jdir, tmp_path):
    doc, _ = exported(jdir, tmp_path)
    p = doc["trials"][0]["params"]
    assert set(p) == {"params_sha256", "params_key_count"} and p["params_key_count"] == 2
    full, _ = exported(jdir, tmp_path / "again", "--include-params")
    assert full["trials"][0]["params"] == {"lookback": 25, "top_n": 11}


def test_holdout_from_journal_views(jdir, tmp_path):
    doc, _ = exported(jdir, tmp_path)
    h = doc["holdout"]
    assert h["period"] == {"start": "2022-01-01", "end": "2023-12-31"}
    assert h["access_count"] == 1 and h["reused"] is True


def test_unviewed_holdout_with_complete_scope_is_fresh(tmp_path):
    events = [e for e in jf.ten_variant() if e["type"] != "holdout_viewed"]
    events = [e for e in events if e.get("event_id") != "ev-r2"]
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    doc, _ = exported(str(path), tmp_path)
    assert doc["holdout"]["access_count"] == 0 and doc["holdout"]["reused"] is False


def test_unknown_holdout_access_is_exported_as_reused_never_fresh(tmp_path, capsys):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "history_scope_declared":
            e["payload"]["holdout_access_completeness"] = "unknown"
    events = [e for e in events if e["type"] != "holdout_viewed" and e.get("event_id") != "ev-r2"]
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    doc, _ = exported(str(path), tmp_path)
    assert doc["holdout"]["reused"] is True
    assert "holdout" in capsys.readouterr().err.lower()


def test_effective_trials_estimate_is_exported_with_method(jdir, tmp_path):
    append_all(
        jdir,
        [
            jf.ev(
                "effective_trials_estimated",
                {
                    "estimate_id": "est-1",
                    "family_id": jf.FAMILY,
                    "value": 4,
                    "method": "clustered by parameter",
                },
                "ev-est-1",
            )
        ],
    )
    doc, _ = exported(jdir, tmp_path)
    assert (
        doc["effective_trials"] == 4 and doc["effective_trials_method"] == "clustered by parameter"
    )
    assert auditor_parse(doc)[1] is None


def test_no_estimate_leaves_effective_trials_null(jdir, tmp_path):
    doc, _ = exported(jdir, tmp_path)
    assert doc["effective_trials"] is None and doc["effective_trials_method"] is None


def test_unscored_trial_is_listed_with_null_sharpe_and_warned(jdir, tmp_path, capsys):
    t = jf.trial_and_run(11, status="failed_pre_score")
    t[1]["payload"].pop("metrics")
    t[1]["payload"].pop("sharpe")
    t[1]["payload"]["failure_note"] = "crashed before scoring"
    append_all(jdir, t)
    capsys.readouterr()
    doc, _ = exported(jdir, tmp_path)
    cap = capsys.readouterr()
    assert len(doc["trials"]) == 11 and doc["history_completeness"] == "complete"
    row = next(x for x in doc["trials"] if x["trial_id"] == "t11")
    assert row["sharpe"] is None and row["discarded_reason"] == "no scored run recorded"
    assert json.loads(cap.out)["unscored_trials_listed"] == 1
    assert "no scored run" in cap.err
    assert auditor_parse(doc)[1] is None


def test_partial_history_is_exported_as_partial(tmp_path):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "history_scope_declared":
            e["payload"]["trials_completeness"] = "partial"
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    doc, _ = exported(str(path), tmp_path)
    assert doc["history_completeness"] == "partial"
    assert auditor_parse(doc)[1] is None


def test_export_is_deterministic(jdir, tmp_path):
    _, a = exported(jdir, tmp_path / "a")
    _, b = exported(jdir, tmp_path / "b")
    assert a.read_bytes() == b.read_bytes()


# ---------------------------------------------------------------------------
# Corrections and as-of
# ---------------------------------------------------------------------------


def test_corrected_run_sharpe_wins(jdir, tmp_path):
    run = jf.trial_and_run(3)[1]
    payload = dict(run["payload"])
    payload["sharpe"] = {"value": 9.0, "unit": "annualized", "periods_per_year": 252}
    corrected = jf.ev(
        "run_recorded",
        payload,
        "ev-run-3-fix",
        supersedes="ev-run-3",
        correction_reason="transcription error",
    )
    append_all(jdir, [corrected])
    doc, _ = exported(jdir, tmp_path)
    assert next(t for t in doc["trials"] if t["trial_id"] == "t03")["sharpe"] == 9.0


def test_retracted_rejection_no_longer_discards(jdir, tmp_path):
    append_all(
        jdir,
        [
            jf.ev(
                "event_retracted",
                {},
                "ev-retract-rej",
                supersedes="ev-rej-t04",
                correction_reason="rejected by mistake",
            )
        ],
    )
    doc, _ = exported(jdir, tmp_path)
    assert next(t for t in doc["trials"] if t["trial_id"] == "t04")["discarded_reason"] is None


def test_as_of_before_selection_refuses(jdir, tmp_path, capsys):
    rc = export(jdir, tmp_path / "o", "--as-of", "2026-06-01T09:00:30Z")
    assert rc == 2
    assert capsys.readouterr().err.startswith("error:")
    assert not (tmp_path / "o").exists()


# ---------------------------------------------------------------------------
# Fail-closed inputs
# ---------------------------------------------------------------------------


def test_empty_journal_refuses(tmp_path, capsys):
    path = tmp_path / "empty"
    jf.make_journal(path, events=[])
    assert export(str(path), tmp_path / "o", holdout=None) == 2
    assert capsys.readouterr().err.startswith("error:")
    assert not (tmp_path / "o").exists()


def test_uninitialized_journal_is_an_error_exit_1(tmp_path, capsys):
    path = tmp_path / "nope"
    path.mkdir()
    assert export(str(path), tmp_path / "o") == 1
    assert capsys.readouterr().err.startswith("error:")


def test_holdout_comes_from_the_selected_trials_protocol(jdir, tmp_path, capsys):
    doc, _ = exported(jdir, tmp_path, holdout=None)
    assert doc["holdout"]["period"]["start"] == "2022-01-01"
    assert export(jdir, tmp_path / "o", holdout="ho-2023") == 2
    assert "holdout" in capsys.readouterr().err


def test_unknown_holdout_id_refuses(jdir, tmp_path):
    assert export(jdir, tmp_path / "o", holdout="ho-missing") == 2


def test_no_selection_refuses(tmp_path, capsys):
    events = [
        e for e in jf.ten_variant() if e["type"] not in ("selection_made", "variant_rejected")
    ]
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    assert export(str(path), tmp_path / "o") == 2
    assert "selection" in capsys.readouterr().err


def test_two_selected_trials_need_a_selection_id(jdir, tmp_path, capsys):
    append_all(
        jdir,
        [
            jf.ev(
                "selection_made",
                {
                    "selection_id": "s2",
                    "family_id": jf.FAMILY,
                    "hypothesis_id": jf.HYP,
                    "selected_trial_id": "t05",
                    "selected_run_id": "BT-2026.05:r5",
                    "selection_rule": "second rule",
                    "candidate_trial_ids": ["t05", "t07"],
                },
                "ev-sel-s2",
            )
        ],
    )
    assert export(jdir, tmp_path / "o") == 2
    assert "selection" in capsys.readouterr().err
    doc, _ = exported(jdir, tmp_path / "ok", "--selection-id", "s2")
    assert [t["trial_id"] for t in doc["trials"] if t["selected"]] == ["t05"]
    assert doc["selection_rule"] == "second rule"


def test_mixed_sharpe_units_refuse(jdir, tmp_path, capsys):
    run = jf.trial_and_run(2)[1]
    payload = dict(run["payload"])
    payload["sharpe"] = {"value": 0.1, "unit": "per_period", "periods_per_year": None}
    append_all(
        jdir,
        [
            jf.ev(
                "run_recorded",
                payload,
                "ev-run-2-fix",
                supersedes="ev-run-2",
                correction_reason="unit",
            )
        ],
    )
    assert export(jdir, tmp_path / "o") == 2
    assert "unit" in capsys.readouterr().err


def test_no_sharpe_anywhere_refuses_unknown_unit(tmp_path, capsys):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "run_recorded":
            e["payload"].pop("sharpe", None)
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    assert export(str(path), tmp_path / "o") == 2
    assert "sharpe" in capsys.readouterr().err.lower()


@pytest.mark.parametrize("bad", ["", "-x", "a b", "x" * 129])
def test_bad_run_id_refuses(jdir, tmp_path, bad):
    assert export(jdir, tmp_path / "o", run_id=bad) == 2


def test_overlong_strategy_version_refuses(jdir, tmp_path):
    assert export(jdir, tmp_path / "o", version="v" * 201) == 2


def test_missing_required_flags_are_usage_errors(jdir, tmp_path):
    assert export(jdir, tmp_path / "o", run_id=None) == 2
    assert export(jdir, tmp_path / "o", version=None) == 2


def test_family_must_be_named_when_ambiguous(jdir, tmp_path, capsys):
    append_all(
        jdir,
        [
            jf.ev(
                "family_declared",
                {"family_id": "other-fam", "name": "Other", "mechanism": "other mechanism"},
                "ev-other-fam",
            )
        ],
    )
    assert export(jdir, tmp_path / "o") == 2
    assert "family" in capsys.readouterr().err
    assert export(jdir, tmp_path / "o2", "--family", "trend-tilt") == 0


# ---------------------------------------------------------------------------
# Round trip through the real auditor
# ---------------------------------------------------------------------------


@needs_auditor
def test_round_trip_through_real_auditor_a6(jdir, tmp_path):
    ledger_doc, path = exported(jdir, tmp_path / "exp")
    sys.path.insert(0, str(AUDITOR_SCRIPTS))
    sys.path.insert(0, str(AUDITOR_TESTS))
    try:
        import fixture_builder as fb

        case = fb.standard_case(tmp_path / "case")
        case.manifest["claim"]["decision_criteria"]["min_dsr"] = 0.0
        case.add_file("ledger", "trial_ledger", "ledger.json", path.read_text(encoding="utf-8"))
        manifest = case.write()
        code, report, _ = fb.run_cli(manifest, tmp_path / "audit-out")
    finally:
        sys.path.remove(str(AUDITOR_TESTS))
        sys.path.remove(str(AUDITOR_SCRIPTS))
    assert code == 0 and report is not None
    count = fb.probe_of(report, "A6", "trial_count")
    assert count["status"] == "PASS"
    assert count["observed"]["raw_trial_count"] == len(ledger_doc["trials"]) == 10
    hold = fb.probe_of(report, "A6", "holdout_reuse")
    assert hold["status"] == "WARN" and hold["observed"] == {"access_count": 1, "reused": True}
    dsr = fb.probe_of(report, "A6", "deflated_sharpe")
    assert dsr["status"] == "PASS" and dsr["observed"]["trials_used"] == 10


@needs_auditor
def test_partial_export_is_not_tested_by_real_auditor(tmp_path):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "history_scope_declared":
            e["payload"]["trials_completeness"] = "partial"
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    _, ledger_path = exported(str(path), tmp_path / "exp")
    sys.path.insert(0, str(AUDITOR_SCRIPTS))
    sys.path.insert(0, str(AUDITOR_TESTS))
    try:
        import fixture_builder as fb

        case = fb.standard_case(tmp_path / "case")
        case.add_file(
            "ledger", "trial_ledger", "ledger.json", ledger_path.read_text(encoding="utf-8")
        )
        code, report, _ = fb.run_cli(case.write(), tmp_path / "audit-out")
    finally:
        sys.path.remove(str(AUDITOR_TESTS))
        sys.path.remove(str(AUDITOR_SCRIPTS))
    assert code == 0
    probe = fb.probe_of(report, "A6", "trial_count")
    assert probe["status"] == "NOT_TESTED" and "partial" in probe["reason"]
