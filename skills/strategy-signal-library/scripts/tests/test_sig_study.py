"""End-to-end evidence for the frozen example, missing data and prefix invariance."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import signals
from sig_common import canonical
from sig_evaluate import explain, load_study, rows

EXAMPLE = SCRIPTS.parent / "assets/example"


@pytest.fixture
def study(tmp_path):
    return shutil.copytree(EXAMPLE, tmp_path / "inputs") / "study.json"


def update(study, role, change):
    doc = json.loads(study.read_bytes())
    pin = doc["panel"][role]
    path = study.parent / pin["path"]
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        entries = list(reader)
    change(entries)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=reader.fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(entries)
    pin["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    study.write_bytes(canonical(doc))


def test_offline_example_and_handoff_bytes(study, tmp_path, capsys):
    args = ["--study", str(study)]
    for command in ("list", "validate"):
        assert signals.main([command, *(args if command == "validate" else [])]) == 0
        result = json.loads(capsys.readouterr().out)
        if command == "list":
            assert len(result["cards"]) == 6
        else:
            assert result["valid"] and not result["provider_verified"]
    expected = json.loads((study.parent / "expected.json").read_bytes())
    output = tmp_path / "report"
    assert signals.main(["evaluate", *args, "--output-dir", str(output)]) == 0
    coverage = json.loads((output / "coverage.json").read_bytes())
    assert json.loads(capsys.readouterr().out) == coverage
    assert coverage["universe_coverage"] == "unverified" and coverage["research_only"]
    assert coverage["unknown_reasons"] == {"WARM_UP": 20}
    assert coverage["row_count"] == expected["row_count"]
    data = (output / "signals.jsonl").read_bytes()
    catalog = (output / "signal-catalog.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == coverage["panel_sha256"]
    assert hashlib.sha256(catalog).hexdigest() == coverage["catalog_sha256"]
    catalog = json.loads(catalog)
    assert catalog["panel_schema"] == coverage["panel_schema"] == "signal-panel/v1"
    observed = [json.loads(line) for line in data.splitlines()]
    keys = [(r["instrument_id"], r["decision_at"], r["signal_id"]) for r in observed]
    assert len(set(keys)) == len(observed) == coverage["row_count"]
    for row in observed:
        assert row["rule_id"] == catalog["conditions"][row["signal_id"]]["rule_id"]
    last = {r["signal_id"]: r for r in observed if r["session"] == expected["session"]}
    assert last.keys() == expected["decisions"].keys()
    for key, answer in expected["decisions"].items():
        assert last[key]["state"] == answer["state"]
        assert last[key]["value"] == pytest.approx(answer["value"], rel=1e-14)
        assert last[key]["threshold"] == answer["threshold"]
    assert last["sma_cross"]["previous"]["value"] == 10
    assert last["sma_cross"]["previous"]["threshold"] == 10.5
    assert last["breakout"]["source_window"] == {
        "first_session": "2025-03-06",
        "last_session": "2025-03-11",
    }
    assert (
        signals.main(
            [
                "explain",
                *args,
                "--session",
                expected["session"],
                "--signal",
                "breakout",
                "--instrument",
                "DEMO",
            ]
        )
        == 0
    )
    detail = json.loads(capsys.readouterr().out)["decision"]
    source = detail.pop("current_inputs")
    assert detail == last["breakout"]
    assert [r["high"] for r in source["right"]["sources"]] == [10, 12, 11]
    assert source["left"]["sources"][0]["close"] == 13
    assert signals.main(["evaluate", *args, "--output-dir", str(output)]) == 2
    assert "new directory" in capsys.readouterr().err
    assert (output / "signals.jsonl").read_bytes() == data


@pytest.mark.parametrize("seconds", ["00", "01"])
def test_publication_boundary_and_no_leak_in_explanation(study, seconds):
    update(
        study,
        "observations",
        lambda bars: bars[-1].update(available_at=f"2025-03-11T16:05:{seconds}-04:00"),
    )
    catalog, panel = load_study(study)
    for signal in ("breakout", "volume_gt", "volume_gte"):
        d = explain(catalog, panel, "DEMO", "2025-03-11", signal)["decision"]
        if seconds == "01":
            assert (d["state"], d["reason"], d["value"]) == ("UNKNOWN", "LATE_INPUT", None)
            assert d["current_inputs"]["left"]["sources"][-1] == {
                "session": "2025-03-11",
                "reason": "LATE_INPUT",
            }
        else:
            assert d["state"] in ("TRUE", "FALSE")
        if signal == "breakout":
            assert d["threshold"] == 12


def test_crossing_needs_two_known_decisions_even_after_data_arrive(study):
    update(study, "observations", lambda bars: bars[2].update(available_at="2025-03-11T14:00:00Z"))
    catalog, panel = load_study(study)
    d = explain(catalog, panel, "DEMO", "2025-03-11", "sma_cross")["decision"]
    assert (d["value"], d["threshold"]) == (13, 11.5)
    assert d["previous"]["value"] is None
    assert d["previous_inputs"]["left"]["sources"][0]["reason"] == "LATE_INPUT"
    assert (d["state"], d["reason"]) == ("UNKNOWN", "LATE_INPUT")
    assert explain(catalog, panel, "DEMO", "2025-03-11", "breakout")["decision"]["state"] == "TRUE"


@pytest.mark.parametrize("method", ["truncate", "replace"])
def test_changing_future_bars_cannot_change_earlier_rows(study, method):
    old, data = load_study(study)
    before = list(rows(old, data))
    if method == "truncate":
        for role in ("observations", "sessions"):
            update(study, role, lambda entries: entries.pop())
    else:
        update(study, "observations", lambda bars: bars[-1].update(close="7", low="6", volume="0"))
    new, panel = load_study(study)
    assert panel.digest != data.digest
    assert new == old
    replay = list(rows(new, panel))
    assert before[:24] == replay[:24]
    assert before[24:] != replay[24:]


def test_no_cross_instrument_state(study):
    before = list(rows(*load_study(study)))

    def extra(bars):
        bars.extend(
            [
                {
                    **b,
                    "security_id": "OTHER",
                    "open": 5,
                    "high": 5,
                    "low": 5,
                    "close": 5,
                    "volume": 0,
                }
                for b in bars
            ]
        )

    update(study, "observations", extra)
    doc = json.loads(study.read_bytes())
    doc["panel"]["scope"] = "independent"
    study.write_bytes(canonical(doc))
    after = list(rows(*load_study(study)))
    assert [r for r in after if r["instrument_id"] == "DEMO"] == before
    other = {
        r["signal_id"]: r
        for r in after
        if r["instrument_id"] == "OTHER" and r["session"] == "2025-03-11"
    }
    assert other["rsi_midpoint"]["value"] == 50
    assert other["volume_gt"]["reason"] == "ZERO_DENOMINATOR"
    assert other["breakout"]["state"] == "FALSE"


def test_absent_session_prevents_lag_from_sliding(study):
    update(study, "observations", lambda entries: entries.pop(2))
    doc = json.loads(study.read_bytes())
    doc["blueprint"]["features"][4].update(lag_bars=1, lookback_bars=1)
    study.write_bytes(canonical(doc))
    catalog, panel = load_study(study)
    for name in ("positive_return", "volume_gt", "breakout"):
        answer = explain(catalog, panel, "DEMO", "2025-03-11", name)["decision"]
        assert answer["reason"] == "MISSING_SESSION" and answer["state"] == "UNKNOWN"


@pytest.mark.parametrize(
    ("op", "wanted"),
    [
        ("gt", "FALSE"),
        ("gte", "TRUE"),
        ("lt", "FALSE"),
        ("lte", "TRUE"),
        ("eq", "TRUE"),
        ("ne", "FALSE"),
        ("cross_above", "UNKNOWN"),
        ("cross_below", "UNKNOWN"),
    ],
)
def test_typed_comparisons_on_equality(study, op, wanted):
    doc = json.loads(study.read_bytes())
    doc["conditions"][2]["operator"] = op
    study.write_bytes(canonical(doc))
    d = explain(*load_study(study), "DEMO", "2025-03-11", "volume_gt")["decision"]
    assert d["state"] == wanted


@pytest.mark.parametrize("op", ["gt", "cross_above"])
def test_rsi_at_threshold_stays_false_after_flat_close(study, op):
    def change(entries):
        # Closes 9, 12, 10, 10 seed two-session RSI at exactly 60.
        entries[1]["close"] = "12"
        entries[-1]["close"] = "10"

    update(study, "observations", change)
    doc = json.loads(study.read_bytes())
    rule = next(c for c in doc["conditions"] if c["id"] == "rsi_midpoint")
    rule["operator"] = op
    rule["right"]["value"] = 60
    study.write_bytes(canonical(doc))
    catalog, panel = load_study(study)
    decision = explain(catalog, panel, "DEMO", "2025-03-11", rule["id"])["decision"]
    assert decision["state"] == "FALSE"
    assert decision["value"] == decision["threshold"] == 60
    if op == "cross_above":
        assert decision["previous"]["value"] == 60


def test_cross_below_and_reentry(study):
    doc = json.loads(study.read_bytes())
    doc["conditions"][4]["operator"] = "cross_below"
    study.write_bytes(canonical(doc))
    catalog, panel = load_study(study)
    d = explain(catalog, panel, "DEMO", "2025-03-10", "sma_cross")["decision"]
    assert d["state"] == "TRUE"
    panel.members["DEMO"][1] = False
    d = explain(catalog, panel, "DEMO", "2025-03-10", "sma_cross")["decision"]
    assert d["reason"] == "NO_PREVIOUS"
    assert all(r["session"] != "2025-03-07" for r in rows(catalog, panel))


@pytest.mark.parametrize(
    "name", ["../bars.csv", "/bars.csv", "missing.csv", "alias.csv", "sessions.csv"]
)
def test_pins_and_paths_fail_before_output(study, name, tmp_path, capsys):
    doc = json.loads(study.read_bytes())
    doc["panel"]["observations"]["path"] = name
    if name == "alias.csv":
        (study.parent / name).symlink_to(study.parent / "bars.csv")
    study.write_bytes(canonical(doc))
    output = tmp_path / "out"
    assert signals.main(["evaluate", "--study", str(study), "--output-dir", str(output)]) == 2
    assert "panel.observations" in capsys.readouterr().err
    assert not output.exists()
