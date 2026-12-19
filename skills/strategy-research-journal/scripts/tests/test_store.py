"""Crash safety, locking, integrity and repair."""

import multiprocessing
import os
import stat
from pathlib import Path

import journal_fixtures as jf
import journal_store as store
import pytest
from journal_io import Rejected, StoreError

CLOCK_AFTER = "2026-07-01T00:00:00Z"


def fresh(tmp_path, events=None):
    path = tmp_path / "j"
    jf.make_journal(path, events=jf.declarations() if events is None else events)
    return str(path)


def notes(n, start=0):
    return [jf.ev("note", {"note_id": f"n{start + i:03d}", "text": f"note {i}"}) for i in range(n)]


def log_path(jdir):
    return Path(jdir, "events.jsonl")


def test_torn_fragment_blocks_writes_and_repair_restores(tmp_path):
    jdir = fresh(tmp_path)
    good = log_path(jdir).read_bytes()
    with open(log_path(jdir), "ab") as handle:
        handle.write(b'{"schema":"strategy_research_journal_event","seq":')
    j = store.read_journal(jdir)
    assert j.torn == {
        "fragment_bytes": len(b'{"schema":"strategy_research_journal_event","seq":'),
        "incomplete_batch_lines": 0,
    }
    import journal_views as jviews

    integrity = jviews.build_snapshot(j)["integrity"]
    assert integrity["status"] == "torn_tail"
    assert integrity["torn_fragment_bytes"] == j.torn["fragment_bytes"] > 0
    with pytest.raises(StoreError) as exc:
        store.write_events(
            jdir, notes(1), capture="contemporaneous", clock=jf.FakeClock(CLOCK_AFTER)
        )
    assert exc.value.code == "torn_tail"
    result = store.repair_torn_tail(jdir, clock=jf.FakeClock(CLOCK_AFTER))
    assert log_path(jdir).read_bytes() == good
    aside = Path(jdir, result["aside_file"])
    assert aside.is_file() and aside.name.startswith("events.torn-")
    assert result["moved_bytes"] == aside.stat().st_size
    store.write_events(jdir, notes(1), capture="contemporaneous", clock=jf.FakeClock(CLOCK_AFTER))


def test_bad_hash_on_terminated_last_line_is_integrity_broken(tmp_path):
    jdir = fresh(tmp_path)
    raw = log_path(jdir).read_bytes()
    lines = raw.split(b"\n")
    lines[-2] = lines[-2].replace(b"trend-tilt", b"trend-tilx")
    log_path(jdir).write_bytes(b"\n".join(lines))
    with pytest.raises(StoreError) as exc:
        store.read_journal(jdir)
    assert exc.value.code == "integrity_broken"
    with pytest.raises(StoreError):
        store.repair_torn_tail(jdir)


def test_mid_file_damage_and_deleted_middle_line(tmp_path):
    jdir = fresh(tmp_path)
    lines = log_path(jdir).read_bytes().split(b"\n")
    # drop a middle line: the hash chain and seq break
    log_path(jdir).write_bytes(b"\n".join(lines[:2] + lines[3:]))
    with pytest.raises(StoreError) as exc:
        store.read_journal(jdir)
    assert exc.value.code == "integrity_broken"


def test_mid_batch_crash_leaves_torn_tail_then_repairs(tmp_path, monkeypatch):
    jdir = fresh(tmp_path)
    before = log_path(jdir).read_bytes()
    real_write = os.write
    calls = {"n": 0}

    def flaky(fd, data):
        calls["n"] += 1
        if calls["n"] > 3:
            raise OSError("simulated crash")
        return real_write(fd, data)

    monkeypatch.setattr(os, "write", flaky)
    with pytest.raises(OSError):
        store.write_events(
            jdir, notes(5), capture="retrospective_import", clock=jf.FakeClock(CLOCK_AFTER)
        )
    monkeypatch.setattr(os, "write", real_write)
    j = store.read_journal(jdir)
    assert j.torn["incomplete_batch_lines"] == 3
    assert len(j.events) == len(before.split(b"\n")) - 1
    with pytest.raises(StoreError):
        store.write_events(
            jdir, notes(1), capture="contemporaneous", clock=jf.FakeClock(CLOCK_AFTER)
        )
    result = store.repair_torn_tail(jdir, clock=jf.FakeClock(CLOCK_AFTER))
    assert result["moved_bytes"] > 0
    assert log_path(jdir).read_bytes() == before
    out = store.write_events(
        jdir, notes(5), capture="retrospective_import", clock=jf.FakeClock(CLOCK_AFTER)
    )
    assert len(out["appended"]) == 5 and store.read_journal(jdir).torn is None


def _writer(jdir, start):
    clock = jf.FakeClock("2027-01-01T00:00:00Z", step=0)
    for i in range(50):
        store.write_events(jdir, notes(1, start + i), capture="contemporaneous", clock=clock)


def test_two_process_writers_keep_chain_and_seq(tmp_path):
    jdir = fresh(tmp_path)
    procs = [multiprocessing.Process(target=_writer, args=(jdir, s)) for s in (0, 1000)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
        assert p.exitcode == 0
    j = store.read_journal(jdir)
    assert j.torn is None
    seqs = [e["seq"] for e in j.events]
    assert seqs == list(range(1, len(seqs) + 1))
    assert len([e for e in j.events if e["type"] == "note"]) == 100


def test_lock_timeout_exits_1(tmp_path):
    jdir = fresh(tmp_path)
    with store.journal_lock(jdir, exclusive=True):
        with pytest.raises(StoreError) as exc:
            store.write_events(
                jdir,
                notes(1),
                capture="contemporaneous",
                clock=jf.FakeClock(CLOCK_AFTER),
                lock_timeout=0.2,
            )
    assert exc.value.code == "lock_timeout"


def test_clock_regression_refused(tmp_path):
    jdir = fresh(tmp_path)
    with pytest.raises(StoreError) as exc:
        store.write_events(
            jdir, notes(1), capture="contemporaneous", clock=lambda: "2020-01-01T00:00:00Z"
        )
    assert exc.value.code == "clock_regression"


def test_read_only_directory_reads_lock_free_without_lock_file(tmp_path):
    jdir = fresh(tmp_path)
    os.remove(os.path.join(jdir, ".journal.lock"))
    os.chmod(jdir, stat.S_IRUSR | stat.S_IXUSR)
    try:
        if os.access(jdir, os.W_OK):
            pytest.skip("cannot make the directory read-only here")
        j = store.read_journal(jdir)
        assert len(j.events) > 0
        assert not os.path.exists(os.path.join(jdir, ".journal.lock"))
    finally:
        os.chmod(jdir, stat.S_IRWXU)


def test_writer_creates_missing_lock_file(tmp_path):
    jdir = fresh(tmp_path)
    os.remove(os.path.join(jdir, ".journal.lock"))
    store.write_events(jdir, notes(1), capture="contemporaneous", clock=jf.FakeClock(CLOCK_AFTER))
    assert os.path.exists(os.path.join(jdir, ".journal.lock"))


def test_full_fsync_used_when_present(tmp_path, monkeypatch):
    import fcntl

    if os.uname().sysname != "Darwin":
        pytest.skip("F_FULLFSYNC is a macOS call")
    calls = []
    real = fcntl.fcntl
    monkeypatch.setattr(fcntl, "fcntl", lambda fd, cmd, *a: calls.append(cmd) or real(fd, cmd, *a))
    jdir = fresh(tmp_path)
    store.write_events(jdir, notes(1), capture="contemporaneous", clock=jf.FakeClock(CLOCK_AFTER))
    assert fcntl.F_FULLFSYNC in calls


def test_fsync_fallback_when_fullfsync_absent(tmp_path, monkeypatch):
    import fcntl

    monkeypatch.delattr(fcntl, "F_FULLFSYNC", raising=False)
    jdir = fresh(tmp_path)
    out = store.write_events(
        jdir, notes(1), capture="contemporaneous", clock=jf.FakeClock(CLOCK_AFTER)
    )
    assert len(out["appended"]) == 1


def test_init_refuses_existing_log(tmp_path):
    jdir = fresh(tmp_path)
    with pytest.raises(Rejected) as exc:
        store.init_journal(jdir, "jr-again", "Again")
    assert exc.value.code == "journal_exists"


def test_batch_is_all_or_nothing(tmp_path):
    jdir = fresh(tmp_path)
    before = log_path(jdir).read_bytes()
    batch = notes(3) + [
        jf.ev("note", {"note_id": "bad", "text": "x", "target_id": "no-such-entity"})
    ]
    with pytest.raises(Rejected):
        store.write_events(
            jdir, batch, capture="retrospective_import", clock=jf.FakeClock(CLOCK_AFTER)
        )
    assert log_path(jdir).read_bytes() == before


def test_dry_run_writes_nothing(tmp_path):
    jdir = fresh(tmp_path)
    before = log_path(jdir).read_bytes()
    out = store.write_events(
        jdir,
        notes(2),
        capture="retrospective_import",
        clock=jf.FakeClock(CLOCK_AFTER),
        dry_run=True,
    )
    assert len(out["appended"]) == 2 and out["dry_run"] is True
    assert log_path(jdir).read_bytes() == before


def test_batch_cap_allows_two_cells_per_grid_item(tmp_path):
    from journal_model import MAX_BATCH

    assert MAX_BATCH >= 2 * 5000 + 1000
