"""The ``__main__`` entry maps a missing calendar dependency to exit 2 (#497).

The full run needs live market data, so the theme-config loader is stubbed to
raise the *real* ``CalendarDependencyMissingError`` produced by calling the
skill's shared calendar with ``pandas_market_calendars`` blocked.

Both the calendar and the config loader are loaded from this skill's own
scripts directory and registered into ``sys.modules`` (the market-top-detector
test pattern) so the run-time ``from _market_calendar import
CalendarDependencyMissingError`` inside the CLI handler resolves the same
module object the test uses. The previous version imported the calendar at
collection time while the handler resolved it at run time, so a swapped
``sys.modules`` entry let the real exception escape instead of ``SystemExit``
(issue #1105).
"""

import importlib.util
import runpy
import sys
import types
from datetime import date
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SCRIPT = SCRIPTS / "theme_detector.py"


def _load_script_module(monkeypatch, name):
    """Load ``skills/theme-detector/scripts/<name>.py`` as a fresh sys.modules entry.

    Registering the module under its canonical name before execution lets the
    CLI's run-time import resolve the very object the test holds; monkeypatch
    removes the entry again at teardown so process state is restored.
    """
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, mod)  # dataclasses needs registration
    spec.loader.exec_module(mod)
    return mod


def _stub_themes_loader(calendar, monkeypatch):
    """Make ``load_themes_config`` raise via the real calendar call."""
    config_loader = _load_script_module(monkeypatch, "config_loader")

    def _raise(*_a, **_kw):
        calendar.count_sessions(
            "XNYS", date(2026, 11, 2), date(2026, 11, 6), include_start=True, include_end=True
        )

    monkeypatch.setattr(config_loader, "load_themes_config", _raise)
    return config_loader


def test_cli_missing_calendar_dependency_exits_2(monkeypatch, capsys, tmp_path):
    calendar = _load_script_module(monkeypatch, "_market_calendar")
    monkeypatch.setitem(sys.modules, "pandas_market_calendars", None)  # import raises

    config_loader = _stub_themes_loader(calendar, monkeypatch)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--output-dir", str(tmp_path / "out")])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "ERROR: pandas-market-calendars library not found" in err
    assert "requirements.txt" in err
    assert sys.modules["_market_calendar"] is calendar
    assert sys.modules["config_loader"] is config_loader


def test_cli_catches_the_exception_class_registered_at_execution_time(
    monkeypatch, capsys, tmp_path
):
    """Issue #1105 regression: the handler must catch the registered module's class.

    A sentinel module registered under ``sys.modules["_market_calendar"]``
    carries its own exception class. ``SystemExit 2`` (and the sentinel message
    on stderr) is only reachable when the ``from _market_calendar import``
    inside the ``__main__`` handler resolves the sentinel module, so a stale or
    re-imported calendar instance can no longer let the sentinel escape.

    The sentinel must satisfy every ``from _market_calendar import <name>``
    performed while ``theme_detector.py`` executes (top-level helpers such as
    ``report_generator`` import ``count_sessions``), or standalone runs would
    fail on an unrelated ImportError instead of exercising the handler.
    """
    sentinel = types.ModuleType("_market_calendar")

    class SentinelDependencyMissingError(Exception):
        pass

    sentinel.CalendarDependencyMissingError = SentinelDependencyMissingError

    def _sentinel_count_sessions(*_a, **_kw):
        raise SentinelDependencyMissingError("sentinel count_sessions called")

    sentinel.count_sessions = _sentinel_count_sessions
    monkeypatch.setitem(sys.modules, "_market_calendar", sentinel)

    config_loader = _load_script_module(monkeypatch, "config_loader")

    def _raise(*_a, **_kw):
        raise SentinelDependencyMissingError("sentinel")

    monkeypatch.setattr(config_loader, "load_themes_config", _raise)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--output-dir", str(tmp_path / "out")])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert exc.value.code == 2
    assert "ERROR: sentinel" in capsys.readouterr().err
    assert sys.modules["_market_calendar"] is sentinel
    assert sys.modules["config_loader"] is config_loader
