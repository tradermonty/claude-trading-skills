"""export-ledger final review round: replays, stale estimates, null Sharpe, params, file mode."""

import json
import os
import sys

import journal_fixtures as jf
import pytest
import test_export_ledger as base
from test_export_ledger import append_all, export, exported, jdir, manifest_version  # noqa: F401


def _replay_of(i, sharpe):
    payload = dict(jf.trial_and_run(i)[1]["payload"])
    payload.update(run_id=f"BT-2026.05:r{i}-again", replay_of_run_id=f"BT-2026.05:r{i}")
    payload["sharpe"] = {"value": sharpe, "unit": "annualized", "periods_per_year": 252}
    return jf.ev("run_recorded", payload, f"ev-run-{i}-again")


def test_replay_with_other_sharpe_never_replaces_the_original(jdir, tmp_path):  # noqa: F811
    append_all(jdir, [_replay_of(3, 7.5)])
    doc, _ = exported(jdir, tmp_path)
    t03 = next(t for t in doc["trials"] if t["trial_id"] == "t03")
    assert t03["sharpe"] == pytest.approx(0.4 + 3 / 20.0)
    assert len(doc["trials"]) == 10


def test_stale_estimate_is_dropped_not_exported(jdir, tmp_path, capsys):  # noqa: F811
    append_all(
        jdir,
        [
            jf.ev(
                "effective_trials_estimated",
                {
                    "estimate_id": "est-old",
                    "family_id": jf.FAMILY,
                    "value": 3,
                    "method": "old clustering",
                    "base_trial_count": 3,
                },
                "ev-est-old",
            )
        ],
    )
    capsys.readouterr()
    doc, _ = exported(jdir, tmp_path)
    assert doc["effective_trials"] is None and doc["effective_trials_method"] is None
    assert "left out" in capsys.readouterr().err
    sys.path.insert(0, str(base.AUDITOR_SCRIPTS))
    try:
        import auditor_stats as st
    finally:
        sys.path.remove(str(base.AUDITOR_SCRIPTS))
    n, _, reason = st.resolve_trials(len(doc["trials"]), doc["effective_trials"])
    assert reason is None and n == 10


def test_scored_run_without_sharpe_is_counted_in_the_unscored_info(tmp_path, capsys):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "run_recorded" and e["payload"]["run_id"] == "BT-2026.05:r3":
            e["payload"].pop("sharpe")
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    capsys.readouterr()
    doc, _ = exported(str(path), tmp_path)
    cap = capsys.readouterr()
    assert next(t for t in doc["trials"] if t["trial_id"] == "t03")["sharpe"] is None
    assert json.loads(cap.out)["unscored_trials_listed"] == 1
    assert "no recorded Sharpe" in cap.err


def test_include_params_redacts_keys_too(tmp_path):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "trial_registered" and e["payload"]["trial_id"] == "t01":
            e["payload"]["params"] = {"acct AB-12345678": 1}
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    _, out = exported(str(path), tmp_path, "--include-params")
    assert "12345678" not in out.read_text()


@pytest.mark.parametrize("umask, mode", [(0o022, 0o644), (0o077, 0o600)])
def test_output_file_mode_follows_the_umask(jdir, tmp_path, umask, mode):  # noqa: F811
    old = os.umask(umask)
    try:
        _, out = exported(jdir, tmp_path)
    finally:
        os.umask(old)
    assert out.stat().st_mode & 0o777 == mode


def test_include_params_masks_values_under_credential_keys(tmp_path):
    events = jf.ten_variant()
    for e in events:
        if e["type"] == "trial_registered" and e["payload"]["trial_id"] == "t01":
            e["payload"]["params"] = {
                "api_key": "abcXYZ",  # pragma: allowlist secret
                "nested": {"client_secret": "q1w2e3"},  # pragma: allowlist secret
            }
    path = tmp_path / "j"
    jf.make_journal(path, events=events)
    _, out = exported(str(path), tmp_path, "--include-params")
    text = out.read_text()
    assert "abcXYZ" not in text
    assert "q1w2e3" not in text


def test_trial_count_above_the_auditor_limit_is_refused(jdir, tmp_path, capsys, monkeypatch):  # noqa: F811
    import journal_export as je

    monkeypatch.setattr(je, "MAX_ITEMS", 5)
    assert export(jdir, tmp_path / "o") == 2
    assert "auditor limit" in capsys.readouterr().err and not (tmp_path / "o").exists()
