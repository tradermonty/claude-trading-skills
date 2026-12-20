"""Check the documented CLI against the bundled report schema and actual outputs."""

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

SKILL = Path(__file__).resolve().parents[2]
SCRIPT = SKILL / "scripts" / "position_sizer.py"
INSTRUCTIONS = (SKILL / "SKILL.md").read_text(encoding="utf-8")
SCHEMA = json.loads(
    (SKILL / "references" / "position-sizer.schema.json").read_text(encoding="utf-8")
)
VALIDATOR = Draft202012Validator(SCHEMA)


def run_cli(directory, args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=15,
    )


def report(directory, args):
    result = run_cli(directory, args)
    assert result.returncode == 0, result.stderr
    (path,) = (directory / "reports").glob("position_sizer_*.json")
    markdown = path.with_suffix(".md")
    assert str(path.relative_to(directory)) in result.stdout
    assert str(markdown.relative_to(directory)) in result.stdout
    payload = json.loads(path.read_text(encoding="utf-8"))
    VALIDATOR.validate(payload)
    assert f"**Mode:** {payload['mode']}" in markdown.read_text(encoding="utf-8")
    return payload


def test_documented_commands_produce_paired_reports(tmp_path):
    Draft202012Validator.check_schema(SCHEMA)
    example = json.loads(INSTRUCTIONS.split("```json\n")[1].split("```")[0])
    cases = set()
    # Parse only the example arguments. Never execute a shell or a path from the document.
    for i, line in enumerate(INSTRUCTIONS.replace("\\\n", " ").splitlines()):
        if not line.startswith("python3 "):
            continue
        python, script, *args = shlex.split(line)
        assert (python, script) == ("python3", "skills/position-sizer/scripts/position_sizer.py")
        assert args[-2:] == ["--output-dir", "reports/"]
        directory = tmp_path / str(i)
        directory.mkdir()
        data = report(directory, args)
        method = next(k for k, v in data["calculations"].items() if v is not None)
        if "--max-sector-pct" in args:
            cases.add("sector cap")
            assert data["binding_constraint"] == "max_sector_pct"
            assert data["final_recommended_shares"] == 51
        elif "--fractional" in args:
            cases.add("fractional")
            assert data["final_recommended_shares"] == 1.5384
        elif method == "fixed_fractional":
            cases.add("fixed")
            assert data == example
        elif method == "atr_based":
            cases.add("ATR")
            assert data["parameters"]["stop_price"] == 148.60
        elif data["mode"] == "budget":
            cases.add("Kelly budget")
            assert data["recommended_risk_budget"] == 18500
            assert not VALIDATOR.is_valid({**data, "final_recommended_shares": 0})
        else:
            cases.add("Kelly shares")
            assert data["final_recommended_shares"] == 2846
    assert cases == {"fixed", "fractional", "sector cap", "ATR", "Kelly budget", "Kelly shares"}


def test_kelly_without_stop_never_reports_zero_risk(tmp_path):
    args = "--account-size 100000 --entry 1 --win-rate 0.50000999999999999 --avg-win 1 --avg-loss 1"
    data = report(tmp_path, args.split())
    assert data["exact_input_decimals"] == {"win_rate": "0.50000999999999999"}
    assert data["final_risk_pct"] is None and data["final_risk_dollars"] is None
    assert not VALIDATOR.is_valid({**data, "final_risk_pct": 0, "final_risk_dollars": 0})
    del data["risk_note"]
    assert not VALIDATOR.is_valid(data)


@pytest.mark.parametrize(
    "args,code",
    [
        ("--entry 155 --stop 148.50", 2),
        ("--entry 155 --stop 155 --risk-pct 1", 1),
    ],
)
def test_cli_errors_do_not_create_reports(tmp_path, args, code):
    result = run_cli(tmp_path, ["--account-size", "100000", *args.split()])
    assert result.returncode == code
    assert result.stderr and not result.stdout
    assert not list(tmp_path.iterdir())
