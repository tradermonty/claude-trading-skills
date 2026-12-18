"""Fourth-round review fixes for PR #1086: membership moves, masking, trial period typos."""

from pathlib import Path

import journal_fixtures as jf
import journal_redact as redact
import journal_store as store
import pytest
import test_review_fixes as rf
import test_review_round3 as r3

H1_2026 = {"start": "2026-01-01", "end": "2026-06-30"}
DOCS = Path(__file__).resolve().parents[2] / "references"
KEPT = "membership_corrected_seen_periods_kept"


def ho26():
    return jf.ev(
        "holdout_declared",
        {
            "holdout_id": "ho-26",
            "family_id": jf.FAMILY,
            "hypothesis_id": jf.HYP,
            "role": "holdout",
            "period": H1_2026,
        },
        "ev-ho-26",
    )


def trial_2026(i, revision):
    trial, run = jf.trial_and_run(i)
    for item in (trial, run):
        item["payload"]["data_period"] = H1_2026
        item["payload"]["data_fingerprint"] = jf.fp("panel-2026")
    trial["payload"]["revision_id"] = revision
    trial["payload"]["params"] = {"lookback": 900 + i}
    return trial, run


def y_events():
    hyp = jf.ev(
        "hypothesis_declared",
        {"hypothesis_id": "h-y", "family_id": jf.FAMILY, "name": "Y hypothesis"},
        "ev-h-y",
    )
    rev = jf.ev(
        "revision_declared",
        {"revision_id": "r-y", "hypothesis_id": "h-y", "content": jf.content()},
        "ev-r-y",
    )
    hz = jf.ev(
        "hypothesis_declared",
        {"hypothesis_id": "h-z", "family_id": "f3", "name": "Z hypothesis"},
        "ev-h-z",
    )
    trial, run = trial_2026(12, "r-y")
    return [hyp, rev, hz, trial, run]


def base(path, events):
    rf.make(path, jf.ten_variant() + r3.third_family() + [ho26()] + events)
    ho = r3.holdouts(path)["ho-26"]
    assert ho["freshness"] == "used"
    return ho


def assert_kept(path):
    ho = r3.holdouts(path)["ho-26"]
    assert ho["freshness"] == "used"
    assert KEPT in r3.codes(ho)


def test_m1_moving_a_trial_to_another_revision_keeps_its_periods(tmp_path):
    path = tmp_path / "log"
    trial, run = trial_2026(11, "r1")
    ho = base(path, [trial, run])
    assert KEPT not in r3.codes(ho)
    fix = rf.corrected(trial, "fix-t11")
    fix["payload"]["revision_id"] = "r-junk"
    rf.add(path, fix)
    assert_kept(path)


def test_m2_moving_a_revision_to_another_hypothesis_keeps_its_periods(tmp_path):
    path = tmp_path / "log"
    events = y_events()
    base(path, events)
    fix = rf.corrected(events[1], "fix-r-y")
    fix["payload"]["hypothesis_id"] = "h-z"
    rf.add(path, fix)
    assert_kept(path)


def test_m3_moving_a_hypothesis_to_another_family_keeps_its_periods(tmp_path):
    path = tmp_path / "log"
    events = y_events()
    base(path, events)
    fix = rf.corrected(events[0], "fix-h-y")
    fix["payload"]["family_id"] = "f3"
    rf.add(path, fix)
    assert_kept(path)


def test_m_current_membership_still_drives_counts(tmp_path):
    path = tmp_path / "log"
    trial, run = trial_2026(11, "r1")
    base(path, [trial, run])
    before = rf.family(rf.snap(path))["counts"]
    fix = rf.corrected(trial, "fix-t11")
    fix["payload"]["revision_id"] = "r-junk"
    rf.add(path, fix)
    assert rf.family(rf.snap(path))["counts"] != before


@pytest.mark.parametrize(
    "key",
    [
        "secrets",
        "tokens",
        "auth_tokens",
        "github_tokens",
        "mysecret",
        "apitoken",
        "tokenSecret",
        "refresh-token",
        "api_token",
        "access_token",
        "client_secret",
        "secret_key",
        "x-auth-token",
        "token",
        "secret",
        "apiToken",
        "password",
    ],
)
def test_p4_credential_keys_are_masked(key):
    assert redact.is_sensitive_key(key) is True


@pytest.mark.parametrize(
    "key",
    [
        "tokenizer",
        "tokenize",
        "tokenized",
        "max_tokens",
        "n_tokens",
        "num_tokens",
        "token_count",
        "secretary",
        "lookback",
        "bypass",
    ],
)
def test_p4_allowlisted_keys_are_not_masked(key):
    assert redact.is_sensitive_key(key) is False


def test_p4_views_schema_states_the_rule():
    text = (DOCS / "views-schema.md").read_text(encoding="utf-8")
    assert "starts or ends with `token` or `secret`" in text
    assert "token_count" in text


def retro_trial(path, period):
    trial, run = jf.trial_and_run(1)
    trial["payload"]["data_period"] = period
    del run["payload"]["data_period"]
    clock = rf.make(path, jf.declarations())
    store.write_events(str(path), [trial, run], capture="retrospective_import", clock=clock)
    return trial


def test_p4_corrected_trial_period_keeps_the_old_one_and_says_so(tmp_path):
    path = tmp_path / "log"
    trial = retro_trial(path, {"start": "2022-01-01", "end": "2022-12-31"})
    assert r3.holdouts(path)["ho-2022"]["freshness"] == "used"
    fix = rf.corrected(trial, "fix-t01")
    fix["payload"]["data_period"] = {"start": "2015-01-01", "end": "2016-12-31"}
    rf.add(path, fix)
    ho = r3.holdouts(path)["ho-2022"]
    assert ho["freshness"] == "used"
    assert "trial_period_corrected_seen_periods_kept" in r3.codes(ho)


def test_p4_uncorrected_trial_has_no_period_finding(tmp_path):
    path = tmp_path / "log"
    retro_trial(path, {"start": "2022-01-01", "end": "2022-12-31"})
    assert "trial_period_corrected_seen_periods_kept" not in r3.codes(r3.holdouts(path)["ho-2022"])


def test_p4_docs_list_every_covered_write_and_the_typo_cost():
    text = (DOCS / "holdout-protection.md").read_text(encoding="utf-8")
    for word in (
        "trial_registered",
        "revision_declared",
        "hypothesis_declared",
        KEPT,
        "trial_period_corrected_seen_periods_kept",
        "cannot be undone",
    ):
        assert word in text, word
