import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import event_panel as p
import mine_events as m


def fixture(omit=()):
    days = [(date(2023, 1, 1) + timedelta(days=i)).isoformat() for i in range(330) if i not in omit]
    closes = [p.instant(d + "T16:00:00-05:00") for d in days]
    bars = {
        (i, s): (100.0, 100.0, c + timedelta(minutes=5))
        for i, c in enumerate(closes)
        for s in "ABCDE"
    }
    roster = [{s: "Tech" if s != "E" else "Other" for s in "ABCDE"} for _ in days]
    return p.Panel(days, closes, bars, roster, {})


def event(panel, i=254, sid="A", hour=8):
    d = panel.days[i]
    return {
        "security_id": sid,
        "period": d,
        "released_at": f"{d}T{hour:02}:00:00-05:00",
        "available_at": f"{d}T{hour:02}:01:00-05:00",
        "eps": 2,
        "revenue": 110,
        "consensus": [
            {
                "as_of": panel.days[i - 1] + "T12:00:00-05:00",
                "available_at": panel.days[i - 1] + "T12:05:00-05:00",
                "eps": 1,
                "revenue": 100,
            }
        ],
    }


@pytest.mark.parametrize("hour,day", [(8, 254), (17, 255), (16, 255)])
def test_clock(hour, day):
    panel = fixture()
    result = m.study(panel, [event(panel, hour=hour)])
    row = result["events"][0]
    assert row["index"] == day
    assert row["reaction"] == "muted"
    assert row["controls"] == ["B", "C", "D"]
    assert row["outcomes"]["0"]["1"]["entry"] == panel.days[day + 1]
    assert row["outcomes"]["1"]["1"]["entry"] == panel.days[day + 2]


def test_prior_vintage():
    panel = fixture()
    e = event(panel)
    e["consensus"] += [
        dict(e["consensus"][0], as_of=e["released_at"], available_at=e["available_at"], eps=9)
    ]
    row = m.study(panel, [e])["events"][0]
    assert row["surprise"] == 0.01
    assert row["revenue_beat"]
    e["consensus"].pop(0)
    result = m.study(panel, [e])
    assert result["excluded"] == {"missing_consensus": 1}
    assert result["status"] == "INSUFFICIENT_DATA"


def test_contrary_costs_and_delay():
    panel = fixture()
    for i, o, c in [(254, 100, 96), (255, 100, 101), (256, 110, 110), (257, 99, 99)]:
        panel.bars[i, "A"] = (o, c, panel.closes[i] + timedelta(minutes=1))
    row = m.study(panel, [event(panel)])["events"][0]
    assert row["reaction"] == "contrary"
    today = row["outcomes"]["0"]["1"]
    assert today["gross_excess"] == pytest.approx(0.1)
    assert today["net_excess"]["20"] < today["gross_excess"]
    assert row["outcomes"]["1"]["1"]["gross_excess"] == pytest.approx(-0.1)


def test_overlap_and_busy():
    panel = fixture()
    result = m.study(
        panel, [event(panel, 252, "B"), event(panel), event(panel, 254, "C"), event(panel, 260)]
    )
    a = result["events"][1]
    assert a["controls"] == ["B", "D"]
    assert a["busy"] and a["other_reports"] == 1
    assert result["events"][-1]["outcomes"]["0"]["20"]["overlap"]
    assert not result["events"][-1]["outcomes"]["0"]["1"]["overlap"]


def test_missing_control_blocks_horizon():
    panel = fixture()
    del panel.bars[260, "D"]
    row = m.study(panel, [event(panel)])["events"][0]
    assert row["outcomes"]["0"]["5"]["reason"] == "missing_fill"
    assert "gross_excess" in row["outcomes"]["0"]["1"]


def test_late_actual_and_duplicate():
    panel = fixture()
    e = event(panel)
    e["available_at"] = panel.days[255] + "T10:00:00-05:00"
    assert m.study(panel, [e])["excluded"] == {"late_release": 1}
    with pytest.raises(ValueError):
        m.study(panel, [e, e])


def test_cuts_and_revision():
    panel = fixture()
    first = event(panel, 253, "D")
    a = event(panel)
    b = event(panel, 254, "C")
    b["eps"] = 100
    future = event(panel, 256, "B")
    for data in ([first, a, b], [future, b, a, first]):
        row = m.study(panel, data)["events"][1]
        assert row["surprise_cut"] == 0.01
        assert row["E01"] and row["E02"] and row["E03"]
    a["consensus"][0].pop("revenue")
    assert m.study(panel, [first, a])["events"][1]["E02"] is None


def test_early_close_and_censoring():
    panel = fixture()
    panel.closes[254] -= timedelta(hours=3)
    assert m.study(panel, [event(panel, hour=14)])["events"][0]["index"] == 255
    row = m.study(panel, [event(panel, 320)])["events"][0]
    assert row["outcomes"]["0"]["60"] == {"reason": "right_censored"}
    assert m.study(panel, [event(panel, 1)])["events"][0]["busy"] is None


def test_no_peer_and_delisting():
    panel = fixture()
    assert m.study(panel, [event(panel, sid="E")])["excluded"] == {"no_control": 1}
    panel.terminal["A"] = (256, -1.0)
    row = m.study(panel, [event(panel)])["events"][0]
    assert row["outcomes"]["0"]["1"]["gross_excess"] == 0
    assert row["outcomes"]["0"]["5"]["gross_excess"] == -1


def test_intervals():
    from event_summary import interval

    assert interval({1: 1}, 1) is None
    x = dict(enumerate(range(20)))
    assert interval(x, 5)[1] > interval(x, 1)[1]


def test_report_gate(tmp_path, monkeypatch, capsys):
    import json
    import shutil
    import subprocess

    scripts = Path(__file__).resolve().parents[2]
    checker = scripts.parent / "data-quality-checker"
    root = tmp_path / "snapshot"
    shutil.copytree(checker / "assets/research_panel_example/clean", root)
    cal = root / "calendar.csv"
    days = cal.read_text().splitlines()[1:]
    cal.write_text(
        "date,close_at\n"
        + "".join(
            f"{d},{d}T16:00:00-04:00\n" if d >= "2026-03-08" else f"{d},{d}T16:00:00-05:00\n"
            for d in days
        )
    )
    manifest = root / "manifest.json"
    subprocess.run(
        [
            sys.executable,
            str(checker / "scripts/check_research_panel.py"),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(root),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    report = next(root.glob("research_panel_check*.json"))
    data = json.loads(report.read_text())
    argv = [
        "mine_events.py",
        "--manifest",
        str(manifest),
        "--report",
        str(report),
        "--events",
        str(scripts / "assets/events.json"),
        "--check-hash",
        data["check_hash"],
    ]
    monkeypatch.setattr(sys, "argv", argv)
    assert m.main() == 0
    row = json.loads(capsys.readouterr().out)["events"][0]
    assert row["controls"] == ["SYN0003"]
    assert row["outcomes"]["0"]["1"]["entry"] == "2026-01-12"
    argv[-1] = "wrong"
    assert m.main() == 2
    argv[-1] = data["check_hash"]
    report.write_text(json.dumps({**data, "gate_flags": ["look_ahead_unchecked"]}))
    assert m.main() == 2
    report.write_text(json.dumps(data))
    cal.write_text(cal.read_text() + "\n")
    assert m.main() == 2


def test_revised_print_and_intraday():
    panel = fixture()
    with pytest.raises(ValueError, match="Revised"):
        m.study(panel, [dict(event(panel), revision=1)])
    assert m.study(panel, [event(panel, hour=11)])["excluded"] == {"intraday": 1}
    with pytest.raises(ValueError):
        p.instant("2026-01-04T08:00:00")


def test_date_weights_and_nulls():
    panel = fixture()
    rows = [event(panel, 254, "A"), event(panel, 254, "C"), event(panel, 260, "D")]
    panel.bars[256, "A"] = (120, 120, panel.closes[256])
    rows[0].pop("revenue")
    result = m.study(panel, rows)
    summary = next(
        c for c in result["summary"] if c["group"] == "all" and c["horizon"] == 1 and not c["delay"]
    )
    assert summary["n_events"] == 3 and summary["n_dates"] == 2
    assert summary["net"]["0"]["mean"] == pytest.approx(0.05)
    assert result["coverage"]["missing_revenue_pairs"] == 1
    assert summary["net"]["0"]["interval95"] is None


def test_release_groups_isolate_same_reaction_day():
    panel = fixture()
    prior = event(panel, 253, "A", hour=16)
    prior["available_at"] = panel.days[254] + "T07:30:00-04:00"
    opening = event(panel, 254, "B")
    for sid, price in (("A", 110), ("B", 90)):
        panel.bars[256, sid] = (price, price, panel.closes[256])
    result = m.study(panel, [opening, prior])
    assert [(r["index"], r["release_timing"]) for r in result["events"]] == [
        (254, "after_close"),
        (254, "before_open"),
    ]
    cells = {(c["group"], c["delay"], c["horizon"]): c for c in result["summary"]}
    for group, expected in [("before_open", -0.1), ("after_close", 0.1)]:
        for delay in (0, 1):
            for h in (1, 5, 20, 60):
                assert cells[group, delay, h]["n_events"] == 1
        assert cells[group, 0, 1]["net"]["0"]["mean"] == pytest.approx(expected)
        assert cells["beat/muted/" + group, 0, 1]["net"]["0"]["mean"] == pytest.approx(expected)
    assert cells["all", 0, 1]["n_events"] == 2
    assert cells["all", 0, 1]["net"]["0"]["mean"] == pytest.approx(0)


def test_release_timing_uses_exchange_date_and_short_close():
    panel = fixture()
    panel.closes[253] = p.instant(panel.days[253] + "T13:00:00-04:00")
    for release in (panel.days[253] + "T13:00:00-04:00", panel.days[254] + "T01:00:00Z"):
        e = event(panel, 253)
        e.update(released_at=release, available_at=release)
        assert m.study(panel, [e])["events"][0]["release_timing"] == "after_close"
    e = event(panel, 254)
    e.update(
        released_at=panel.days[254] + "T13:30:00Z", available_at=panel.days[254] + "T13:31:00Z"
    )
    assert m.study(panel, [e])["excluded"] == {"intraday": 1}


def test_weekend_release_is_separate():
    panel = fixture(omit=(6, 7))  # January 7–8, 2023
    e = event(panel, 6)
    e.update(released_at="2023-01-08T16:00:00Z", available_at="2023-01-08T16:01:00Z")
    result = m.study(panel, [e])
    assert result["events"][0]["release_timing"] == "non_session"
    assert not {"before_open", "after_close"} & {r["group"] for r in result["summary"]}


def test_weekend_delisting_settles_at_last_session(tmp_path):
    """Issue #1068: a non-session delisting date must not abort the run."""
    import json
    import shutil
    import subprocess

    checker = Path(__file__).resolve().parents[3] / "data-quality-checker"
    root = tmp_path / "snapshot"
    shutil.copytree(checker / "assets/research_panel_example/clean", root)
    master = root / "security_master.csv"
    # 2026-03-07 is a Saturday; the last session on or before it is 2026-03-06.
    master.write_text(master.read_text().replace("2026-03-03,acquired", "2026-03-07,acquired"))
    cal = root / "calendar.csv"
    days = cal.read_text().splitlines()[1:]
    offset = {True: "-04:00", False: "-05:00"}
    cal.write_text(
        "date,close_at\n" + "".join(f"{d},{d}T16:00:00{offset[d >= '2026-03-08']}\n" for d in days)
    )
    manifest = root / "manifest.json"
    subprocess.run(
        [
            sys.executable,
            str(checker / "scripts/check_research_panel.py"),
            "--manifest",
            str(manifest),
            "--output-dir",
            str(root),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    report = next(root.glob("research_panel_check*.json"))
    panel, _ = p.load(manifest, report, json.loads(report.read_text())["check_hash"])
    assert panel.terminal["SYN0009"] == (panel.days.index("2026-03-06"), 0.08)


def test_invalid_input_status(tmp_path, monkeypatch, capsys):
    import json

    missing = str(tmp_path / "missing.json")
    argv = ["mine_events.py", "--manifest", missing, "--report", missing]
    monkeypatch.setattr(sys, "argv", argv + ["--events", missing, "--check-hash", "x"])
    assert m.main() == 2
    assert json.loads(capsys.readouterr().err)["status"] == "INVALID_INPUT"
