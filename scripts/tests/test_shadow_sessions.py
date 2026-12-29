"""Offline tests of formal session coverage and signal reconciliation."""

from copy import deepcopy

import pytest

from scripts.shadow_sessions import reconcile

PLAN = "a" * 64
REVISION = "example_v1"
FIRST, SECOND, THIRD = "2026-02-02", "2026-02-03", "2026-02-04"
CALENDAR = [
    {"date": FIRST, "due_at": FIRST + "T22:00:00Z"},
    {"date": SECOND, "due_at": THIRD + "T01:00:00Z"},
    {"date": THIRD, "due_at": THIRD + "T22:00:00Z"},
]


def _row(day=FIRST, records=(), **changes):
    evidence = {"records": list(records), "balance": None}
    return {
        "date": day,
        "recorded_at": day + "T21:00:00Z",
        "mode": "formal",
        "plan_sha256": PLAN,
        "revision_id": REVISION,
        "expected": deepcopy(evidence),
        "observed": deepcopy(evidence),
        **changes,
    }


def _run(rows, as_of=SECOND + "T23:59:59Z"):
    return reconcile(CALENDAR, rows, as_of, PLAN, REVISION)


def test_rehearsal_is_not_formal_and_only_due_sessions_can_be_missing():
    rehearsal = _row(records=[["r", FIRST, "e", "closed", 1]], mode="rehearsal")
    sessions, incidents, records = _run([rehearsal, deepcopy(rehearsal)])
    assert sessions == [
        {"date": FIRST, "status": "missing", "recorded_at": None, "signal_count": None}
    ]
    assert len(incidents) == 1
    assert incidents[0]["field"] == "session"
    assert incidents[0]["expected"] == "formal" and incidents[0]["observed"] is None
    assert records == []


def test_no_signal_session_is_complete_even_before_its_deadline():
    sessions, incidents, records = _run([_row(SECOND)])
    assert [s["status"] for s in sessions] == ["missing", "complete"]
    assert sessions[1]["signal_count"] == 0
    assert [i["date"] for i in incidents] == [FIRST]
    assert records == []


def test_grouped_events_are_valid_and_replays_do_not_duplicate_records():
    rows = [["s1", FIRST, "e", "missed", None], ["s2", FIRST, "e", "unfilled", None]]
    later = [["s3", SECOND, "e", "open", None], ["s4", SECOND, "f", "closed", 0]]
    a = _row(FIRST, rows, recorded_at=CALENDAR[0]["due_at"])
    b = _row(SECOND, later)
    b["expected"]["records"].reverse()
    once = _run([a, b])
    replay = _run([b, _row(mode="rehearsal"), a, deepcopy(b)])
    assert replay == once
    sessions, incidents, records = replay
    assert [s["status"] for s in sessions] == ["complete", "complete"]
    assert records == rows + later
    assert not incidents


def test_lateness_keeps_all_mismatches_and_observed_evidence():
    a = _row(records=[["s", FIRST, "e", "closed", 0.3]], recorded_at=FIRST + "T22:00:01Z")
    a["observed"]["records"] = [["s", FIRST, "other", "missed", None]]
    a["expected"]["balance"] = 100
    a["observed"]["balance"] = 100.0000001
    sessions, incidents, records = _run([a])
    assert sessions[0]["status"] == "late"
    assert records == a["observed"]["records"]
    assert [(i["field"], i["expected"], i["observed"]) for i in incidents] == [
        ("recorded_at", CALENDAR[0]["due_at"], a["recorded_at"]),
        ("event_id", "e", "other"),
        ("status", "closed", "missed"),
        ("outcome", 0.3, None),
        ("balance", 100, 100.0000001),
    ]
    assert all(i["date"] == FIRST and i["next_check"] for i in incidents)
    assert all(i["signal_id"] == "s" for i in incidents[1:4])


def test_different_signal_ids_never_match_by_position_or_fabricate_a_trade():
    a = _row(records=[["expected", FIRST, "e", "open", None]])
    a["observed"]["records"][0][0] = "actual"
    sessions, incidents, records = _run([a])
    assert sessions[0]["status"] == "mismatch"
    assert {(i["field"], i["expected"], i["observed"]) for i in incidents} == {
        ("signal_id", "expected", None),
        ("signal_id", None, "actual"),
    }
    assert records == a["observed"]["records"]


@pytest.mark.parametrize("left,right", [(None, 0), (0, None)])
def test_missing_balance_on_one_side_is_reported_as_a_discrepancy(left, right):
    a = _row()
    a["expected"]["balance"] = left
    a["observed"]["balance"] = right
    sessions, incidents, _ = _run([a])
    assert sessions[0]["status"] == "mismatch"
    assert [(i["field"], i["expected"], i["observed"]) for i in incidents] == [
        ("balance", left, right)
    ]


def test_deadline_inclusive_and_rehearsal_outside_calendar():
    rehearsal = _row("2026-01-30", mode="rehearsal")
    rows = [_row(recorded_at=CALENDAR[0]["due_at"]), rehearsal]
    sessions, incidents, _ = _run(rows, as_of=CALENDAR[1]["due_at"])
    assert [s["status"] for s in sessions] == ["complete", "missing"]
    assert [i["date"] for i in incidents] == [SECOND]


@pytest.mark.parametrize(
    "rows",
    [
        None,
        [{}],
        [_row(extra=False)],
        [_row(revision_id="changed")],
        [_row(plan_sha256="b" * 64)],
        [_row(mode="training")],
        [_row("2026-01-30")],
        [_row(THIRD)],
        [_row(recorded_at=THIRD + "T00:00:00Z")],
        [_row(SECOND, recorded_at=FIRST + "T23:59:59Z")],
        [_row(recorded_at=FIRST + "T21:00:00+00:00")],
        [_row(recorded_at=FIRST + " 21:00:00Z")],
        [_row(recorded_at=FIRST + "T24:00:00Z")],
        [_row(date="20260202")],
        [_row(), _row(recorded_at=FIRST + "T21:00:01Z")],
        [_row(observed={"records": []})],
        [_row(expected={"records": {}, "balance": None})],
        [_row(expected={"records": [], "balance": float("inf")})],
        [_row(observed={"records": [], "balance": False})],
    ],
)
def test_reject_bad_observation_or_conflicting_replay(rows):
    with pytest.raises(ValueError):
        _run(rows)


@pytest.mark.parametrize(
    "record",
    [
        ["short"],
        ["", FIRST, "e", "closed", 1],
        ["s", FIRST, [], "closed", 1],
        ["s", SECOND, "e", "open", None],
        ["s", FIRST, "e", "cancelled", None],
        ["s", FIRST, "e", "unfilled", 0],
        ["s", FIRST, "e", "closed", None],
        ["s", FIRST, "e", "closed", True],
        ["s", FIRST, "e", "closed", float("nan")],
        ["s", FIRST, "e", "closed", 1e12 + 1],
    ],
)
@pytest.mark.parametrize("side", ["expected", "observed"])
def test_invalid_signal_on_either_side_is_not_a_mismatch(side, record):
    a = _row()
    a[side]["records"] = [record]
    with pytest.raises(ValueError):
        _run([a])


def test_reject_signal_reused_in_one_session_or_across_days_and_sides():
    signal = ["s", FIRST, "e", "missed", None]
    with pytest.raises(ValueError, match="duplicate signal"):
        _run([_row(records=[signal, signal])])
    a, b = _row(), _row(SECOND)
    a["expected"]["records"] = [signal]
    b["observed"]["records"] = [["s", SECOND, "e", "closed", 0]]
    with pytest.raises(ValueError, match="duplicate signal"):
        _run([a, b])
