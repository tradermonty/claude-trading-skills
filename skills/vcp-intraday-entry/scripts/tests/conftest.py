"""Test configuration for vcp-intraday-entry."""

import sys
from pathlib import Path

# Scripts dir (CLI + vendored _market_calendar) and this tests dir (shared fixtures)
# must be importable under the repo-wide --import-mode=importlib.
_TESTS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _TESTS_DIR.parent
for _path in (_SCRIPTS_DIR, _TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
