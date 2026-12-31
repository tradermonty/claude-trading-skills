"""Offline replay of a fictional watchlist, including expiry without a new quote."""

import json
from pathlib import Path

import pytest
from radar_replay import frames, measure, replay

ASSETS = Path(__file__).resolve().parents[2] / "assets"


def test_series_matches_export_and_does_not_repeat_arrivals():
    result = replay()
    assert result == replay()
    expected = json.loads((ASSETS / "expected.json").read_text(encoding="utf-8"))
    assert result["summary"] == expected
    assert sum(e["kind"] == "candidate_entered" for e in result["events"]) == 1
    assert sum(e["kind"] == "expired" for e in result["events"]) == 1
    timeline = result["summary"]["timeline"]
    assert [row["state"] for row in timeline] == ["APPROACHING"] * 2 + ["CANDIDATE"] * 4 + ["STALE"]
    assert timeline[0]["coverage"]["status"] == "no_candidates"
    assert timeline[-1]["coverage"]["status"] == "incomplete"
    assert timeline[-1]["entered_at"] == "2025-01-10T14:35:15Z"
    assert result["view"]["rankings"]["rebound"] == []
    assert result["view"]["recent"][0]["state"] == "STALE"


@pytest.mark.parametrize("bad_size", [0, -1, 1.0, True, 501])
def test_bounded_simulation(bad_size):
    with pytest.raises(ValueError):
        list(frames(bad_size))


@pytest.mark.parametrize("size", [100, 200])
def test_fixed_order_ranked_list_and_expired_history(size):
    result = replay(size)
    watchlist = result["view"]["watchlist"]
    assert [row["symbol"] for row in watchlist] == [f"SIM{i:03}" for i in range(1, size + 1)]
    leaders = ["SIM002", "SIM007", "SIM011", "SIM019", "SIM027"]
    timeline = result["summary"]["timeline"]
    assert timeline[2]["leaders"] == leaders
    assert timeline[3]["leaders"] == leaders[-1:] + leaders[:-1]
    assert (timeline[3]["rank"], timeline[3]["fit"]) == (2, 88)
    assert not timeline[-1]["leaders"]
    recent = result["view"]["recent"]
    assert sorted(row["symbol"] for row in recent) == leaders
    assert {row["entered_at"] for row in recent} == {"2025-01-10T14:35:15Z"}
    assert all(row["state"] == "STALE" for row in recent)


def test_benchmark_retains_all_cells():
    report = measure(500)
    assert report["cells"] == 2000
    assert report["entry_count"] == report["expiry_count"] == 5
    assert all(cycle["coverage"]["cells"] == 2000 for cycle in report["cycles"])
    assert all(c["step_ms"] >= 0 and c["view_ms"] >= 0 for c in report["cycles"])
    assert report["cycles"][-1]["step"] == "expire"
    assert report["cycles"][-1]["coverage"]["stale"] == 5


def test_inspection_tracks_priority_without_moving_or_reentering():
    from monitor_engine import Monitor

    monitor = Monitor(watchlist_id="example")
    tape = iter(frames(100))
    for _ in range(3):
        monitor.update(**next(tape))
    before = monitor.view()
    assert before["rankings"]["rebound"][-1] == "SIM027"
    entry = monitor.inspect("SIM027")["strategies"]["rebound"]
    assert (entry["rank"], entry["fit"]) == (5, 82)
    changes = monitor.update(**next(tape))
    assert not any(e["kind"] == "candidate_entered" for e in changes)
    after = monitor.view()
    assert after["rankings"]["rebound"][0] == "SIM027"
    assert before["rankings"]["rebound"][-1] == "SIM027"
    assert before["watchlist"][26]["symbol"] == after["watchlist"][26]["symbol"] == "SIM027"
    current = monitor.inspect("SIM027")["strategies"]["rebound"]
    assert (current["rank"], current["fit"]) == (1, 90)
    assert current["entered_at"] == entry["entered_at"]
    assert len(after["recent"]) == 5


def test_restart_on_every_refresh_deduplicates_each_event():
    from monitor_engine import Monitor

    def apply(monitor, frame):
        if "snapshot" in frame:
            return monitor.update(**frame)
        return monitor.expire(**frame)

    restored = Monitor(watchlist_id="demo")
    events = []
    for frame in frames():
        events.extend(apply(restored, frame))
        restored = Monitor.restore(json.loads(json.dumps(restored.view())))
        assert apply(restored, frame) == []
    baseline = replay()
    assert events == baseline["events"]
    assert restored.view() == baseline["view"]
    assert len({event["event_id"] for event in events}) == len(events)
    for frame in frames():
        assert apply(restored, frame) == []
    assert restored.view() == baseline["view"]
