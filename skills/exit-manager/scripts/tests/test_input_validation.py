"""Invalid broker snapshots must never become normal HOLD decisions."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "exit_manager.py"
SPEC = importlib.util.spec_from_file_location("exit_manager_validation", SCRIPT)
EXIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXIT)


def position(**changes):
    return {"symbol": "TEST", "qty": 10, "avg_entry_price": 100, "current_price": 101, **changes}


@pytest.mark.parametrize(
    "changes",
    [
        {"current_price": "NaN"},
        {"current_price": None},
        {"current_price": 0},
        {"avg_entry_price": -1},
        {"highest_price": "Infinity"},
        {"unrealized_plpc": "NaN"},
        {"unrealized_pl": "Infinity"},
        {"qty": -10, "current_price": 90, "unrealized_plpc": 0.1},
        {"qty": 0},
        {"qty": True},
        {"days_held": -1},
        {"days_held": 1.5},
        {"days_since_stop": None},
        {"symbol": ""},
        {"avg_entry_price": 1.79e308, "unrealized_plpc": 0, "unrealized_pl": 0},
    ],
)
def test_bad_position_fails_batch_without_normal_report(tmp_path, changes):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps([position(), position(**changes)]),
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "position 1" in proc.stderr
    assert not (tmp_path / "reports").exists()


@pytest.mark.parametrize("payload", [{}, {"positions": {}}, [None]])
def test_malformed_container_is_rejected(tmp_path, payload):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert proc.returncode == 2
    assert not proc.stdout


@pytest.mark.parametrize(
    "args", [["--breadth", "nan"], ["--breadth", "101"], ["--cooldown-days", "-1"]]
)
def test_invalid_global_rules_rejected_even_for_empty_batch(tmp_path, args):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input="[]",
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert proc.returncode == 2
    assert not proc.stdout


def test_missing_pnl_is_derived_from_prices():
    result = EXIT.evaluate_position(position(current_price=95), EXIT.PROFILES["moderate"])
    assert result["decision"] == "SELL"
    assert result["unrealized_plpc"] == pytest.approx(-0.05)
    assert result["unrealized_pl"] == pytest.approx(-50)


@pytest.mark.parametrize("current,decision", [(1.069, "HOLD"), (1.0669, "SELL")])
def test_fractional_cent_stop_is_compared_before_rounding(current, decision):
    result = EXIT.evaluate_position(
        position(avg_entry_price=1.1, current_price=current), EXIT.PROFILES["moderate"]
    )
    assert result["decision"] == decision
    assert result["stop_price"] == pytest.approx(1.067)


def test_valid_cli_report_is_persisted_with_the_decision_contract(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps([position(qty=1, current_price=95)]),
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout.splitlines()[-1])
    assert {"profile", "rules", "total_positions", "sells", "holds", "decisions"} <= report.keys()
    assert (report["total_positions"], report["sells"], report["holds"]) == (1, 1, 0)
    decision = report["decisions"][0]
    assert decision["symbol"] == "TEST"
    assert (decision["decision"], decision["reason"]) == ("SELL", "stop_loss")
    assert decision["stop_price"] == pytest.approx(97)
    assert decision["target_price"] == pytest.approx(106)
    assert decision["unrealized_plpc"] == pytest.approx(-0.05)
    files = list((tmp_path / "reports").glob("exit_manager_*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text()) == report
