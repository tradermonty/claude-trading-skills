"""Regenerate the committed examples with a fixed clock (byte-identical every time).

Usage: python3 skills/strategy-research-journal/scripts/tests/build_examples.py
The inputs are synthetic. The expected outputs come from the journal's own view code.
No random numbers and no libm-dependent math are used, so the bytes do not depend on
the platform.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import journal_fixtures as jf  # noqa: E402
import journal_store as store  # noqa: E402
import journal_views as views  # noqa: E402
from journal_io import pretty_bytes  # noqa: E402

EXAMPLES = HERE.parent.parent / "assets" / "examples"
EXAMPLE_NAMES = ("ten-variant",)


def build_ten_variant(dest: Path) -> None:
    """events.jsonl plus the expected snapshot and diff for the ten-variant story."""
    with tempfile.TemporaryDirectory() as tmp:
        jdir = Path(tmp) / "journal"
        jf.make_journal(jdir, journal_id="jr-ten-variant")
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(jdir / "events.jsonl", dest / "events.jsonl")
        journal = store.read_journal(str(jdir))
    snap = views.build_snapshot(journal)
    diff = views.build_diff(journal, "r1", "r2")
    expected = dest / "expected"
    expected.mkdir(parents=True, exist_ok=True)
    (expected / "snapshot.json").write_bytes(pretty_bytes(snap))
    (expected / "snapshot.md").write_bytes(views.render_snapshot_md(snap).encode("utf-8"))
    (expected / "diff.json").write_bytes(pretty_bytes(diff))
    (expected / "diff.md").write_bytes(views.render_diff_md(diff).encode("utf-8"))


def build_all(root: Path = EXAMPLES) -> None:
    build_ten_variant(root / "ten-variant")


def main() -> int:
    if EXAMPLES.exists():
        shutil.rmtree(EXAMPLES)
    build_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
