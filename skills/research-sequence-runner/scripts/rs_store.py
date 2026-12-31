"""Durable stage receipts, an append-only decision history and a single local writer."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

from rs_common import canonical, content, digest, parse, read, require, sha, sibling, write
from rs_plan import SCHEMAS, STAGES, check_history, journal_pin, restore


@contextmanager
def exclusive(root):
    require(root.is_dir() and not root.is_symlink(), "Expected a local work directory")
    store = sibling("strategy-research-journal", "journal_store")
    io = sibling("strategy-research-journal", "journal_io")
    require(not (root / store.LOCK_NAME).is_symlink(), "Unsafe sequence lock")
    try:
        with store.journal_lock(root, exclusive=True, timeout=0):
            yield
    except io.StoreError as e:
        raise ValueError("Cannot claim work directory. Check for another worker") from e


def artifacts(folder):
    if not folder.exists() and not folder.is_symlink():
        return {}
    require(folder.is_dir() and not folder.is_symlink(), "Unsafe stage directory")
    files = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), "Unsafe artifact")
        if not path.is_dir():
            files[path.relative_to(folder).as_posix()] = sha(path)
    return files


class State:
    def __init__(self, root):
        for folder in [root / key for key in STAGES]:
            require(not folder.is_symlink(), "Unsafe stage directory")
            if folder.exists():
                require(
                    folder.is_dir() and not any(p.is_symlink() for p in folder.rglob("*")),
                    "Unsafe stage artifact",
                )
        self.root = root
        self.cfg = restore(root)
        self.journal = Path(self.cfg["journal"])
        self.log = root / "decisions.jsonl"
        self.checkpoint = root / "checkpoint.json"
        self.events = []
        self.tail = self.cfg["plan_sha256"]
        self.saved = {}
        self.done = []
        self._recover()

    @property
    def stage(self):
        return STAGES[len(self.done)] if len(self.done) < len(STAGES) else None

    @property
    def phase(self):
        return self.events[-1]["phase"] if self.events else "PLANNED"

    def _cursor(self):
        return {
            "plan_sha256": self.cfg["plan_sha256"],
            "count": len(self.events),
            "tail": self.tail,
        }

    def _recover(self):
        raw = content(self.log)
        require(
            not raw or raw.endswith(b"\n"), "Truncated transition log. Reconcile before continuing"
        )
        cursor = read(self.checkpoint)
        previous = None
        for line in raw.splitlines():
            previous = self._cursor()
            event = parse(line)
            expected = event.pop("sha256")
            require(
                event["previous"] == self.tail
                and digest(event) == expected
                and event["stage"] == self.stage,
                "Changed sequence history",
            )
            self._apply(event, expected)
        # A crash may leave one fully fsynced event ahead of the checkpoint.
        require(cursor == self._cursor() or (previous and cursor == previous), "Stale checkpoint")
        if self.events:
            check_history(self.journal, self.events[-1]["journal"])
        if cursor != self._cursor():
            write(self.checkpoint, self._cursor())

    def _apply(self, event, fingerprint):
        step = self.stage
        if "file" in event:
            path = self.root / event["file"]
            require(
                path.parent == self.root and sha(path) == event["file_sha256"],
                "Changed stage artifact",
            )
        if event["phase"] == "READY":
            self.saved[step] = self._receipt(step)
        elif event["phase"] == "DONE":
            require(step in self.saved, "Missing verified result")
            self.done.append(step)
        self.events.append(event)
        self.tail = fingerprint

    def append(self, phase, path=None, **details):
        row = {
            "stage": self.stage,
            "phase": phase,
            "previous": self.tail,
            "journal": journal_pin(self.journal),
            **details,
        }
        if path:
            row.update(file=path.name, file_sha256=sha(path))
        fingerprint = digest(row)
        data = canonical({**row, "sha256": fingerprint}) + b"\n"
        with self.log.open("ab") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        self._apply(row, fingerprint)
        write(self.checkpoint, self._cursor())

    def _receipt(self, step):
        record = read(self.root / (step + ".json"))
        fingerprint = record.pop("receipt_sha256")
        require(
            record["schema"] == SCHEMAS[STAGES.index(step)]
            and record["schema_version"] == "1.0"
            and record["previous"] == self.tail
            and digest(record) == fingerprint
            and record["artifacts"] == artifacts(self.root / step),
            f"{step}: stale or changed result",
        )
        return record["data"]

    def save_result(self, result):
        step = self.stage
        record = {
            "schema": SCHEMAS[STAGES.index(step)],
            "schema_version": "1.0",
            "previous": self.tail,
            "artifacts": artifacts(self.root / step),
            "data": result,
        }
        require(len(canonical(record)) < 64 * 1024**2 - 128, "Stage receipt exceeds 64 MiB")
        write(self.root / (step + ".json"), {**record, "receipt_sha256": digest(record)})
        self.accept_pending()

    def accept_pending(self):
        data = self._receipt(self.stage)
        self.append(
            "READY", self.root / (self.stage + ".json"), decisions=data.get("decisions", [])
        )

    def complete(self, ack):
        self.append("DONE", ack=ack)
