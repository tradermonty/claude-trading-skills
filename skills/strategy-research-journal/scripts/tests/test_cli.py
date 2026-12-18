"""CLI exit codes, stderr discipline and the query, diff and snapshot commands."""

import json
import subprocess
import sys
from pathlib import Path

import journal
import journal_fixtures as jf
import journal_store as store
import pytest

SCRIPTS = Path(__file__).resolve().parents[1]


@pytest.fixture()
def jdir(tmp_path):
    path = tmp_path / "journal"
    jf.make_journal(path)
    return str(path)


def run_cli(*argv):
    return journal.main(list(argv))


def test_init_creates_journal_and_refuses_overwrite(tmp_path, capsys):
    target = str(tmp_path / "new")
    assert run_cli("init", "--journal", target, "--journal-id", "jr-1", "--title", "T") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["journal_id"] == "jr-1"
    assert (tmp_path / "new" / ".journal.lock").exists()
    assert run_cli("init", "--journal", target, "--journal-id", "jr-1", "--title", "T") == 2
    assert capsys.readouterr().err.startswith("error:")


def test_append_prints_event_id_and_seq(jdir, tmp_path, capsys):
    event = tmp_path / "e.json"
    event.write_text(json.dumps(jf.ev("note", {"note_id": "n-cli", "text": "hello"}, "ev-n-cli")))
    assert run_cli("append", "--journal", jdir, "--event", str(event)) == 0
    line = capsys.readouterr().out.split()
    assert line[0] == "ev-n-cli" and line[1].isdigit()


def test_append_rejected_event_exits_2_with_stderr_only(jdir, tmp_path, capsys):
    event = tmp_path / "e.json"
    event.write_text(json.dumps({"type": "note", "payload": {"note_id": "Bad Id", "text": "x"}}))
    assert run_cli("append", "--journal", jdir, "--event", str(event)) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "schema_invalid" in captured.err
    assert "Bad Id" not in captured.err  # no raw input content in messages


def test_import_dry_run_then_real_and_conflict(tmp_path, capsys):
    target = str(tmp_path / "j")
    jf.make_journal(target, events=[])
    src = tmp_path / "events.json"
    src.write_text(json.dumps(jf.declarations()))
    assert run_cli("import", "--journal", target, "--file", str(src), "--dry-run") == 0
    assert json.loads(capsys.readouterr().out)["dry_run"] is True
    assert run_cli("import", "--journal", target, "--file", str(src)) == 0
    first = json.loads(capsys.readouterr().out)
    assert len(first["appended"]) == len(jf.declarations())
    assert run_cli("import", "--journal", target, "--file", str(src)) == 0
    assert json.loads(capsys.readouterr().out)["duplicates_skipped"] == len(jf.declarations())
    bad = jf.declarations()
    bad[0]["payload"]["mechanism"] = "something else"
    src.write_text(json.dumps(bad))
    assert run_cli("import", "--journal", target, "--file", str(src)) == 2


def test_import_accepts_jsonl(tmp_path, capsys):
    target = str(tmp_path / "j")
    jf.make_journal(target, events=[])
    src = tmp_path / "events.jsonl"
    src.write_text("\n".join(json.dumps(e) for e in jf.declarations()) + "\n")
    assert run_cli("import", "--journal", target, "--file", str(src)) == 0


def test_validate_reports_and_integrity_exit_1(jdir, capsys):
    assert run_cli("validate", "--journal", jdir) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rule_violations"] == [] and report["events"] > 10
    log = Path(jdir, "events.jsonl")
    log.write_bytes(log.read_bytes().replace(b"Momentum", b"Momentom", 1))
    assert run_cli("validate", "--journal", jdir) == 1
    assert "integrity_broken" in capsys.readouterr().err


def test_repair_command(jdir, capsys):
    with open(Path(jdir, "events.jsonl"), "ab") as handle:
        handle.write(b"{torn")
    assert run_cli("repair", "--journal", jdir) == 2  # the explicit flag is required
    capsys.readouterr()
    assert run_cli("repair", "--journal", jdir, "--truncate-torn-tail") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["moved_bytes"] == len(b"{torn")


def test_lock_timeout_exit_1(jdir, tmp_path, capsys):
    event = tmp_path / "e.json"
    event.write_text(json.dumps(jf.ev("note", {"note_id": "n-lock", "text": "x"})))
    with store.journal_lock(jdir, exclusive=True):
        rc = run_cli("append", "--journal", jdir, "--event", str(event), "--lock-timeout", "0.2")
    assert rc == 1 and "lock_timeout" in capsys.readouterr().err


def test_usage_error_exits_2():
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "journal.py"), "append"], capture_output=True, text=True
    )
    assert proc.returncode == 2 and proc.stdout == ""


def test_help_lists_commands():
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "journal.py"), "--help"], capture_output=True, text=True
    )
    assert proc.returncode == 0 and "usage:" in proc.stdout and "snapshot" in proc.stdout


def test_query_family_trial_tried_params_rejected_and_open_questions(jdir, tmp_path, capsys):
    assert run_cli("query", "--journal", jdir, "--family", "trend-tilt") == 0
    fam = json.loads(capsys.readouterr().out)
    assert fam["family"]["counts"]["scored_trials"] == 10
    assert run_cli("query", "--journal", jdir, "--trial", "t07") == 0
    one = json.loads(capsys.readouterr().out)
    assert one["trial"]["trial_id"] == "t07" and len(one["trial"]["runs"]) == 2
    assert "params" not in one["trial"] and len(one["trial"]["params_sha256"]) == 64
    params = tmp_path / "p.json"
    params.write_text(json.dumps({"lookback": 55, "top_n": 17}))
    assert run_cli("query", "--journal", jdir, "--tried-params", str(params)) == 0
    tried = json.loads(capsys.readouterr().out)
    assert tried["matches"]["exact"] == [] or tried["matches"]["exact"][0]["trial_id"] == "t07"
    params.write_text(json.dumps({"lookback": 99}))
    assert run_cli("query", "--journal", jdir, "--tried-params", str(params)) == 0
    assert json.loads(capsys.readouterr().out)["matches"] == {
        "exact": [],
        "same_params_other_context": [],
    }
    assert run_cli("query", "--journal", jdir, "--rejected", "--category", "costs") == 0
    rej = json.loads(capsys.readouterr().out)
    assert sorted(r["target_ids"][0] for r in rej["rejected"]) == ["t01", "t02", "t03"]
    assert run_cli("query", "--journal", jdir, "--open-questions") == 0
    assert json.loads(capsys.readouterr().out)["open_questions"] == []


def test_query_tried_params_exact_requires_same_data(jdir, tmp_path, capsys):
    params = tmp_path / "p.json"
    params.write_text(json.dumps({"lookback": 55, "top_n": 17}))  # t07: 20 + 35, 10 + 7
    assert run_cli("query", "--journal", jdir, "--tried-params", str(params)) == 0
    out = json.loads(capsys.readouterr().out)
    assert [m["trial_id"] for m in out["matches"]["exact"]] == ["t07"]
    assert out["matches"]["exact"][0]["status"] == "selected"


def test_query_markdown_never_shows_params(jdir, capsys):
    assert run_cli("query", "--journal", jdir, "--trial", "t07", "--format", "md") == 0
    text = capsys.readouterr().out
    assert "lookback" not in text and "params_sha256" in text
    assert run_cli("query", "--journal", jdir, "--trial", "t07", "--include-params") == 0
    assert json.loads(capsys.readouterr().out)["trial"]["params"] == {"lookback": 55, "top_n": 17}


def test_diff_command_writes_files(jdir, tmp_path, capsys):
    out = tmp_path / "out"
    assert (
        run_cli("diff", "--journal", jdir, "--from", "r1", "--to", "r2", "--output-dir", str(out))
        == 0
    )
    names = sorted(p.name for p in out.iterdir())
    assert any(
        n.startswith("strategy_research_journal_diff_r1_r2_") and n.endswith(".json") for n in names
    )
    assert any(n.endswith(".md") for n in names)
    data = json.loads(next(p for p in out.iterdir() if p.suffix == ".json").read_text())
    assert data["schema"] == "strategy_research_journal_diff"


def test_snapshot_family_filter_and_as_of(jdir, tmp_path):
    out = tmp_path / "out"
    assert (
        run_cli(
            "snapshot",
            "--journal",
            jdir,
            "--family",
            jf.FAMILY,
            "--as-of",
            "2026-06-01",
            "--output-dir",
            str(out),
        )
        == 0
    )
    data = json.loads(next(p for p in out.iterdir() if p.suffix == ".json").read_text())
    assert data["schema"] == "strategy_research_journal_snapshot" and data["as_of"].startswith(
        "2026-06-01T23:59:59"
    )


def test_unknown_entity_query_exits_2(jdir, capsys):
    assert run_cli("query", "--journal", jdir, "--family", "no-such-family") == 2
    assert "reference_unresolved" in capsys.readouterr().err


def test_lone_surrogate_args_are_rejected_not_crashed(tmp_path, capsys):
    target = str(tmp_path / "new")
    assert run_cli("init", "--journal", target, "--journal-id", "jr-1", "--title", "\udcff") == 2
    err = capsys.readouterr().err
    assert err.startswith("error:") and "Traceback" not in err


def test_lone_surrogate_in_event_file_is_rejected(jdir, tmp_path, capsys):
    event = tmp_path / "e.json"
    event.write_text('{"type":"note","payload":{"note_id":"n-s","text":"bad \\ud800 text"}}')
    assert run_cli("append", "--journal", jdir, "--event", str(event)) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_unexpected_exception_is_one_line_exit_1(jdir, monkeypatch, capsys):
    def boom(args):
        raise RuntimeError("secret detail")

    monkeypatch.setitem(journal.COMMANDS, "validate", boom)
    assert run_cli("validate", "--journal", jdir) == 1
    err = capsys.readouterr().err
    assert err == "error: internal failure (RuntimeError)\n"


def test_init_invalid_id_creates_nothing(tmp_path, capsys):
    target = tmp_path / "never"
    assert run_cli("init", "--journal", str(target), "--journal-id", "Bad Id!", "--title", "T") == 2
    assert not target.exists()


def test_query_bad_data_period_exits_2(jdir, tmp_path, capsys):
    params = tmp_path / "p.json"
    params.write_text('{"lookback": 55}')
    for bad in ("garbage..", "2020-01-01", "2021-01-01..2020-01-01", "x..y"):
        assert (
            run_cli("query", "--journal", jdir, "--tried-params", str(params), "--data-period", bad)
            == 2
        )
    capsys.readouterr()


def test_include_params_redacts_values_keeps_keys(tmp_path, capsys):
    path = tmp_path / "j"
    home = "/" + "Users" + "/someone/data.csv"
    odd = jf.trial_and_run(99)
    odd[0]["payload"]["params"] = {
        "source": home,
        "note": "api_key=SUPERSECRETVALUE123",
    }  # pragma: allowlist secret
    jf.make_journal(path, events=jf.declarations() + odd)
    assert run_cli("query", "--journal", str(path), "--trial", "t99", "--include-params") == 0
    out = capsys.readouterr().out
    assert "someone" not in out and "SUPERSECRETVALUE123" not in out
    data = json.loads(out)
    assert set(data["trial"]["params"]) == {"source", "note"}
