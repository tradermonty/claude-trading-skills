"""Append-only JSONL store: lock, crash-safe writes, hash chain, batches and repair.

Write protocol: exclusive lock, read and verify the whole log, validate the whole batch,
read the clock once, then one ``O_APPEND`` write per line followed by fsync. A crash can
only leave a detectable tail (a torn fragment or an incomplete batch). Nothing here
rewrites committed bytes except ``init`` and ``repair``, which use temp file plus rename.
"""

from __future__ import annotations

import copy
import errno
import math
import os
import time
from contextlib import contextmanager

from journal_counts import SCORING
from journal_io import (
    ZERO_HASH,
    JsonRejected,
    Rejected,
    StoreError,
    canonical_bytes,
    hash_evidence,
    int_total,
    sha256_hex,
    strict_loads_bytes,
    system_clock,
    valid_datetime,
)
from journal_model import (
    INPUT_KEYS,
    MAX_BATCH,
    MAX_LINE_BYTES,
    MAX_LOG_BYTES,
    MAX_LOG_EVENTS,
    SCHEMA,
    SCHEMA_VERSION,
    WRITER_FIELDS,
    check_stored_event,
    normalize_event,
)
from journal_rules import check_event, dependent_violations
from journal_state import State, fold

LOG_NAME = "events.jsonl"
LOCK_NAME = ".journal.lock"
DEFAULT_LOCK_TIMEOUT = 30.0
# A stored line carries exactly the model's input keys: the envelope and the writer fields.
STORED_KEYS = INPUT_KEYS


# ---------------------------------------------------------------------------
# Locking
# ---------------------------------------------------------------------------


def _try_lock(fd, exclusive):
    if os.name == "nt":
        import msvcrt

        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
            return False
        raise
    return True


def _unlock(fd):
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def journal_lock(directory, exclusive, timeout=DEFAULT_LOCK_TIMEOUT):
    """Exclusive lock for writers, shared lock for readers.

    A writer creates ``.journal.lock`` when the directory is writable. Readers only lock
    when the file exists; a read-only directory is read lock-free and never gets a file.
    """
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout < 0
    ):
        raise StoreError("lock_timeout_invalid", "lock timeout must be a finite nonnegative number")
    lock_path = os.path.join(directory, LOCK_NAME)
    writable = os.access(directory, os.W_OK)
    if exclusive and not writable:
        raise StoreError("not_writable", "journal directory is not writable")
    if not exclusive and (not writable or not os.path.exists(lock_path)):
        yield
        return
    try:
        fd = os.open(lock_path, os.O_RDWR | (os.O_CREAT if exclusive else 0), 0o600)
    except OSError:
        if exclusive:
            raise StoreError("lock_unavailable", "cannot open the lock file") from None
        yield
        return
    try:
        if os.name == "nt":
            exclusive = True
        deadline = time.monotonic() + timeout
        while not _try_lock(fd, exclusive):
            if time.monotonic() >= deadline:
                raise StoreError("lock_timeout", "another writer holds the journal lock")
            time.sleep(0.01)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Durable writes
# ---------------------------------------------------------------------------


def _fsync(fd):
    os.fsync(fd)
    if hasattr(os, "uname") and os.uname().sysname == "Darwin":
        import fcntl

        full = getattr(fcntl, "F_FULLFSYNC", None)
        if full is not None:
            try:
                fcntl.fcntl(fd, full)
            except OSError:
                pass


def _fsync_dir(directory):
    if os.name == "nt":
        return
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_all(fd, data):
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def atomic_replace(path, data):
    """Temp file, fsync, rename, directory fsync."""
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        _write_all(fd, data)
        _fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    _fsync_dir(os.path.dirname(path) or ".")


def append_lines(path, lines):
    """One ``O_APPEND`` write per line, then fsync. Lines are complete, newline-ended."""
    fd = os.open(path, os.O_WRONLY | os.O_APPEND)
    try:
        for line in lines:
            _write_all(fd, line)
        _fsync(fd)
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Read and verify
# ---------------------------------------------------------------------------


class Journal:
    """A verified read of the log."""

    def __init__(self, events, kept_len, raw_len, torn, last_hash):
        self.events = events
        self.kept_len = kept_len
        self.raw_len = raw_len
        self.torn = torn
        self.last_hash = last_hash


def _line_core(ev):
    return {k: v for k, v in ev.items() if k != "line_sha256"}


def _check_line(raw, expect_seq, prev_hash, prev_recorded):
    try:
        ev = strict_loads_bytes(raw)
    except JsonRejected:
        raise StoreError("integrity_broken", f"line {expect_seq} is not valid JSON") from None
    bad = None
    if (
        not isinstance(ev, dict)
        or ev.get("schema") != SCHEMA
        or ev.get("schema_version") != SCHEMA_VERSION
    ):
        bad = "schema"
    elif canonical_bytes(ev) != raw:
        bad = "not canonical"
    elif sha256_hex(canonical_bytes(_line_core(ev))) != ev.get("line_sha256"):
        bad = "line_sha256"
    elif (
        not isinstance(ev.get("seq"), int)
        or isinstance(ev.get("seq"), bool)
        or ev["seq"] != expect_seq
    ):
        bad = "seq"
    elif ev.get("prev_line_sha256") != prev_hash:
        bad = "chain"
    if bad:
        raise StoreError("integrity_broken", f"line {expect_seq} fails verification ({bad})")
    keys = set(ev)
    if keys != STORED_KEYS:
        missing = sorted(STORED_KEYS - keys)
        detail = (
            "missing " + ", ".join(missing)
            if missing
            else "unknown keys: " + ", ".join(sorted(keys - STORED_KEYS)[:5])
        )
        raise StoreError("integrity_broken", f"line {expect_seq} fails verification ({detail})")
    try:
        check_stored_event(ev)
    except Rejected as exc:
        raise StoreError(
            "integrity_broken", f"line {expect_seq} fails verification ({exc})"
        ) from None
    if prev_recorded is not None and ev["recorded_at"] < prev_recorded:
        raise StoreError(
            "integrity_broken", f"line {expect_seq} fails verification (recorded_at order)"
        )
    return ev


def _check_supersedes(ev, known_types):
    """A correction names an event on an earlier line and keeps its type (a retraction may
    name any type). Then remember this line's event ID and type.

    The writer refuses both cases, so only a log edited by hand reaches here. Without this
    check the fold fails on the missing event or on a payload of the wrong type.
    """
    target = ev["supersedes"]
    if target is not None:
        bad = None
        if target not in known_types:
            bad = "supersedes names no earlier event"
        elif ev["type"] not in ("event_retracted", known_types[target]):
            bad = "supersedes names an event of another type"
        if bad:
            raise StoreError(
                "integrity_broken", "line {} fails verification ({})".format(ev["seq"], bad)
            )
    known_types[ev["event_id"]] = ev["type"]


def _batch_marker(ev):
    batch = ev.get("batch")
    if (
        not isinstance(batch, dict)
        or set(batch) != {"id", "index", "size"}
        or not isinstance(batch["index"], int)
        or not isinstance(batch["size"], int)
        or not 0 <= batch["index"] < batch["size"]
    ):
        raise StoreError("integrity_broken", "line {} has a bad batch marker".format(ev.get("seq")))
    return batch


def verify_log(raw):
    """Verify raw log bytes. Returns a ``Journal`` or raises ``StoreError``."""
    cut = raw.rfind(b"\n")
    complete, tail = raw[: cut + 1], raw[cut + 1 :]
    lines = complete.split(b"\n")[:-1] if complete else []
    events, prev_hash, prev_recorded = [], ZERO_HASH, None
    open_batch, open_start = None, 0
    kept_len, offset = 0, 0
    known_types = {}
    for idx, line in enumerate(lines, start=1):
        ev = _check_line(line, idx, prev_hash, prev_recorded)
        _check_supersedes(ev, known_types)
        marker = _batch_marker(ev)
        if open_batch is None:
            if marker["index"] != 0:
                raise StoreError("integrity_broken", f"line {idx} starts inside a batch")
            open_batch, open_start = dict(marker), len(events)
        elif (
            marker["id"] != open_batch["id"]
            or marker["size"] != open_batch["size"]
            or marker["index"] != len(events) - open_start
        ):
            raise StoreError("integrity_broken", f"incomplete batch before line {idx}")
        events.append(ev)
        offset += len(line) + 1
        prev_hash, prev_recorded = ev["line_sha256"], ev["recorded_at"]
        if marker["index"] == marker["size"] - 1:
            open_batch, kept_len = None, offset
    torn = None
    incomplete = len(events) - open_start if open_batch is not None else 0
    if tail or incomplete:
        torn = {"fragment_bytes": len(tail), "incomplete_batch_lines": incomplete}
        events = events[: len(events) - incomplete]
    last_hash = events[-1]["line_sha256"] if events else ZERO_HASH
    return Journal(events, kept_len, len(raw), torn, last_hash)


def read_raw(directory):
    path = os.path.join(directory, LOG_NAME)
    if not os.path.isfile(path):
        raise StoreError("journal_missing", "no events.jsonl in the journal directory")
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_LOG_BYTES + 1)
    except OSError:
        raise StoreError("io_error", "cannot read the log") from None
    if len(raw) > MAX_LOG_BYTES:
        raise StoreError("log_too_large", "log exceeds the size cap")
    return raw


def require_initialized(journal):
    """A stored log must start with ``journal_initialized``; an empty or headless log is lost data."""
    if not journal.events or journal.events[0].get("type") != "journal_initialized":
        raise StoreError(
            "journal_not_initialized", "the log has no journal_initialized first line (empty log?)"
        )
    return journal


def read_journal(directory, lock=True):
    """Verified read under a shared lock (lock-free for read-only directories).

    Readers require the initialized first line. ``init`` (which creates the log) and
    ``repair`` (which reads raw bytes) do not go through here, and an as-of view before the
    first record is still built from a journal that has its first line.
    """
    if not os.path.isdir(directory):
        raise StoreError("journal_missing", "journal directory does not exist")
    if lock:
        with journal_lock(directory, exclusive=False):
            return require_initialized(verify_log(read_raw(directory)))
    return require_initialized(verify_log(read_raw(directory)))


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------


def _hash_evidence_items(raw, root):
    """Fill evidence sha256 and bytes by hashing local files (contents are never stored)."""
    if not root or not isinstance(raw, dict) or raw.get("type") != "run_recorded":
        return raw
    payload = raw.get("payload")
    items = payload.get("evidence") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return raw
    out = copy.deepcopy(raw)
    for item in out["payload"]["evidence"]:
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            sha, size = hash_evidence(root, item["path"])
            if item.get("sha256") not in (None, sha):
                raise Rejected("evidence_hash_mismatch", item["path"])
            item["sha256"], item["bytes"] = sha, size
    return out


def _scored_count(state, fam_id):
    total = 0
    for trial in state.trials_of_family(fam_id):
        if any(r["payload"]["status"] in SCORING for r in state.runs_of_trial(trial["id"])):
            total += 1
    return total


def _enrich(state, pinned=None):
    """Writer-side fill of ``base_trial_count`` when the caller left it out.

    ``pinned`` replays the value stored with an earlier copy of the same event, so a
    re-import compares the content the caller supplied, not the count as of today.
    """

    def hook(etype, payload):
        if etype == "effective_trials_estimated" and payload.get("base_trial_count") is None:
            if pinned is not None:
                payload["base_trial_count"] = pinned
                return
            fam = payload.get("family_id")
            if isinstance(fam, str) and state.get(fam, "family"):
                payload["base_trial_count"] = _scored_count(state, fam)

    return hook


def _stored_payload(state, event_id):
    rec = state.events[event_id]
    ent = state.ents.get(rec["entity"])
    for version in ent["versions"] if ent else ():
        if version["event_id"] == event_id:
            return version["payload"]
    return {}


def _same_as_stored(state, core, raw, known, *, capture, now):
    """True when ``core`` repeats the stored event, ignoring a recomputed ``base_trial_count``."""
    if known["content_sha256"] == core["content_sha256"]:
        return True
    if core["type"] != "effective_trials_estimated":
        return False
    pinned = _stored_payload(state, core["event_id"]).get("base_trial_count")
    if pinned is None:
        return False
    again = normalize_event(raw, capture=capture, recorded_at=now, enrich=_enrich(state, pinned))
    return (
        again["event_id"] == core["event_id"] and again["content_sha256"] == known["content_sha256"]
    )


def _batch_id(events, first_seq):
    joined = "".join(ev["content_sha256"] for ev in events) + str(first_seq)
    return "b-" + sha256_hex(joined.encode("utf-8"))[:16]


def _finish_lines(events, last_hash, first_seq):
    bid = _batch_id(events, first_seq)
    lines, prev = [], last_hash
    for i, ev in enumerate(events):
        ev["batch"] = {"id": bid, "index": i, "size": len(events)}
        ev["prev_line_sha256"] = prev
        ev["line_sha256"] = sha256_hex(canonical_bytes(_line_core(ev)))
        line = canonical_bytes(ev) + b"\n"
        if len(line) > MAX_LINE_BYTES:
            raise Rejected("line_too_large", "event {} exceeds the line cap".format(ev["event_id"]))
        lines.append(line)
        prev = ev["line_sha256"]
    return bid, lines


def _prepare(journal, now):
    if journal.torn:
        raise StoreError("torn_tail", "log has a torn tail; run repair --truncate-torn-tail")
    if not valid_datetime(now):
        raise StoreError("clock_invalid", "clock returned an invalid timestamp")
    last = journal.events[-1]["recorded_at"] if journal.events else None
    if last is not None and now < last:
        raise StoreError("clock_regression", "system clock is earlier than the last record")
    return fold(journal.events)


def build_batch(state, raw_events, *, capture, now, evidence_root=None, allow_init=False):
    """Validate raw events against ``state`` (mutating it). Returns (events, skipped)."""
    new, skipped = [], 0
    for index, raw in enumerate(raw_events):
        raw = _hash_evidence_items(raw, evidence_root)
        core = normalize_event(raw, capture=capture, recorded_at=now, enrich=_enrich(state))
        known = state.events.get(core["event_id"])
        if known is not None:
            if _same_as_stored(state, core, raw, known, capture=capture, now=now):
                skipped += 1
                continue
            raise Rejected(
                "conflicting_event_id", f"event {index} reuses an event_id with different content"
            )
        ev = dict(core)
        ev.update(
            {
                "schema": SCHEMA,
                "schema_version": SCHEMA_VERSION,
                "seq": state.last_seq + 1,
                "recorded_at": now,
                "capture": capture,
            }
        )
        check_event(state, ev, allow_init=allow_init)
        state.commit(ev)
        new.append(ev)
        if len(new) > MAX_BATCH:
            raise Rejected("batch_too_large", f"more than {MAX_BATCH} events in one batch")
    return new, skipped


def write_events(
    directory,
    raw_events,
    *,
    capture,
    clock=system_clock,
    lock_timeout=DEFAULT_LOCK_TIMEOUT,
    dry_run=False,
    evidence_root=None,
):
    """Append events as one atomic batch. Returns a summary dict."""
    if not os.path.isdir(directory):
        raise StoreError("journal_missing", "journal directory does not exist")
    with journal_lock(directory, exclusive=True, timeout=lock_timeout):
        journal = require_initialized(verify_log(read_raw(directory)))
        now = clock()
        state = _prepare(journal, now)
        new, skipped = build_batch(
            state, raw_events, capture=capture, now=now, evidence_root=evidence_root
        )
        if len(journal.events) + len(new) > MAX_LOG_EVENTS:
            raise StoreError("log_full", "event cap reached")
        summary = {
            "appended": [{"event_id": e["event_id"], "seq": e["seq"]} for e in new],
            "duplicates_skipped": skipped,
            "batch_id": None,
            "dry_run": bool(dry_run),
        }
        if not new:
            return summary
        first_seq = new[0]["seq"]
        bid, lines = _finish_lines(new, journal.last_hash, first_seq)
        summary["batch_id"] = bid
        if dry_run:
            return summary
        if journal.raw_len + int_total(len(x) for x in lines) > MAX_LOG_BYTES:
            raise StoreError("log_full", "size cap reached")
        append_lines(os.path.join(directory, LOG_NAME), lines)
        return summary


def init_journal(directory, journal_id, title, actor=None, clock=system_clock):
    """Create a journal: directory, lock file and the ``journal_initialized`` first line."""
    path = os.path.join(directory, LOG_NAME)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        raise Rejected("journal_exists", "refusing to overwrite a non-empty log")
    raw = {
        "type": "journal_initialized",
        "payload": {"journal_id": journal_id, "title": title},
        "actor": actor,
    }
    now = clock()
    new, _ = build_batch(State(), [raw], capture="contemporaneous", now=now, allow_init=True)
    os.makedirs(directory, exist_ok=True)
    fd = os.open(os.path.join(directory, LOCK_NAME), os.O_RDWR | os.O_CREAT, 0o600)
    os.close(fd)
    with journal_lock(directory, exclusive=True):
        # Recheck under the lock: another writer may have initialized and appended while
        # this one waited. Committed bytes are never replaced.
        if os.path.exists(path) and os.path.getsize(path) > 0:
            raise Rejected("journal_exists", "refusing to overwrite a non-empty log")
        _, lines = _finish_lines(new, ZERO_HASH, 1)
        atomic_replace(path, b"".join(lines))
    return {"journal_id": journal_id, "event_id": new[0]["event_id"], "seq": 1}


def repair_torn_tail(directory, clock=system_clock, lock_timeout=DEFAULT_LOCK_TIMEOUT):
    """Move the torn fragment and any incomplete batch aside; never delete them."""
    with journal_lock(directory, exclusive=True, timeout=lock_timeout):
        raw = read_raw(directory)
        journal = verify_log(raw)
        if not journal.torn:
            return {"moved_bytes": 0, "moved_sha256": None, "aside_file": None}
        moved = raw[journal.kept_len :]
        stamp = clock().replace("-", "").replace(":", "")
        digest = sha256_hex(moved)
        aside = f"events.torn-{stamp}-{digest[:12]}.bin"
        fd = os.open(os.path.join(directory, aside), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            _write_all(fd, moved)
            _fsync(fd)
        finally:
            os.close(fd)
        atomic_replace(os.path.join(directory, LOG_NAME), raw[: journal.kept_len])
        return {"moved_bytes": len(moved), "moved_sha256": digest, "aside_file": aside}


def validate_journal(directory):
    """Re-check every event against the rules. Returns a report dict."""
    journal = read_journal(directory)
    state = State()
    violations = []
    for ev in journal.events:
        try:
            check_event(state, ev, allow_init=ev["seq"] == 1)
        except Rejected as exc:
            violations.append({"seq": ev["seq"], "event_id": ev["event_id"], "code": exc.code})
        state.commit(ev)
    # Corrections can break what earlier events relied on: judge the final corrected state too.
    for code, ident in sorted(dependent_violations(state)):
        ent = state.ents[ident]
        violations.append(
            {"seq": ent["seq"], "event_id": ent["event_id"], "code": code, "final_state": True}
        )
    return {
        "events": len(journal.events),
        "torn_tail": journal.torn,
        "rule_violations": violations,
        "last_seq": journal.events[-1]["seq"] if journal.events else 0,
        "log_tail_sha256": journal.last_hash,
        "writer_fields": list(WRITER_FIELDS),
    }
