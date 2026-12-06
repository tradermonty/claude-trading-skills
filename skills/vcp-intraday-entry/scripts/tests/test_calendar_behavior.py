"""Shared XNYS calendar behavior: holidays, early closes, DST, same-slot references, CLI."""

import json
import subprocess
import sys
from datetime import date, timedelta, timezone

import check_vcp_intraday_entry as mod
import pytest
import vcpi_fixtures as fx
from _market_calendar import CalendarDependencyMissingError, CalendarUnavailableError

STEP = timedelta(minutes=5)


@pytest.fixture(autouse=True)
def fresh_calendar_cache():
    mod.clear_calendar_cache()
    yield
    mod.clear_calendar_cache()


def first_slot_utc(day):
    return mod.session_grid(date.fromisoformat(day))[0]


# --- holidays and weekends ---------------------------------------------------


@pytest.mark.parametrize("day", ["2025-11-27", "2025-12-25", "2025-11-29"])
def test_holiday_and_weekend_sessions_are_rejected(day):
    p, _, _ = fx.packet()
    p["session"] = day
    with pytest.raises(ValueError, match="XNYS trading session"):
        mod.evaluate(p)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        ("2025-11-28", "2025-11-26"),  # Thanksgiving skipped
        ("2025-12-01", "2025-11-28"),  # weekend skipped, half day is still the previous session
        ("2025-12-26", "2025-12-24"),  # Christmas skipped
    ],
)
def test_previous_session_skips_holidays_and_weekends(day, expected):
    assert mod.previous_session_date(date.fromisoformat(day)).isoformat() == expected


def test_reference_window_spans_holiday_and_excludes_half_days():
    # 2025-12-26 looks back over Christmas, the 12-24 half day and the 11-28 half day.
    p, _, _ = fx.packet("2025-12-26")
    refs = fx.full_sessions_before(date(2025, 12, 26))
    assert date(2025, 12, 24) not in refs and date(2025, 11, 28) not in refs
    assert len(refs) == 20
    out = mod.evaluate(p)
    assert (out["status"], out["rvol"], out["reference_sessions"]) == ("CONFIRMED", 1.5, 20)


def test_half_day_rows_never_enter_the_rvol_median():
    p, _, _ = fx.packet("2025-12-01")
    half_day = date(2025, 11, 28)
    p["bars"] += [fx.bar(start, volume=0) for start in fx.session_starts(half_day)]
    out = mod.evaluate(p)
    assert (out["status"], out["rvol"]) == ("CONFIRMED", 1.5)


def test_missing_full_reference_session_is_not_replaced_by_an_older_day():
    p, _, _ = fx.packet("2025-12-01")
    oldest = fx.full_sessions_before(date(2025, 12, 1))[0]
    dropped = {
        row["start"] for row in map(dict, p["bars"]) if fx.utc(row["start"]).date() == oldest
    }
    p["bars"] = [row for row in p["bars"] if row["start"] not in dropped]
    assert mod.evaluate(p)["status"] == "DATA_INSUFFICIENT"


# --- early close -------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "slots", "last_start_utc"),
    [
        ("2025-11-28", 42, "17:55"),  # day after Thanksgiving, 13:00 ET close
        ("2025-12-24", 42, "17:55"),
        ("2025-12-22", 78, "20:55"),  # normal Monday, 16:00 ET close
    ],
)
def test_session_grid_respects_early_close(day, slots, last_start_utc):
    grid = mod.session_grid(date.fromisoformat(day))
    assert len(grid) == slots
    assert grid[-1].astimezone(timezone.utc).strftime("%H:%M") == last_start_utc


def test_bar_after_early_close_is_ignored_and_session_ends_without_confirmation():
    p, op, close = fx.packet("2025-11-28")
    p["bars"].pop()
    p["bars"] += [fx.bar(start, volume=150) for start in fx.session_starts(date(2025, 11, 28))]
    # A would-be crossing bar after the 13:00 ET close must not count.
    p["bars"].append(dict(fx.bar(close, volume=900), open=99, high=101, low=99, close=100.5))
    p["as_of"] = (close + STEP).isoformat()
    out = mod.evaluate(p)
    assert (out["status"], out["reason"]) == ("SKIP", "SESSION_ENDED_WITHOUT_CONFIRMATION")


# --- DST ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "first_slot"),
    [
        ("2025-03-07", "14:30"),  # standard time, UTC-5
        ("2025-03-10", "13:30"),  # after spring-forward on 2025-03-09, UTC-4
        ("2025-10-31", "13:30"),  # daylight time
        ("2025-11-03", "14:30"),  # after fall-back on 2025-11-02
    ],
)
def test_session_grid_follows_dst_offsets(day, first_slot):
    grid = mod.session_grid(date.fromisoformat(day))
    assert grid[0].strftime("%H:%M") == first_slot
    assert len(grid) == 78
    assert grid[-1] - grid[0] == 77 * STEP


def test_reference_window_straddling_fall_back_confirms():
    # 2025-11-26 references include sessions on both sides of the 2025-11-02 shift.
    p, _, _ = fx.packet("2025-11-26")
    offsets = {fx.hours(d)[0].hour for d in fx.full_sessions_before(date(2025, 11, 26))}
    assert offsets == {13, 14}
    assert mod.evaluate(p)["status"] == "CONFIRMED"


# --- same-slot reference policy ----------------------------------------------


def test_same_slot_tolerates_off_slot_reference_gap_but_strict_does_not():
    # same_slot is a replay-only research comparison.
    p, _, _ = fx.packet()
    p["bars"].pop(2)  # slot 2 of the oldest reference session; the signal slot is 0
    strict = mod.evaluate(p, mode="replay", reference_policy="strict")
    assert strict["status"] == "DATA_INSUFFICIENT"
    out = mod.evaluate(p, mode="replay", reference_policy="same_slot")
    assert out["status"] != "DATA_INSUFFICIENT"
    assert out["rvol"] == 1.5


def test_same_slot_is_rejected_outside_replay():
    p, _, _ = fx.packet()
    p["bars"].pop(2)
    with pytest.raises(ValueError, match="replay"):
        mod.evaluate(p, reference_policy="same_slot")


def test_same_slot_signal_mode_cli_exits_2(tmp_path, capsys):
    p, _, _ = fx.packet()
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(p), encoding="utf-8")
    assert mod.main(["--input", str(path), "--reference-policy", "same_slot"]) == 2
    assert "INVALID_INPUT" in capsys.readouterr().err


def test_same_slot_still_fails_when_the_signal_slot_reference_is_missing():
    p, _, _ = fx.packet()
    p["bars"].pop(0)  # slot 0 of the oldest reference session is the signal slot
    for policy in ("strict", "same_slot"):
        out = mod.evaluate(p, mode="replay", reference_policy=policy)
        assert (out["status"], out["reason"]) == (
            "DATA_INSUFFICIENT",
            "REFERENCE_SESSION_INCOMPLETE",
        )


def test_unknown_reference_policy_is_rejected():
    p, _, _ = fx.packet()
    with pytest.raises(ValueError, match="reference policy"):
        mod.evaluate(p, reference_policy="loose")


# --- CLI ---------------------------------------------------------------------


def run_cli(*args, stdin=None):
    return subprocess.run(
        [sys.executable, str(fx.SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_on_example_snapshot_is_confirmed_without_orders():
    run = run_cli("--input", str(fx.EXAMPLE))
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["status"] == "CONFIRMED"
    assert out["rvol"] == 1.5
    assert out["order_submitted"] is False


def test_cli_rejects_holiday_session_as_invalid_input():
    p, _, _ = fx.packet()
    p["session"] = "2025-11-27"
    run = run_cli("--input", "-", stdin=json.dumps(p))
    assert run.returncode == 2
    assert json.loads(run.stderr)["status"] == "INVALID_INPUT"


def test_missing_calendar_dependency_exits_2_with_actionable_message(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "pandas_market_calendars", None)
    assert mod.run(["--input", str(fx.EXAMPLE)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("ERROR:") and "requirements.txt" in err


def test_missing_dependency_error_type_is_the_shared_one(monkeypatch):
    monkeypatch.setitem(sys.modules, "pandas_market_calendars", None)
    with pytest.raises(CalendarDependencyMissingError):
        mod.session_hours(date(2025, 11, 28))


def test_calendar_failure_other_than_missing_dependency_exits_1(monkeypatch, capsys):
    def boom(*_args, **_kwargs):
        raise CalendarUnavailableError("calendar query failed")

    monkeypatch.setattr(mod, "session_for_date", boom)
    assert mod.run(["--input", str(fx.EXAMPLE)]) == 1
    assert json.loads(capsys.readouterr().err)["status"] == "CALENDAR_UNAVAILABLE"
