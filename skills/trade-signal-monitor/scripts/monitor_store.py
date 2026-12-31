"""Recoverable single-writer publication of a view and its append-only events."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from monitor_engine import Monitor
from monitor_inputs import digest


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate object key")
    return result


def read_json(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if not isinstance(value, dict):
        raise ValueError("expected an object")
    return value


def _encode(value):
    return (
        json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n"
    ).encode()


def _atomic(path, wire):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(wire)
            out.flush()
            os.fsync(out.fileno())
        except OSError:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _writer(folder):
    """Serialize CLI invocations, including recovery. Process death releases the lock."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".writer").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _load(path):
    record = read_json(path)
    if record.pop("checksum", None) != digest(record):
        raise ValueError("monitor state failed consistency check")
    return record


def _seal(value):
    return _encode({**value, "checksum": digest(value)})


def _finish(folder, pending):
    """Complete an interrupted append, including a partially written last line."""
    block = b"".join(_encode(event) for event in pending["events"])
    view = pending["view"]
    offset = view["journal_bytes"] - len(block)
    journal = folder / "events.jsonl"
    if offset < 0 or (offset and not journal.exists()):
        raise ValueError("journal missing")
    with journal.open("a+b") as log:
        count = log.tell() - offset
        if not 0 <= count <= len(block):
            raise ValueError("unexpected journal length")
        log.seek(offset)
        if log.read() != block[:count]:
            raise ValueError("unexpected journal suffix")
        log.write(block[count:])
        log.flush()
        os.fsync(log.fileno())
    _atomic(folder / "current.json", _seal(view))
    (folder / ".pending.json").unlink()


def _resume(folder, watchlist_id, confirmations):
    stage = folder / ".pending.json"
    if stage.exists():
        _finish(folder, _load(stage))
    saved = folder / "current.json"
    journal = folder / "events.jsonl"
    if not saved.exists():
        if journal.exists():
            raise ValueError("refusing to overwrite orphaned journal")
        return Monitor(watchlist_id, confirmations), 0
    view = _load(saved)
    if view["watchlist_id"] != watchlist_id or view["confirmations"] != confirmations:
        raise ValueError("store belongs to another watchlist or confirmation policy")
    offset = view["journal_bytes"]
    if not journal.is_file() or journal.stat().st_size != offset:
        raise ValueError("journal and snapshot disagree")
    return Monitor.restore(view), offset


def step(folder, watchlist_id, now, *, snapshot=None, decisions=None, confirmations=2):
    """Commit a pair or a clock-only tick. Return the view and changes of this invocation."""
    folder = Path(folder)
    if (snapshot is None) != (decisions is None):
        raise ValueError("provide a matching snapshot and decisions")
    with _writer(folder):
        monitor, offset = _resume(folder, watchlist_id, confirmations)
        if snapshot is None:
            events = monitor.expire(now)
        else:
            events = monitor.update(snapshot, decisions, now)
        view = monitor.view()
        view["journal_bytes"] = offset + sum(len(_encode(e)) for e in events)
        pending = {"view": view, "events": events}
        _atomic(folder / ".pending.json", _seal(pending))
        _finish(folder, pending)
        return view, events
