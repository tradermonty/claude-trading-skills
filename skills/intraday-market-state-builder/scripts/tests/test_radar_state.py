"""Point-in-time contract, CLI and independently calculated bar features."""

import json
from pathlib import Path

import pytest
from build_intraday_snapshot import main
from jsonschema import Draft202012Validator
from radar_state import SnapshotBuilder, build_snapshot

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "assets" / "replay.json"
OUTPUT = ROOT / "assets" / "snapshot.json"
SCHEMA = ROOT / "references" / "snapshot.schema.json"


@pytest.fixture
def tape():
    return json.loads(INPUT.read_text(encoding="utf-8"))


def get_event(tape, eid="m1", symbol="BREAK"):
    return next(e for e in tape["events"] if e["symbol"] == symbol and e["id"] == eid)


def at(tape, time="14:35:15"):
    return build_snapshot(tape, "2025-01-10T" + time + "Z")["rows"][0]


def test_export_and_schema(tape):
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    check = Draft202012Validator(schema)
    result = build_snapshot(tape)
    assert result == json.loads(OUTPUT.read_text(encoding="utf-8"))
    check.validate(result)
    check.validate(build_snapshot(tape, "2025-01-10T14:35:35Z"))
    tape.pop("benchmark")
    tape["events"] = [e for e in tape["events"] if e["symbol"] != "INDEX"]
    tape["plans"]["BOUNCE"] = {"flags": ["rebound"], "frozen_at": "2025-01-10T14:29:59Z"}
    get_event(tape)["volume"] = -1
    check.validate(build_snapshot(tape))
    result["rows"][0]["bars"]["last_5m"]["complete"] = False
    assert not check.is_valid(result)


def test_watchlist_and_hand_calculated_features(tape):
    out = build_snapshot(tape)
    assert [r["symbol"] for r in out["rows"]] == tape["watchlist"]
    assert out["coverage"] == {"ok": 2, "missing": 1, "stale": 1, "invalid": 0}
    br, bounce, stale, empty = out["rows"]
    assert stale["bar_age_s"] == 255 and stale["issues"][-1] == "old_bar"
    assert empty["features"] is None and empty["status"] == "missing"
    assert br["features"]["path"] == [98, 99, 99, 100, 101]
    assert br["features"]["rvol"] == 2
    assert br["features"]["vwap"] == pytest.approx(209200 / 2100)
    assert br["features"]["pivot_distance_pct"] == pytest.approx(1)
    assert br["features"]["relative_return_pct"] == pytest.approx(300 / 98 - 1)
    assert br["bars"]["last_1m"]["volume"] == 300
    assert br["bars"]["last_5m"]["volume"] == 700
    assert br["bars"]["last_5m"]["close"] == 101
    assert br["bars"]["partial_1m"]["close"] == 101.5
    assert br["bars"]["partial_5m"]["volume"] == 120
    assert bounce["features"]["path"] == [49, 47, 45, 47, 49]
    assert bounce["features"]["range_pct"] == 10
    assert bounce["features"]["relative_return_pct"] == pytest.approx(-3)
    assert bounce["features"]["pivot_distance_pct"] is None
    assert bounce["flow"]["spread_usd"] is bounce["flow"]["signed_volume"] is None


def test_receipt_cutoffs_and_rewind(tape):
    builder = SnapshotBuilder(tape)
    builder.update(tape["events"][:-2])
    before = builder.snapshot(tape["as_of"])
    assert before == build_snapshot(tape)
    builder.update(reversed(tape["events"][-2:]))
    assert at(tape, "14:35:21")["flow"]["signed_volume"] == 20
    assert at(tape, "14:35:22")["flow"]["signed_volume"] == 13
    assert at(tape, "14:35:29")["features"]["last"] == 101
    late = builder.snapshot("2025-01-10T14:35:30Z")
    assert late == build_snapshot(tape, "2025-01-10T09:35:30-05:00")
    corrected = late["rows"][0]
    assert corrected["features"]["last"] == 100.5
    assert corrected["bars"]["last_5m"]["received_at"] == late["as_of"]
    assert corrected["bars"]["last_5m"]["volume"] == 800
    assert corrected["features"]["rvol"] == pytest.approx(400 / 150)
    assert builder.snapshot(tape["as_of"]) == before
    assert late["snapshot_id"] != before["snapshot_id"]


def test_duplicates_and_order(tape):
    before = build_snapshot(tape)
    tape["events"].reverse()
    tape["events"].append(get_event(tape).copy())
    assert build_snapshot(tape) == before
    tape["events"][-1]["minutes"] = True
    assert at(tape)["status"] == "invalid"


def test_atomic_routing(tape):
    builder = SnapshotBuilder(tape)
    with pytest.raises(ValueError):
        builder.update([get_event(tape), {"symbol": "OTHER"}])
    assert builder.snapshot(tape["as_of"])["coverage"]["missing"] == 4


def test_short_session_filters_off_hours(tape):
    tape["calendar"][-1].update(close="2025-01-10T14:35:00Z", full_session=False)
    for time in ("14:29:59", "14:35:01"):
        stamp = "2025-01-10T" + time + "Z"
        tape["events"].append(
            dict(get_event(tape, "q1"), id=time, timestamp=stamp, received_at=stamp)
        )
    assert at(tape, "14:35:00")["status"] == "ok"
    row = at(tape)
    assert row["status"] == "stale" and "session_closed" in row["issues"]
    assert row["flow"]["quote_status"] == "missing"
    assert row["bars"]["partial_1m"] is None
    assert row["bars"]["last_5m"]["close"] == 101


def test_opening_partial_and_completion(tape):
    stamp = "2025-01-10T14:30:20.1Z"
    tape["events"].append(
        dict(get_event(tape, "live6"), id="opening", timestamp=stamp, received_at=stamp)
    )
    row = at(tape, "14:30:21")
    assert row["status"] == "missing" and row["features"] is None
    assert row["bars"]["partial_1m"]["timestamp"].endswith("20.100000Z")
    assert row["bars"]["last_5m"] is None
    assert at(tape, "14:31:00")["bars"]["partial_1m"] is None
    assert at(tape, "14:31:01")["bars"]["partial_5m"]["volume"] == 100
    assert at(tape, "14:35:00")["bars"]["last_5m"] is None


def test_interrupted_path(tape):
    tape["events"].remove(get_event(tape, "m2"))
    assert at(tape)["status"] == "invalid"


def test_benchmark_alignment_and_age_threshold(tape):
    tape["events"].remove(get_event(tape, "m5", "INDEX"))
    row = at(tape)
    assert row["features"]["relative_return_pct"] is None
    assert "benchmark_unavailable" in row["issues"]
    assert at(tape, "14:36:30")["status"] == "ok"
    assert at(tape, "14:36:31")["status"] == "stale"


@pytest.mark.parametrize("change", ["missing", "short", "zero", "insufficient", "late"])
def test_volume_reference(tape, change):
    if change == "missing":
        tape["events"].remove(get_event(tape, "hist-7"))
    elif change == "short":
        tape["calendar"][0]["full_session"] = False
    elif change == "zero":
        for event in tape["events"]:
            if event["type"] == "bar":
                event["volume"] = 0
        assert at(tape)["features"]["vwap"] is None
    elif change == "late":
        get_event(tape, "hist-8")["received_at"] = "2025-01-10T14:35:25Z"
    else:
        tape["rvol_sessions"] = 3
    assert at(tape)["features"]["rvol"] is None


@pytest.mark.parametrize(
    "patch",
    [
        {"volume": -1},
        {"high": 97},
        {"minutes": 5},
        {"basis": "adjusted"},
        {"received_at": "2025-01-10T14:30:59Z"},
        {"received_at": None},
        {"complete": False},
        {"close": float("nan")},
        {"open": True},
        {"revision": -1},
        {"type": "unknown"},
        {"id": ""},
    ],
)
def test_invalid_observation_isolated_to_one_row(tape, patch):
    get_event(tape).update(patch)
    result = build_snapshot(tape)
    assert result["coverage"]["invalid"] == 1
    assert result["rows"][0]["features"] is None
    assert result["rows"][1]["status"] == "ok"


@pytest.mark.parametrize(
    "patch",
    [
        {"stop": 100},
        {"pivot": 1e-308},
        {"max_entry": 99},
        {"frozen_at": "2025-01-10T14:30:00Z"},
        {"frozen_at": "2025-01-08T20:59:59Z"},
        {"units": 100},
    ],
)
def test_invalid_plan(tape, patch):
    tape["plans"]["BREAK"].update(patch)
    assert at(tape)["status"] == "invalid"


@pytest.mark.parametrize(
    "patch",
    [
        {"watchlist": ["BREAK", "BREAK"]},
        {"session_id": "2025-01-01"},
        {"as_of": "2025-01-10T14:35:00"},
        {"as_of": "2025-01-10T14:29:59Z"},
        {"as_of": "2025-01-11T14:31:00Z"},
        {"events": {}},
        {"flow_window_s": 0},
        {"mode": "live"},
        {"source": ""},
        {"plans": {"OTHER": {}}},
    ],
)
def test_invalid_request(tape, patch):
    tape.update(patch)
    with pytest.raises(ValueError):
        build_snapshot(tape)


def test_cli_output_and_errors(tape, tmp_path, capsys):
    args = ["--input", str(INPUT)]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == build_snapshot(tape)
    output = tmp_path / "new.json"
    target = args + ["--output", str(output)]
    assert main(target) == 0
    assert main(target + ["--as-of", "2025-01-10T14:35:35Z"]) == 2
    assert json.loads(output.read_text()) == build_snapshot(tape)
    output.write_text('{"a": 1, "a": 2}')
    assert main(["--input", str(output)]) == 2
    assert "duplicate JSON key" in capsys.readouterr().err


def test_forward_ingest_matches_every_receipt_and_rewind(tape):
    builder = SnapshotBuilder(tape)
    original = tape["events"]
    tape["events"] = []
    # Force append, equal-receipt updates, a repeated ID, and corrections.
    for e in original + [original[0], original[-1]]:
        tape["events"].append(e)
        builder.update([e])
        cutoff = max(e["received_at"], tape["calendar"][-1]["open"])
        assert builder.snapshot(cutoff) == build_snapshot(tape, cutoff)
    for cutoff in ("14:35:15", "14:35:30", "14:34:25", "14:35:09", "14:35:35"):
        t = "2025-01-10T" + cutoff + "Z"
        assert builder.snapshot(t) == build_snapshot(tape, t)


def test_incremental_gap_recovers_and_corrects_older_extreme(tape):
    b = SnapshotBuilder(tape)
    events = [get_event(tape, k) for k in ("m1", "m3", "m2", "m4", "m5")]
    changes = dict(
        events[2], id="m2", received_at="2025-01-10T14:35:13Z", revision=1, high=110, volume=300
    )
    for index, event in enumerate([*events, changes]):
        b.update([event])
        row = b.snapshot(tape["as_of"])["rows"][0]
        if event["id"] == "m3":
            assert row["status"] == "invalid"
        elif index < 3:
            assert row["status"] == "stale"
        else:
            assert row["status"] == "ok"
    assert row["features"]["high"] == 110
    assert row["bars"]["last_5m"]["volume"] == 900
    assert b.snapshot("2025-01-10T14:35:12Z")["rows"][0]["features"]["high"] == 101


def test_late_invalid_values_do_not_affect_previous_snapshot(tape):
    b = SnapshotBuilder(tape)
    b.update(tape["events"][:-2])
    before = b.snapshot(tape["as_of"])
    b.update([dict(get_event(tape, "t3"), price=-1)])
    assert before == b.snapshot(tape["as_of"])
    assert b.snapshot("2025-01-10T14:35:22Z")["rows"][0]["status"] == "invalid"
    assert before == b.snapshot(tape["as_of"])
