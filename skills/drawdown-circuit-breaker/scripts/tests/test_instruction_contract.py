"""Exercise the published examples with fictional state and validate saved decisions."""

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

SKILL = Path(__file__).resolve().parents[2]
CLI = SKILL / "scripts/check_circuit_breaker.py"
GUIDE = (SKILL / "SKILL.md").read_text(encoding="utf-8")
SCHEMA = "references/circuit-breaker-decision.schema.json"


@pytest.fixture(scope="module")
def validator():
    assert SCHEMA in GUIDE
    schema = json.loads((SKILL / SCHEMA).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def run_cli(directory, *args):
    return subprocess.run(
        [sys.executable, str(CLI), *args], cwd=directory, capture_output=True, text=True, timeout=30
    )


def decision(directory, validator, *args):
    result = run_cli(directory, *args)
    assert result.returncode == 0, result.stderr
    (report,) = (directory / "reports").glob("circuit_breaker_decision_*.json")
    assert report.name in result.stdout
    assert report.with_suffix(".md").exists() == ("--json-only" not in args)
    payload = json.loads(report.read_text(encoding="utf-8"))
    validator.validate(payload)
    assert payload["recommendation"] in result.stdout
    return payload


def test_guide_examples(tmp_path, validator):
    config, example = [json.loads(part.split("```")[0]) for part in GUIDE.split("```json\n")[1:]]
    validator.validate(example)
    commands = GUIDE.replace("\\\n", " ").splitlines()
    seen = set()
    for index, line in enumerate(commands):
        if not line.startswith("python3 "):
            continue
        _, script, *args = shlex.split(line)
        assert script == "skills/drawdown-circuit-breaker/scripts/check_circuit_breaker.py"
        root = tmp_path / str(index)
        root.mkdir()
        (root / "limits.json").write_text(json.dumps(config), encoding="utf-8")
        data = decision(root, validator, *args)
        assert data["data_quality"] == "EMPTY_STATE"
        assert data["recommendation"] == "TRADING_ALLOWED"
        if "--as-of" in args:
            assert data["as_of_date"] == "2026-07-02"
            seen.add("timestamp")
        elif "--config" in args:
            assert data["config"] == {**config, "losing_streak_n": 4}
            seen.add("file")
        elif "--max-daily-loss-pct" in args:
            assert data["config"] == config
            seen.add("flags")
        else:
            seen.add("defaults")
    assert seen == {"defaults", "timestamp", "flags", "file"}


@pytest.mark.parametrize("amount", [10, 5000])
def test_real_decisions_and_session_boundaries(tmp_path, validator, amount):
    state = tmp_path / "state/theses"
    state.mkdir(parents=True)
    for i in range(2):
        event = {"status": "CLOSED", "at": f"2026-07-02T1{i}:00:00-04:00", "realized_pnl": -amount}
        thesis = {
            "thesis_id": f"th_demo_{i}",
            "ticker": "DEMO",
            "status": "CLOSED",
            "status_history": [event],
            "outcome": {"pnl_dollars": -amount},
        }
        (state / f"th_demo_{i}.yaml").write_text(json.dumps(thesis), encoding="utf-8")
    data = decision(
        tmp_path, validator, "--account-size", "100000", "--as-of", "2026-07-02", "--json-only"
    )
    assert data["data_quality"] == "OK"
    assert data["recommendation"] == ("COOLDOWN" if amount == 10 else "HALTED")
    ends = {rule["rule"]: rule["active_until"] for rule in data["triggered_rules"]}
    assert ends["losing_streak_cooldown"] == "2026-07-03T11:00:00-04:00"
    if amount == 5000:
        assert ends["max_daily_loss"] == ends["weekly_drawdown_halt"] == "2026-07-06T00:00:00-04:00"
        assert ends["monthly_drawdown_halt"] == "2026-08-03T00:00:00-04:00"


def test_incomplete_state_and_failed_invocations(tmp_path, validator):
    args = ["--account-size", "100000"]
    bad = tmp_path / "bad.json"
    bad.write_text('{"wrong": 1}', encoding="utf-8")
    for argv, code in [([], 2), ([*args, "--config", str(bad)], 1)]:
        result = run_cli(tmp_path, *argv)
        assert result.returncode == code and result.stderr
        assert not (tmp_path / "reports").exists()
    data = decision(tmp_path, validator, *args, "--state-dir", str(bad))
    assert data["recommendation"] == "HALTED"
    assert data["data_quality"] == "PARTIAL" and data["warnings"]
    assert data["triggered_rules"][0]["active_until"] is None
    data["triggered_rules"][0]["active_until"] = "2026-07-06T00:00:00-04:00"
    assert not validator.is_valid(data)
