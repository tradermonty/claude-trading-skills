"""The two close-review examples run locally from a checkout without API keys."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import review_market_close as close

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "after-close"
AS_OF = "2026-11-27T13:30:00-05:00"


def _run(filename):
    pytest.importorskip("pandas_market_calendars")
    env = dict(os.environ)
    env.pop("FMP_API_KEY", None)
    return subprocess.run(
        [
            sys.executable,
            "scripts/review_market_close.py",
            "--as-of",
            AS_OF,
            "examples/after-close/previous.json",
            f"examples/after-close/{filename}.json",
        ],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def test_completed_review_and_replay():
    result = _run("current")
    assert "2026-11-25 → 2026-11-27 ET (COMPLETE)" in result
    assert "^GSPC — FTD_CONFIRMED → FTD_CONFIRMED, close below FTD-day low" in result
    assert "^IXIC — FTD_WINDOW → FTD_CONFIRMED, new FTD" in result
    assert "rally failure" not in result
    assert "QQQ — 2 → 1 active DDs, invalidated 2026-11-18" in result
    assert "SPY — 1 → 1 active DDs, added 2026-11-27, expired 2026-10-21" in result
    assert result == _run("current")


def test_incomplete_example_keeps_unaffected_evidence():
    result = _run("incomplete")
    assert "(INCOMPLETE)" in result
    assert "^IXIC 2026-11-27 — refresh stale" in result
    assert "^GSPC 2026-11-27 — check ftd_session" in result
    assert "QQQ 2026-11-27 — plan_gated" in result
    assert "SPY — 1 → 1 active DDs, added 2026-11-27, expired 2026-10-21" in result
    assert "new FTD" not in result


@pytest.mark.parametrize(
    "when, latest",
    [
        ("2026-11-26T18:00:00-05:00", "2026-11-25"),
        ("2026-11-27T17:59:59Z", "2026-11-25"),
        ("2026-11-27T18:00:00Z", "2026-11-27"),
        ("2026-11-28T10:00:00-05:00", "2026-11-27"),
        ("2026-11-30T08:30:00-05:00", "2026-11-27"),
        ("2026-07-06T20:00:00Z", "2026-07-06"),
    ],
)
def test_completed_session_uses_exchange_calendar(when, latest):
    pytest.importorskip("pandas_market_calendars")
    assert close.completed_sessions(when)[1] == latest


@pytest.fixture
def notes(monkeypatch):
    monkeypatch.setattr(close, "completed_sessions", lambda _: ("2026-11-25", "2026-11-27"))
    return tuple(
        json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
        for name in ("previous.json", "current.json")
    )


def test_rally_failure_and_persistent_warning(notes):
    previous, current = notes
    for note in notes:
        note["^GSPC"]["warning_date"] = "2026-11-23"
    current["^GSPC"].update(state="FTD_INVALIDATED", invalidation_date="2026-11-27")
    current["^IXIC"] = {"last_bar": "2026-11-27", "final": True, "state": "RALLY_FAILED"}
    result = close.review(previous, current, AS_OF)
    assert result.count("rally failure") == 2
    assert "close below" not in result
    assert "new FTD" not in result


def test_missing_and_unconfirmed_rows_do_not_count_as_zero(notes):
    previous, current = notes
    del previous["QQQ"]
    current["SPY"]["final"] = False
    current["^GSPC"].pop("warning_date")
    current["^IXIC"] = {"last_bar": "2026-11-27", "final": True, "state": "UPTREND_RESUMED"}
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result
    assert "QQQ — current only, 1 active DDs, change unknown" in result
    assert "SPY — prior only, 1 active DDs, change unknown" in result
    assert "check lifecycle fields" in result
    assert "UPTREND_RESUMED" in result and "new FTD" not in result


def test_report_dates_must_also_match(notes):
    previous, current = notes
    previous["ftd_session"] = "2026-11-24"
    current["dd_session"] = None
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result
    assert result.count("change unknown") == 4
    assert "new FTD" not in result and "added" not in result


def test_reconcile_removed_and_backfilled_days(notes):
    previous, current = notes
    current["SPY"]["removed"] = {}
    current["QQQ"]["active"].append("2026-11-20")
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result
    assert "verify missing DD removal reason" in result
    assert "reconcile backfilled DD" in result
    assert "added 2026-11-20" not in result


def test_reject_ambiguous_keys(tmp_path, capsys):
    path = tmp_path / "note.json"
    path.write_text('{"QQQ": {}, "QQQ": {}}', encoding="utf-8")
    assert close.main(["--as-of", AS_OF, str(path), str(path)]) == 2
    assert "duplicate keys" in capsys.readouterr().err


def test_backfilled_confirmation_needs_review(notes):
    previous, current = notes
    current["^IXIC"]["ftd_date"] = "2026-11-25"
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result and "reconcile revised ftd_date" in result
    assert "new FTD" not in result


@pytest.mark.parametrize("language", ["en", "ja"])
def test_workflow_guide_links_to_both_runnable_examples(language):
    docs = ROOT / "docs" / language
    guide = (docs / "find-your-workflow.md").read_text(encoding="utf-8")
    assert f"/{language}/playbooks/after-close/" in guide
    recipe = (docs / "playbooks" / "after-close.md").read_text(encoding="utf-8")
    for name in ("current", "incomplete"):
        assert (
            f"python3 scripts/review_market_close.py --as-of {AS_OF} "
            f"examples/after-close/previous.json examples/after-close/{name}.json" in recipe
        )
    assert "examples/after-close/note.md" in recipe and (EXAMPLES / "note.md").is_file()


@pytest.mark.parametrize("key", ["warning_date", "invalidation_date"])
def test_rewritten_lifecycle_event_is_not_a_repeat(notes, key):
    previous, current = notes
    if key == "invalidation_date":
        for note in notes:
            note["^GSPC"].update(state="FTD_INVALIDATED", warning_date=None)
    previous["^GSPC"][key] = "2026-11-25"
    current["^GSPC"][key] = "2026-11-27"
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result
    assert f"reconcile revised {key}" in result
    assert "^GSPC — change unknown" in result
    assert "rally failure" not in result and "close below" not in result


def test_warning_after_failure_is_invalid(notes):
    previous, current = notes
    current["^GSPC"].update(state="FTD_INVALIDATED", invalidation_date="2026-11-25")
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result and "warning after invalidation" in result
    assert "close below" not in result


@pytest.mark.parametrize("event", ["FTD_CONFIRMED", "RALLY_FAILED"])
@pytest.mark.parametrize("prior", ["FTD_CONFIRMED", "CORRECTION", "NO_SIGNAL", "UPTREND_RESUMED"])
def test_new_confirmation_or_failed_attempt_needs_a_prior_rally(notes, prior, event):
    previous, current = notes
    if prior == "FTD_CONFIRMED":
        previous["^IXIC"] = dict(previous["^GSPC"])
    else:
        previous["^IXIC"]["state"] = prior
    if event == "RALLY_FAILED":
        current["^IXIC"] = {"last_bar": "2026-11-27", "final": True, "state": event}
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result and "verify prior rally state" in result
    assert "^IXIC — change unknown" in result
    assert "new FTD" not in result and "rally failure" not in result


@pytest.mark.parametrize("symbol, peer", [("^GSPC", "^IXIC"), ("QQQ", "SPY")])
def test_mixed_bars_suppress_the_pair_even_with_expected_cutoff(notes, symbol, peer):
    previous, current = notes
    current[symbol]["last_bar"] = "2026-11-25"
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result and "mixed bar dates" in result
    assert f"{peer} — prior only" in result
    assert result.count("change unknown") == 2


@pytest.mark.parametrize("reason", ["missing", "plan_gated"])
def test_unavailable_symbol_does_not_block_verified_peer(notes, reason):
    previous, current = notes
    current["^GSPC"] = {"unavailable": reason}
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result and "new FTD" in result
    assert result.count("change unknown") == 1


@pytest.mark.parametrize("reason", ["expired", "invalidated"])
def test_distribution_day_cannot_be_removed_on_its_own_date(notes, reason):
    previous, current = notes
    current["QQQ"]["removed"]["2026-11-27"] = reason
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result and "QQQ 2026-11-27 — check DD dates" in result
    assert "QQQ — prior only" in result


@pytest.mark.parametrize("day", ["2026-11-22", "2026-11-26"])
@pytest.mark.parametrize("symbol", ["QQQ", "^GSPC"])
def test_non_session_events_are_not_confirmed(notes, day, symbol):
    pytest.importorskip("pandas_market_calendars")
    previous, current = notes
    if symbol == "QQQ":
        previous[symbol]["active"][0] = day
        current[symbol]["removed"] = {day: "invalidated"}
    else:
        for note in notes:
            note[symbol]["ftd_date"] = day
    result = close.review(previous, current, AS_OF)
    assert "(INCOMPLETE)" in result
    assert f"{symbol} 2026-11-25 — check" in result
    assert f"{symbol} 2026-11-27 — check" in result
    assert "new FTD" in result and "expired 2026-10-21" in result


@pytest.mark.parametrize("field", ["warning_date", "invalidation_date"])
def test_non_session_lifecycle_date(notes, field):
    for note in notes:
        note["^GSPC"].update(
            state="FTD_INVALIDATED", warning_date="2026-11-23", invalidation_date="2026-11-25"
        )
        note["^GSPC"][field] = "2026-11-22"
        if field == "invalidation_date":
            note["^GSPC"]["warning_date"] = None
    assert "check lifecycle dates" in close.review(*notes, AS_OF)


def test_unavailable_event_calendar_cannot_confirm_notes(notes, monkeypatch):
    def unavailable(*args):
        raise close.CalendarUnavailableError("missing calendar")

    monkeypatch.setattr(close, "session_for_date", unavailable)
    result = close.review(*notes, AS_OF)
    assert "(INCOMPLETE)" in result and "check DD dates" in result
