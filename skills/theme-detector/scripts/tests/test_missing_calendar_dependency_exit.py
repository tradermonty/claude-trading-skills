"""The ``__main__`` entry maps a missing calendar dependency to exit 2 (#497).

The full run needs live market data, so the theme-config loader is stubbed to
raise the *real* ``CalendarDependencyMissingError`` produced by calling the
shared calendar with ``pandas_market_calendars`` blocked.
"""

import importlib.util
import runpy
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SCRIPT = SCRIPTS / "theme_detector.py"


def _load_module(name, path, monkeypatch):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, mod)
    spec.loader.exec_module(mod)
    return mod


def _load_config_loader(monkeypatch):
    return _load_module("config_loader", SCRIPTS / "config_loader.py", monkeypatch)


def _load_calendar(monkeypatch):
    return _load_module("_market_calendar", SCRIPTS / "_market_calendar.py", monkeypatch)


def _assert_missing_calendar_exits_2(monkeypatch, capsys, tmp_path):
    config_loader = _load_config_loader(monkeypatch)
    calendar = _load_calendar(monkeypatch)
    monkeypatch.setitem(sys.modules, "pandas_market_calendars", None)  # import raises

    def _raise(*_a, **_kw):
        calendar.count_sessions(
            "XNYS", date(2026, 11, 2), date(2026, 11, 6), include_start=True, include_end=True
        )

    monkeypatch.setattr(config_loader, "load_themes_config", _raise)
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--output-dir", str(tmp_path / "out")])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "ERROR: pandas-market-calendars library not found" in err
    assert "requirements.txt" in err


def test_cli_missing_calendar_dependency_exits_2(monkeypatch, capsys, tmp_path):
    _assert_missing_calendar_exits_2(monkeypatch, capsys, tmp_path)


def test_cli_missing_calendar_dependency_exits_2_regression(monkeypatch, capsys, tmp_path):
    """Regression: even if sys.modules['_market_calendar'] was replaced by an earlier reload,
    this still exits 2 with both error hints."""
    # Simulate an earlier reload that replaced _market_calendar in sys.modules
    early_mod = importlib.util.module_from_spec(
        importlib.util.spec_from_file_location("_market_calendar", SCRIPTS / "_market_calendar.py")
    )
    monkeypatch.setitem(sys.modules, "_market_calendar", early_mod)
    _assert_missing_calendar_exits_2(monkeypatch, capsys, tmp_path)
