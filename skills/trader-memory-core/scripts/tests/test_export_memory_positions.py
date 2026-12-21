"""Read-only export of real trader-memory records into a reconciliation snapshot."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import export_memory_positions as export
import pytest
import thesis_store as store
import yaml

STAMP = "2026-10-20T12:00:00Z"
OPEN = "2026-10-18T14:30:00Z"
TRIM = "2026-10-19T15:00:00Z"
SCOPE = "paper_demo"
CLI = Path(export.__file__)


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "_now_iso", lambda: OPEN)
    return tmp_path / "private_state"


def _register(state, ticker):
    return store.register(
        state,
        {
            "ticker": ticker,
            "thesis_type": "dividend_income",
            "thesis_statement": "private thesis details",
            "origin": {"skill": "test", "output_file": "private_file.json"},
            "_source_date": "2026-10-17",
        },
    )


def _open(state, ticker="FICTA", shares=10):
    tid = _register(state, ticker)
    store.transition(state, tid, "ENTRY_READY", "reviewed")
    store.open_position(state, tid, 100, OPEN, shares=shares)
    return tid


def _args(state, *ids):
    mapping = state.parent / "accounts.json"
    mapping.write_text(json.dumps(dict.fromkeys(ids, SCOPE)), encoding="utf-8")
    return [
        "--state-dir",
        str(state),
        "--account-map",
        str(mapping),
        "--account-scope",
        SCOPE,
        "--as-of",
        STAMP,
        "--confirm-complete",
    ]


def _contents(state):
    return {p.name: p.read_bytes() for p in state.iterdir()}


def _blocked(args, capsys):
    assert export.main(args) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("ERROR:")
    for private in ("private", "paper_demo", "FICTA", "th_ficta", "Traceback"):
        assert private not in output.err


def test_export_complete_frozen_state(state):
    active = _open(state, "FICTB", 0.125)
    partial = _open(state)
    store.trim(state, partial, 4, 115, TRIM)
    _register(state, "IDEA")
    ready = _register(state, "READY")
    store.transition(state, ready, "ENTRY_READY", "waiting")
    closed = _open(state, "EXIT")
    store.trim(state, closed, 10, 120, TRIM)
    (state / ".lock").unlink()
    args = _args(state, active, partial)
    before = _contents(state)
    result = subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=state.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "schema_version": 1,
        "account_scope": SCOPE,
        "as_of": "2026-10-20T12:00:00+00:00",
        "complete": True,
        "positions": [
            {"symbol": "FICTA", "asset_type": "equity", "direction": "LONG", "quantity": "6"},
            {"symbol": "FICTB", "asset_type": "equity", "direction": "LONG", "quantity": "0.125"},
        ],
    }
    assert _contents(state) == before


@pytest.mark.parametrize(
    ("shares", "sales", "expected", "incorrect"),
    [
        (10, [4], "6", 7),
        # Do not round away extra digits in the recorded balance.
        (7.86, [4], "3.86", 3.860000001),
        # Rounding only after both sales would give 0.75308643.
        (1, [0.123456784, 0.123456784], "0.75308644", 0.75308643),
    ],
)
def test_remaining_must_match_each_rounded_trim(state, capsys, shares, sales, expected, incorrect):
    tid = _open(state, shares=shares)
    for sold in sales:
        store.trim(state, tid, sold, 115, TRIM)
    args = _args(state, tid)
    assert export.main(args) == 0
    assert json.loads(capsys.readouterr().out)["positions"][0]["quantity"] == expected

    # The index is unchanged and the wrong balance is still in the store's valid range.
    thesis = store.get(state, tid)
    thesis["position"]["shares_remaining"] = incorrect
    (state / f"{tid}.yaml").write_text(yaml.safe_dump(thesis), encoding="utf-8")
    before = _contents(state)
    output = state.parent / "memory.json"
    _blocked([*args, "--output", str(output)], capsys)
    assert not output.exists()
    assert _contents(state) == before


@pytest.mark.parametrize("problem", ["empty", "missing", "unexpected", "lossy"])
def test_ambiguous_trim_history_blocks_export(state, capsys, problem):
    tid = _open(state)
    store.trim(state, tid, 4, 115, TRIM)
    thesis = store.get(state, tid)
    history = thesis["status_history"]
    if problem == "empty":
        history.clear()
    elif problem == "missing":
        del history[-1]["shares_sold"]
    elif problem == "unexpected":
        history[-2]["shares_sold"] = 1
    encoded = yaml.safe_dump(thesis)
    if problem == "lossy":
        encoded = encoded.replace("shares_sold: 4\n", "shares_sold: 4.0000000000000001\n")
    (state / f"{tid}.yaml").write_text(encoded, encoding="utf-8")
    _blocked(_args(state, tid), capsys)


def test_empty_requires_existing_index_and_confirmation(state, capsys):
    args = _args(state)
    _blocked(args, capsys)
    assert not state.exists()
    state.mkdir()
    _blocked(args, capsys)
    (state / store.INDEX_FILE).write_text('{"version":1,"theses":{}}', encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        export.main(args[:-1])
    assert exc.value.code == 2
    capsys.readouterr()
    assert export.main(args) == 0
    assert json.loads(capsys.readouterr().out)["positions"] == []


@pytest.mark.parametrize("problem", ["missing", "extra", "wrong", "repeat", "malformed"])
def test_unverified_account_blocks_export(state, capsys, problem):
    tid = _open(state)
    args = _args(state, tid)
    Path(args[3]).write_text(
        {
            "missing": "{}",
            "extra": json.dumps({tid: SCOPE, "unknown": SCOPE}),
            "wrong": json.dumps({tid: "private_other"}),
            "repeat": f'{{"{tid}":"private_other","{tid}":"{SCOPE}"}}',
            "malformed": "{private",
        }[problem],
        encoding="utf-8",
    )
    _blocked(args, capsys)


@pytest.mark.parametrize("problem", ["missing", "orphan", "id", "stale", "duplicate", "broken"])
def test_all_files_and_index_must_agree_even_for_excluded_theses(state, capsys, problem):
    active = _open(state)
    other = _register(state, "OTHER")
    index = state / store.INDEX_FILE
    data = json.loads(index.read_text(encoding="utf-8"))
    path = state / f"{other}.yaml"
    if problem == "missing":
        del data["theses"][other]
    elif problem == "orphan":
        path.unlink()
    elif problem == "id":
        path.write_text(path.read_text(encoding="utf-8").replace(other, active), encoding="utf-8")
    elif problem == "stale":
        data["theses"][other]["status"] = "CLOSED"
    elif problem == "duplicate":
        path.write_text(path.read_text(encoding="utf-8") + "status: IDEA\n", encoding="utf-8")
    else:
        path.write_text("origin: [private", encoding="utf-8")
    index.write_text(json.dumps(data), encoding="utf-8")
    before = _contents(state)
    _blocked(_args(state, active), capsys)
    assert _contents(state) == before


@pytest.mark.parametrize(
    "position",
    [
        None,
        {"shares": 10},
        {"shares_remaining": 10},
        {"shares": 10, "shares_remaining": 0},
        {"shares": 10, "shares_remaining": True},
        {"shares": 10, "shares_remaining": float("nan")},
        {"shares": 1e-13, "shares_remaining": 1e-13},
        {"shares": 10, "shares_remaining": 10, "direction": "SHORT"},
    ],
)
def test_invalid_or_legacy_position(state, capsys, position):
    tid = _open(state)
    thesis = store.get(state, tid)
    thesis["position"] = position
    (state / f"{tid}.yaml").write_text(yaml.safe_dump(thesis), encoding="utf-8")
    _blocked(_args(state, tid), capsys)


def test_open_future_not_silently_omitted(state, capsys):
    tid = _register(state, "ES")
    store.transition(state, tid, "ENTRY_READY", "reviewed")
    store.open_position(
        state,
        tid,
        5000,
        OPEN,
        contracts=1,
        multiplier=50,
        direction="LONG",
        contract_currency="USD",
    )
    _blocked(_args(state, tid), capsys)


def test_duplicate_symbol_after_normalization(state, capsys):
    first = _open(state)
    second = _open(state, "FICTB")
    thesis = store.get(state, second)
    thesis["ticker"] = "ficta"
    (state / f"{second}.yaml").write_text(yaml.safe_dump(thesis), encoding="utf-8")
    store.rebuild_index(state)
    _blocked(_args(state, first, second), capsys)


@pytest.mark.parametrize("stamp", ["2026-10-20T12:00:00", "2026-10-17T14:00:00Z", "not-a-date"])
def test_bad_capture_time(state, capsys, stamp):
    args = _args(state, _open(state))
    args[7] = stamp
    _blocked(args, capsys)


def test_reject_change_during_capture(state, monkeypatch, capsys):
    args = _args(state, _open(state))
    capture = export._capture

    def changing(directory):
        files = capture(directory)
        with (directory / store.INDEX_FILE).open("a", encoding="utf-8") as stream:
            stream.write("\n")
        return files

    monkeypatch.setattr(export, "_capture", changing)
    _blocked(args, capsys)


def test_new_private_file_only_outside_store(state, capsys):
    args = _args(state, _open(state, shares=1e-12))
    _blocked([*args, "--output", str(state / "snapshot.json")], capsys)
    assert not (state / "snapshot.json").exists()
    output = state.parent / "memory.json"
    args.extend(["--output", str(output)])
    assert export.main(args) == 0
    assert capsys.readouterr().out == "Normalized memory snapshot written.\n"
    before = output.read_bytes()
    assert json.loads(before)["positions"][0]["quantity"] == "0.000000000001"
    if os.name == "posix":
        assert not stat.S_IMODE(output.stat().st_mode) & 0o077
    _blocked(args, capsys)
    assert output.read_bytes() == before


def test_legacy_invalidation_does_not_block_export_of_open_positions(state, capsys):
    active = _open(state, "OPEN")
    retired = _open(state, "OLD")
    thesis = store.terminate(state, retired, "INVALIDATED", "old")
    del thesis["status_history"][-1]["unpriced_shares"]
    del thesis["outcome"]["unpriced_shares"]
    (state / f"{retired}.yaml").write_text(yaml.safe_dump(thesis), encoding="utf-8")
    before = _contents(state)
    assert export.main(_args(state, active)) == 0
    assert [row["symbol"] for row in json.loads(capsys.readouterr().out)["positions"]] == ["OPEN"]
    assert _contents(state) == before
