#!/usr/bin/env python3
"""Strategy research journal CLI: record, reconstruct, count, protect and view.

Offline, standard library only. Writes only under --journal and --output-dir.
Exit codes: 0 success, 1 I/O, lock, integrity or internal error, 2 usage error or
rejected input. Errors go to stderr and never echo raw input content.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import stat
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import journal_export as export  # noqa: E402
import journal_store as store  # noqa: E402
import journal_views as views  # noqa: E402
from journal_io import (  # noqa: E402
    JsonRejected,
    Rejected,
    StoreError,
    pretty_bytes,
    read_input_file,
    require_utf8_text,
    sha256_hex,
    strict_loads_bytes,
    valid_date,
)

EXIT_OK, EXIT_ERROR, EXIT_REJECTED = 0, 1, 2
DEFAULT_OUTPUT_DIR = "reports"


def _lock_timeout(text):
    message = "lock timeout must be a finite nonnegative number"
    # float() accepts digit-group underscores ("1_0" is 10.0); a timeout is plain digits.
    if "_" in text:
        raise argparse.ArgumentTypeError(message)
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(message) from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(message)
    return value


def build_parser():
    parser = argparse.ArgumentParser(
        prog="journal.py",
        description="Append-only local research journal: trials, rejections, holdout access.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create a journal directory and its first event")
    p.add_argument("--journal", required=True)
    p.add_argument("--journal-id", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--actor-kind", default="unknown")
    p.add_argument("--actor-label")

    p = sub.add_parser("append", help="append one contemporaneous event")
    p.add_argument("--journal", required=True)
    p.add_argument("--event", required=True, help="JSON file or - for stdin")
    p.add_argument("--hash-evidence-root", help="directory whose evidence files are hashed")
    p.add_argument("--lock-timeout", type=_lock_timeout, default=store.DEFAULT_LOCK_TIMEOUT)

    p = sub.add_parser("import", help="import events from JSON array or JSONL as one atomic batch")
    p.add_argument("--journal", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--hash-evidence-root")
    p.add_argument("--lock-timeout", type=_lock_timeout, default=store.DEFAULT_LOCK_TIMEOUT)

    p = sub.add_parser("validate", help="verify integrity and re-check every rule")
    p.add_argument("--journal", required=True)
    p.add_argument("--as-of")

    p = sub.add_parser("repair", help="move a torn tail aside")
    p.add_argument("--journal", required=True)
    p.add_argument("--truncate-torn-tail", action="store_true", required=True)
    p.add_argument("--lock-timeout", type=_lock_timeout, default=store.DEFAULT_LOCK_TIMEOUT)

    p = sub.add_parser("query", help="answer a question about the history")
    p.add_argument("--journal", required=True)
    p.add_argument("--family")
    p.add_argument("--hypothesis")
    p.add_argument("--trial")
    p.add_argument("--tried-params", help="JSON file with a parameter object")
    p.add_argument("--data-period", help="START..END, compared for an exact match")
    p.add_argument("--data-fingerprint", help="fingerprint value, compared for an exact match")
    p.add_argument("--rejected", action="store_true")
    p.add_argument("--category")
    p.add_argument("--open-questions", action="store_true")
    p.add_argument("--as-of")
    p.add_argument("--format", choices=("json", "md"), default="json")
    p.add_argument("--include-params", action="store_true", help="JSON output only")

    p = sub.add_parser("diff", help="compare two hypothesis revisions")
    p.add_argument("--journal", required=True)
    p.add_argument("--from", dest="from_rev", required=True)
    p.add_argument("--to", dest="to_rev", required=True)
    p.add_argument("--as-of")
    p.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)

    p = sub.add_parser("snapshot", help="write an as-of JSON and Markdown snapshot")
    p.add_argument("--journal", required=True)
    p.add_argument("--family")
    p.add_argument("--as-of")
    p.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)

    p = sub.add_parser(
        "export-ledger", help="write a strategy_trial_ledger 1.0 file for auditor check A6"
    )
    p.add_argument("--journal", required=True)
    p.add_argument("--run-id", required=True, help="the audit manifest run_id the ledger binds to")
    p.add_argument(
        "--strategy-version", required=True, help="the audit manifest claim strategy_version"
    )
    p.add_argument("--family", help="family ID or alias; optional when the journal has one family")
    p.add_argument("--holdout-id", help="holdout to report; optional when the family has one")
    p.add_argument("--selection-id", help="selection to use when the family has several")
    p.add_argument("--as-of")
    p.add_argument("--include-params", action="store_true", help="write parameter values")
    p.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    return parser


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _emit(obj):
    sys.stdout.write(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _load_json_file(path):
    try:
        return strict_loads_bytes(read_input_file(path))
    except JsonRejected as exc:
        raise Rejected("input_invalid", str(exc)) from None


def _load_events(path):
    """A JSON array, one JSON object, or JSONL (one object per line)."""
    data = read_input_file(path)
    head = data.lstrip(b"\xef\xbb\xbf \t\r\n")[:1]
    try:
        if head == b"[":
            obj = strict_loads_bytes(data)
            return obj
        if head == b"{" and b"\n{" not in data.strip():
            return [strict_loads_bytes(data)]
        return [strict_loads_bytes(line) for line in data.splitlines() if line.strip()]
    except JsonRejected as exc:
        raise Rejected("input_invalid", str(exc)) from None


def _write_pair(output_dir, stem, obj, markdown):
    os.makedirs(output_dir, exist_ok=True)
    json_path = os.path.join(output_dir, stem + ".json")
    md_path = os.path.join(output_dir, stem + ".md")
    with open(json_path, "wb") as handle:
        handle.write(pretty_bytes(obj))
    with open(md_path, "wb") as handle:
        handle.write(markdown.encode("utf-8"))
    return json_path, md_path


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_init(args):
    actor = {"kind": args.actor_kind, "label": args.actor_label}
    out = store.init_journal(args.journal, args.journal_id, args.title, actor=actor)
    out["journal"] = os.path.basename(os.path.normpath(args.journal))
    _emit(out)


def cmd_append(args):
    event = _load_json_file(args.event)
    if isinstance(event, list):
        raise Rejected("input_invalid", "append takes one event object; use import for several")
    result = store.write_events(
        args.journal,
        [event],
        capture="contemporaneous",
        lock_timeout=args.lock_timeout,
        evidence_root=args.hash_evidence_root,
    )
    if result["appended"]:
        item = result["appended"][0]
        sys.stdout.write("{} {}\n".format(item["event_id"], item["seq"]))
    else:
        sys.stdout.write("duplicate skipped\n")


def cmd_import(args):
    events = _load_events(args.file)
    if not isinstance(events, list):
        raise Rejected("input_invalid", "expected a JSON array or JSONL")
    result = store.write_events(
        args.journal,
        events,
        capture="retrospective_import",
        dry_run=args.dry_run,
        lock_timeout=args.lock_timeout,
        evidence_root=args.hash_evidence_root,
    )
    _emit(result)


def cmd_validate(args):
    report = store.validate_journal(args.journal)
    journal = store.read_journal(args.journal)
    view = views.View(journal, args.as_of)
    report["as_of"] = view.as_of
    report["last_seq_included"] = view.last_seq
    report["log_prefix_sha256"] = view.prefix_hash
    _emit(report)
    if report["rule_violations"] or report["torn_tail"]:
        raise StoreError("validation_failed", "rule violations or a torn tail were found")


def cmd_repair(args):
    _emit(store.repair_torn_tail(args.journal, lock_timeout=args.lock_timeout))


def _parse_period(text):
    if text is None:
        return None
    start, sep, end = text.partition("..")
    if not sep or not valid_date(start) or not valid_date(end) or start > end:
        raise Rejected("input_invalid", "--data-period needs START..END as YYYY-MM-DD..YYYY-MM-DD")
    return {"start": start, "end": end}


def cmd_query(args):
    journal = store.read_journal(args.journal)
    tried = _load_json_file(args.tried_params) if args.tried_params else None
    if tried is not None and not isinstance(tried, dict):
        raise Rejected("input_invalid", "--tried-params needs a JSON object")
    result = views.run_query(
        journal,
        family=args.family,
        hypothesis=args.hypothesis,
        trial=args.trial,
        tried_params=tried,
        data_period=_parse_period(args.data_period),
        data_fingerprint=args.data_fingerprint,
        rejected=args.rejected,
        category=args.category,
        open_questions=args.open_questions,
        as_of=args.as_of,
        include_params=args.include_params and args.format == "json",
    )
    if args.format == "md":
        sys.stdout.write(views.render_query_md(result))
    else:
        _emit(result)


def cmd_diff(args):
    journal = store.read_journal(args.journal)
    diff = views.build_diff(journal, args.from_rev, args.to_rev, as_of=args.as_of)
    stem = "strategy_research_journal_diff_{}_{}_{}".format(
        diff["from"]["revision_id"],
        diff["to"]["revision_id"],
        views.asof8(diff["as_of"]),
    )
    paths = _write_pair(args.output_dir, stem, diff, views.render_diff_md(diff))
    sys.stdout.write("\n".join(paths) + "\n")


def cmd_snapshot(args):
    journal = store.read_journal(args.journal)
    snap = views.build_snapshot(journal, as_of=args.as_of, family=args.family)
    stem = "strategy_research_journal_snapshot_{}_{}".format(
        snap["journal_id"],
        views.asof8(snap["as_of"]),
    )
    paths = _write_pair(args.output_dir, stem, snap, views.render_snapshot_md(snap))
    sys.stdout.write("\n".join(paths) + "\n")


def cmd_export_ledger(args):
    journal = store.read_journal(args.journal)
    if journal.torn:
        raise StoreError("torn_tail", "log has a torn tail; run repair --truncate-torn-tail")
    if store.validate_journal(args.journal)["rule_violations"]:
        raise StoreError("validation_failed", "rule violations found; run validate and fix them")
    ledger, info = export.build_trial_ledger(
        journal,
        run_id=args.run_id,
        strategy_version=args.strategy_version,
        family=args.family,
        holdout_id=args.holdout_id,
        selection_id=args.selection_id,
        as_of=args.as_of,
        include_params=args.include_params,
    )
    for warning in info.pop("warnings"):
        sys.stderr.write(f"warning: {warning}\n")
    data = pretty_bytes(ledger)
    if len(data) > export.MAX_BYTES:
        raise Rejected("ledger_too_large", "the ledger exceeds the auditor's 16 MiB limit")
    # The content digest keeps exports with different selectors apart: a manifest pins the
    # SHA-256 of one file, so a later export must never replace it with other content.
    stem = "strategy_trial_ledger_{}_{}_{}_{}".format(
        info["journal_id"], info["family_id"], views.asof8(info["as_of"]), sha256_hex(data)[:12]
    )
    path = os.path.join(args.output_dir, stem + ".json")
    _write_atomic(path, data)
    info["path"] = path
    _emit(info)


def _current_umask():
    mask = os.umask(0o077)
    os.umask(mask)
    return mask


def _same_regular_file(path, data):
    """True when ``path`` is a regular file (not a symlink) holding exactly ``data``."""
    if not stat.S_ISREG(os.lstat(path).st_mode):
        return False
    with open(path, "rb") as handle:
        return handle.read() == data


def _write_atomic(path, data):
    """Publish ``data`` at ``path`` without ever replacing something that already exists."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ledger-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            # Same mode as a plain open(): 0666 limited by the umask.
            os.fchmod(handle.fileno(), 0o666 & ~_current_umask())
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, path)  # fails when anything, even a symlink, already exists at path
        except FileExistsError:
            if not _same_regular_file(path, data):
                raise StoreError(
                    "output_conflict", "an existing ledger path holds other content"
                ) from None
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


COMMANDS = {
    "init": cmd_init,
    "append": cmd_append,
    "import": cmd_import,
    "validate": cmd_validate,
    "repair": cmd_repair,
    "query": cmd_query,
    "diff": cmd_diff,
    "snapshot": cmd_snapshot,
    "export-ledger": cmd_export_ledger,
}


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_REJECTED
    try:
        for name, value in sorted(vars(args).items()):
            if isinstance(value, str):
                require_utf8_text(value, "--" + name.replace("_", "-"))
        COMMANDS[args.command](args)
    except Rejected as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_REJECTED
    except StoreError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_ERROR
    except OSError as exc:
        sys.stderr.write("error: io_error: %s\n" % (exc.strerror or type(exc).__name__))
        return EXIT_ERROR
    except Exception as exc:  # noqa: BLE001 - last-resort guard, no traceback
        sys.stderr.write(f"error: internal failure ({type(exc).__name__})\n")
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
