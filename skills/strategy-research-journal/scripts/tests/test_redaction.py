"""No secrets, raw data rows or user paths in views, examples or errors."""

import json
import os
import re
from pathlib import Path

import journal_fixtures as jf
import journal_redact as redact
import journal_store as store
import journal_views as views
import pytest
from journal_io import Rejected, sha256_hex

SKILL = Path(__file__).resolve().parents[2]
HOME_PREFIXES = ("/" + "Users" + "/", "/" + "home" + "/")
LATER = "2026-07-01T00:00:00Z"


@pytest.fixture()
def jdir(tmp_path):
    path = tmp_path / "j"
    jf.make_journal(path)
    return str(path)


def put(jdir, *events, capture="contemporaneous"):
    return store.write_events(jdir, list(events), capture=capture, clock=jf.FakeClock(LATER))


def test_examples_and_views_clean(jdir):
    texts = [json.dumps(views.build_snapshot(store.read_journal(jdir)))]
    texts.append(views.render_snapshot_md(views.build_snapshot(store.read_journal(jdir))))
    examples = SKILL / "assets" / "examples"
    if examples.is_dir():
        texts.extend(p.read_text() for p in examples.rglob("*") if p.is_file())
    for text in texts:
        for prefix in HOME_PREFIXES:
            assert prefix not in text
        assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
        assert not re.search(r"(?i)\b(api[_-]?key|password|secret)\s*[:=]\s*\S+", text)


def test_metrics_reject_lists_and_rows(jdir):
    put(jdir, jf.trial_and_run(99)[0])
    bad = jf.trial_and_run(99)[1]
    bad["payload"]["metrics"] = {"rows": [[1, 2, 3], [4, 5, 6]]}
    with pytest.raises(Rejected):
        put(jdir, bad)


def test_absolute_evidence_path_rejected(jdir):
    put(jdir, jf.trial_and_run(99)[0])
    for bad_path in (
        HOME_PREFIXES[0] + "me/data.csv",
        "/etc/passwd",
        "../up.csv",
        "a/../../b.csv",
        "C:" + "\\" + "x.csv",
    ):
        run = jf.trial_and_run(99)[1]
        run["payload"]["evidence"] = [
            {"role": "report", "path": bad_path, "sha256": None, "bytes": None}
        ]
        with pytest.raises(Rejected) as exc:
            put(jdir, run)
        assert exc.value.code == "evidence_path_invalid"


def test_evidence_hashing_never_stores_contents(jdir, tmp_path):
    root = tmp_path / "ev"
    root.mkdir()
    (root / "report.txt").write_bytes(b"synthetic report body")
    put(jdir, jf.trial_and_run(99)[0])
    run = jf.trial_and_run(99)[1]
    run["payload"]["evidence"] = [
        {"role": "report", "path": "report.txt", "sha256": None, "bytes": None}
    ]
    store.write_events(
        jdir, [run], capture="contemporaneous", clock=jf.FakeClock(LATER), evidence_root=str(root)
    )
    log = Path(jdir, "events.jsonl").read_text()
    assert sha256_hex(b"synthetic report body") in log and "synthetic report body" not in log


def test_evidence_symlink_rejected(jdir, tmp_path):
    root = tmp_path / "ev"
    root.mkdir()
    (root / "real.txt").write_bytes(b"x")
    os.symlink(root / "real.txt", root / "link.txt")
    put(jdir, jf.trial_and_run(99)[0])
    run = jf.trial_and_run(99)[1]
    run["payload"]["evidence"] = [
        {"role": "report", "path": "link.txt", "sha256": None, "bytes": None}
    ]
    with pytest.raises(Rejected) as exc:
        store.write_events(
            jdir,
            [run],
            capture="contemporaneous",
            clock=jf.FakeClock(LATER),
            evidence_root=str(root),
        )
    assert exc.value.code == "evidence_symlink_rejected"


def test_hash_keys_not_redacted():
    digest = "0123456789abcdef" * 4  # contains a long digit run
    clean, _ = redact.redact_report(
        {
            "content_sha256": digest,
            "params_sha256": digest,
            "line_sha256": digest,
            "seq": 12345678,
            "note": "id 12345678901",
        }
    )
    assert clean["content_sha256"] == digest and clean["params_sha256"] == digest
    assert "[REDACTED]" in clean["note"]


def test_exempt_keys_still_mask_credentials():
    clean, n = redact.redact_report({"content_sha256": "Authorization: Bearer abcdef123456"})
    assert n >= 1 and "abcdef123456" not in clean["content_sha256"]  # pragma: allowlist secret


def test_user_paths_redacted_in_views(jdir):
    path_text = HOME_PREFIXES[0] + "someone/private/notes.txt"
    put(jdir, jf.ev("note", {"note_id": "n-path", "text": "kept at " + path_text}))
    s = views.build_snapshot(store.read_journal(jdir))
    dumped = json.dumps(s) + views.render_snapshot_md(s)
    assert path_text not in dumped and "someone" not in dumped
    assert "[REDACTED-PATH]" in dumped


def test_secret_text_redacted_in_views(jdir):
    put(
        jdir,
        jf.ev("note", {"note_id": "n-sec", "text": "Authorization: Bearer abcdef123456789 sent"}),
    )
    s = views.build_snapshot(store.read_journal(jdir))
    dumped = json.dumps(s) + views.render_snapshot_md(s)
    assert "abcdef123456789" not in dumped  # pragma: allowlist secret


def test_params_values_never_in_markdown_or_default_json(jdir):
    s = views.build_snapshot(store.read_journal(jdir))
    md = views.render_snapshot_md(s)
    assert "lookback" not in md and "lookback" not in json.dumps(s)
    assert "params_sha256" in json.dumps(s)


def test_error_messages_carry_no_raw_content(jdir):
    secret = "api_key=SUPERSECRETVALUE123"  # pragma: allowlist secret
    with pytest.raises(Rejected) as exc:
        put(
            jdir,
            jf.ev(
                "variant_rejected",
                {
                    "rejection_id": "x",
                    "scope": "variant",
                    "target_ids": ["t01"],
                    "category": "costs",
                    "reason": secret,
                    "reopen_criteria": ["a"],
                },
            ),
        )
    assert "SUPERSECRETVALUE123" not in str(exc.value)
