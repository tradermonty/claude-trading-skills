"""Boundary and CLI contracts, measured in-process as well as by subprocess E2E."""

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "exit_manager.py"
SPEC = importlib.util.spec_from_file_location("exit_manager_contract", SCRIPT)
EXIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXIT)


def position(**changes):
    return {"symbol": "TEST", "qty": 10, "avg_entry_price": 100, "current_price": 101, **changes}


@pytest.mark.parametrize(
    "changes,breadth,cooldown,reason",
    [
        ({}, None, 0, "none"),
        ({"current_price": 97}, None, 0, "stop_loss"),
        ({"current_price": 106}, None, 0, "take_profit"),
        ({"current_price": 102.9, "highest_price": 105}, None, 0, "trailing_stop"),
        ({"current_price": 102.9001, "highest_price": 105}, None, 0, "none"),
        ({"unrealized_plpc": -0.07}, None, 0, "drawdown_exit"),
        ({"days_held": 15}, None, 0, "timeout"),
        ({"days_held": 14}, None, 0, "none"),
        ({"days_held": 15, "unrealized_plpc": 0.02}, None, 0, "none"),
        ({}, 19.99, 0, "regime_exit"),
        ({}, 20, 0, "none"),
        ({"days_since_stop": 4}, None, 5, "cooldown_violation"),
        ({"days_since_stop": 5}, None, 5, "none"),
        # Explicitly lock the precedence when several exit rules apply.
        ({"current_price": 95, "days_since_stop": 1}, 10, 5, "cooldown_violation"),
        ({"current_price": 95}, 10, 0, "regime_exit"),
    ],
)
def test_exit_boundaries_and_precedence(changes, breadth, cooldown, reason):
    result = EXIT.evaluate_position(
        position(**changes), EXIT.PROFILES["moderate"], breadth, cooldown
    )
    assert result["reason"] == reason
    assert result["decision"] == ("HOLD" if reason == "none" else "SELL")


@pytest.mark.parametrize("wrapper", [None, "positions", "result"])
def test_cli_accepts_snapshot_shapes_and_persists_complete_batch(
    tmp_path, monkeypatch, capsys, wrapper
):
    positions = [position(), position(symbol="EXIT", current_price=95)]
    payload = positions if wrapper is None else {wrapper: positions}
    input_file = tmp_path / "positions.json"
    input_file.write_text(json.dumps(payload))
    output_dir = tmp_path / "reports"
    monkeypatch.setattr(
        sys,
        "argv",
        [str(SCRIPT), "--positions", str(input_file), "--output-dir", str(output_dir)],
    )
    assert EXIT.main() == 0
    captured = capsys.readouterr()
    assert not captured.err
    report = json.loads(captured.out.splitlines()[-1])
    assert (report["total_positions"], report["sells"], report["holds"]) == (2, 1, 1)
    assert [item["symbol"] for item in report["decisions"]] == ["TEST", "EXIT"]
    assert report["decisions"][0]["highest_price"] == 101
    assert report["decisions"][0]["trailing_stop"] == pytest.approx(98.98)
    files = list(output_dir.glob("exit_manager_*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text()) == report


@pytest.mark.parametrize(
    "payload,args,error",
    [
        ("not JSON", [], "Exit Manager:"),
        (json.dumps([position(), position(qty=-1)]), [], "position 1 (TEST)"),
        (json.dumps({"positions": {}}), [], "position array"),
        ("[]", ["--breadth", "nan"], "breadth"),
        ("[]", ["--breadth", "101"], "breadth"),
        ("[]", ["--cooldown-days", "-1"], "cooldown_days"),
    ],
)
def test_cli_rejects_batch_before_publishing(tmp_path, monkeypatch, capsys, payload, args, error):
    output_dir = tmp_path / "reports"
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--output-dir", str(output_dir), *args])
    assert EXIT.main() == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert error in captured.err
    assert not output_dir.exists()
