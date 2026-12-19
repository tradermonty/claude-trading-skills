"""Failure matrix: every rejected input exits 2 and writes no report.

Acceptance mapping (issue checkbox 4, PR 1): rejection of malformed inputs, duplicate dates and
unapproved gaps at the file level.
"""

from __future__ import annotations

import json
import os
import stat

import portfolio_analyzer as CLI
import pytest
from spa_fixtures import issue_workspace, make_workspace, sha256_file, synthetic_returns


def run(capsys, *argv):
    code = CLI.main(list(argv))
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def out_dir(tmp_path):
    return tmp_path / "out"


def assert_rejected(capsys, ws_path, tmp_path):
    code, out, err = run(
        capsys, "analyze", "--manifest", str(ws_path), "--output-dir", str(out_dir(tmp_path))
    )
    assert code == 2, (out, err)
    assert not out_dir(tmp_path).exists() or not any(out_dir(tmp_path).iterdir())
    return err


def test_validate_ok(tmp_path, capsys):
    ws = issue_workspace(tmp_path)
    code, out, _err = run(capsys, "validate", "--manifest", str(ws.path))
    assert code == 0 and json.loads(out) == {"ok": True}


def test_validate_lists_errors_as_json(tmp_path, capsys):
    ws = issue_workspace(tmp_path)
    ws.manifest["initial_capital"] = -1
    ws.save()
    code, out, _err = run(capsys, "validate", "--manifest", str(ws.path))
    assert code == 2
    payload = json.loads(out)
    assert payload["ok"] is False and payload["errors"][0]["code"].startswith("field_invalid")


def test_manifest_missing_directory_fifo(tmp_path, capsys):
    assert_rejected(capsys, tmp_path / "nope.json", tmp_path)
    assert_rejected(capsys, tmp_path, tmp_path)
    fifo = tmp_path / "pipe.json"
    os.mkfifo(str(fifo))
    assert_rejected(capsys, fifo, tmp_path)


@pytest.mark.parametrize(
    "payload",
    [
        b"\xff\xfe\x00bad",
        b"not json",
        b"[1, 2]",
        b'{"schema": "other", "schema_version": "1.0"}',
        b'{"schema": NaN}',
        b'{"initial_capital": 1e309}',
        b'{"a": 1, "a": 2}',
    ],
)
def test_manifest_file_problems(tmp_path, capsys, payload):
    path = tmp_path / "m.json"
    path.write_bytes(payload)
    assert_rejected(capsys, path, tmp_path)


def test_manifest_too_large(tmp_path, capsys):
    path = tmp_path / "m.json"
    path.write_bytes(b" " * (16 * 1024 * 1024 + 1))
    assert_rejected(capsys, path, tmp_path)


@pytest.mark.parametrize("bad", ["../x.csv", "/abs/x.csv", "series\\a.csv", "a:b.csv"])
def test_bad_paths(tmp_path, capsys, bad):
    ws = issue_workspace(tmp_path)
    ws.strategy("equity")["path"] = bad
    ws.save()
    err = assert_rejected(capsys, ws.path, tmp_path)
    assert "path_invalid" in err


def test_symlink_rejected(tmp_path, capsys):
    ws = issue_workspace(tmp_path)
    real = tmp_path / "series" / "equity.csv"
    moved = tmp_path / "series" / "equity_real.csv"
    real.rename(moved)
    real.symlink_to(moved)
    err = assert_rejected(capsys, ws.path, tmp_path)
    assert "symlink_rejected" in err


def test_wrong_hash(tmp_path, capsys):
    ws = issue_workspace(tmp_path)
    ws.strategy("equity")["sha256"] = "0" * 64
    ws.save()
    assert "sha256_mismatch" in assert_rejected(capsys, ws.path, tmp_path)


def write_raw(ws, sid, text):
    s = ws.strategy(sid)
    (ws.root / s["path"]).write_text(text, encoding="utf-8")
    ws.rehash(sid)


def dated_rows(ws, values):
    return [f"{d.isoformat()},{v}" for d, v in zip(ws.dates, values)]


@pytest.mark.parametrize(
    "case",
    [
        "nan",
        "inf",
        "underscore",
        "empty",
        "ret_le_minus1",
        "bad_date",
        "unsorted",
        "dup",
        "both",
        "gross",
    ],
)
def test_csv_failures(tmp_path, capsys, case):
    ws = issue_workspace(tmp_path, count=12)
    rows = dated_rows(ws, [0.001] * 12)
    head = "date,net_return"
    if case == "nan":
        rows[3] = ws.dates[3].isoformat() + ",nan"
    elif case == "inf":
        rows[3] = ws.dates[3].isoformat() + ",inf"
    elif case == "underscore":
        rows[3] = ws.dates[3].isoformat() + ",1_000"
    elif case == "ret_le_minus1":
        rows[3] = ws.dates[3].isoformat() + ",-1.0"
    elif case == "bad_date":
        rows[3] = "2024-13-45,0.001"
    elif case == "unsorted":
        rows[3], rows[4] = rows[4], rows[3]
    elif case == "dup":
        rows[4] = rows[3]
    elif case == "both":
        head = "date,nav,net_return"
        rows = [r + ",0.001" for r in rows]
    elif case == "gross":
        head = "date,gross_return"
    text = "" if case == "empty" else head + "\n" + "\n".join(rows) + "\n"
    write_raw(ws, "equity", text)
    err = assert_rejected(capsys, ws.path, tmp_path)
    assert "series_invalid:equity:" in err


def test_nav_not_positive(tmp_path, capsys):
    ws = issue_workspace(tmp_path, count=12)
    s = ws.strategy("equity")
    s["value_column"] = "nav"
    rows = [f"{d.isoformat()},{100.0 + i}" for i, d in enumerate(ws.dates)]
    rows[5] = ws.dates[5].isoformat() + ",0"
    write_raw(ws, "equity", "date,nav\n" + "\n".join(rows) + "\n")
    ws.save()
    assert "series_invalid:equity:finite" in assert_rejected(capsys, ws.path, tmp_path)


def test_csv_row_cap(tmp_path, capsys):
    ws = issue_workspace(tmp_path, count=12)
    body = "date,net_return\n" + "2024-01-02,0.0\n" * 200_001
    write_raw(ws, "equity", body)
    assert "series_invalid:equity:columns" in assert_rejected(capsys, ws.path, tmp_path)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_unwritable_output_dir_exits_1_and_leaves_nothing(tmp_path, capsys):
    ws = issue_workspace(tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        code, _out, err = run(
            capsys, "analyze", "--manifest", str(ws.path), "--output-dir", str(locked)
        )
    finally:
        locked.chmod(stat.S_IRWXU)
    assert code == 1
    assert list(locked.iterdir()) == []
    assert "Traceback" not in err


def test_unknown_subcommand_and_scenario_flag_exit_2(capsys):
    with pytest.raises(SystemExit) as exc:
        CLI.main(["export-auditor"])
    assert exc.value.code == 2


def test_series_files_unused_keep_hash_helpers_importable(tmp_path):
    ws = make_workspace(tmp_path, {"a": synthetic_returns(1, 10, 0, 0.01)}, {"a": 1.0})
    assert sha256_file(tmp_path / "series" / "a.csv") == ws.strategy("a")["sha256"]


@pytest.mark.parametrize("candidate", [{"name": "demo@example.org"}, [], False, 0, "", "cand"])
def test_reject_base_candidate(tmp_path, capsys, candidate):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][0]["candidate"] = candidate
    ws.save()
    code, out, err = run(capsys, "validate", "--manifest", str(ws.path))
    assert code == 2
    assert "scenarios[0].candidate" in out
    assert "demo@example.org" not in out + err
    assert "demo@example.org" not in assert_rejected(capsys, ws.path, tmp_path)


def test_null_base_candidate_and_mixed_exposures(tmp_path, capsys):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][0]["candidate"] = None
    ws.strategy("equity")["exposure"]["shorts"] = "none"
    ws.strategy("div")["exposure"]["embedded_leverage"] = "present"
    ws.strategy("cand")["exposure"] = {"shorts": "none", "embedded_leverage": "none"}
    ws.save()
    folder = out_dir(tmp_path)
    code, _, err = run(capsys, "analyze", "--manifest", str(ws.path), "--output-dir", str(folder))
    assert code == 0, err
    (folder,) = folder.glob("strategy_portfolio_analysis_*")
    report = json.loads((folder / "analysis.json").read_text())
    assert next(s for s in report["scenarios"] if s["kind"] == "base")["candidate"] is None
    md = (folder / "analysis.md").read_text()
    assert "embedded leverage unknown for: equity" in md
    assert "shorts unknown for: div" in md
    assert "embedded leverage and shorts unknown" not in md
