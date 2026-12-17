"""Exercise the CLI in a fresh interpreter so imports never leak into later tests."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]

# Import only in the child. Helpers such as report_generator bind count_sessions
# by value, so restoring sys.modules alone cannot undo those imports.
_RUN_CLI = """
import runpy
import sys
from datetime import date
from pathlib import Path

scripts = Path(sys.argv[1])
sys.path.insert(0, str(scripts))
import config_loader
import _market_calendar as calendar

if sys.argv[2] == "reload":
    # Reproduce the stale class left by an earlier skill's import (#1105).
    del sys.modules["_market_calendar"]
    import _market_calendar as current
    assert current.CalendarDependencyMissingError is not calendar.CalendarDependencyMissingError
    calendar = current

sys.modules["pandas_market_calendars"] = None

def fail(*args, **kwargs):
    calendar.count_sessions(
        "XNYS", date(2026, 11, 2), date(2026, 11, 6), include_start=True, include_end=True
    )

config_loader.load_themes_config = fail
script = scripts / "theme_detector.py"
sys.argv = [str(script), "--output-dir", sys.argv[3]]
runpy.run_path(str(script), run_name="__main__")
"""


@pytest.mark.parametrize("mode", ["fresh", "reload"])
def test_cli_missing_calendar_dependency_exits_2(tmp_path, mode):
    before = {
        key: sys.modules.get(key)
        for key in ("_market_calendar", "report_generator", "config_loader")
    }
    result = subprocess.run(
        [sys.executable, "-I", "-c", _RUN_CLI, str(SCRIPTS), mode, str(tmp_path / "out")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2, result.stderr
    assert "ERROR: pandas-market-calendars library not found" in result.stderr
    assert "requirements.txt" in result.stderr
    assert all(sys.modules.get(key) is value for key, value in before.items())
