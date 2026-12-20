"""#507: real personal-skill CLI outputs on public fictional contracts only."""

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "examples/kanchi-personal-smoke"
CONTRACT = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
BOOTSTRAP = """
from pathlib import Path
import runpy
import sys
attempt, started, script = map(Path, sys.argv[1:4])
def guard(event, args):
    if event.startswith("socket."):
        attempt.write_text("blocked", encoding="utf-8")
        raise RuntimeError("Socket operation blocked by synthetic smoke")
sys.addaudithook(guard)
started.write_text("ready", encoding="utf-8")
if str(script) == "probe":
    import socket
    try:
        socket.create_connection(("127.0.0.1", 9))
    except RuntimeError:
        pass
else:
    sys.path.insert(0, str(script.parent))
    if sys.argv[4]:
        sys.path.append(sys.argv[4])
    sys.argv = [str(script), *sys.argv[5:]]
    runpy.run_path(str(script), run_name="__main__")
"""


def child(tmp_path, script, args=(), attempted=False, *, with_yaml=False):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR"}
    }
    env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), LOCALAPPDATA=str(home))
    marker, startup = tmp_path / "network-attempt", tmp_path / "guard-ready"
    # Keep -S and expose installed dependencies only for the YAML ledger reader.
    deps = str(Path(yaml.__file__).resolve().parents[1]) if with_yaml else ""
    result = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            BOOTSTRAP,
            str(marker),
            str(startup),
            str(script),
            deps,
            *args,
        ],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert startup.read_text(encoding="utf-8") == "ready"
    assert marker.exists() is attempted
    return result


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["skill"])
def test_kanchi_public_fictional_cli_contract(case, tmp_path):
    source = FIXTURES / case["input"]
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path / "reports"
    args = ["--input", str(source), "--output-dir", str(output), *case.get("args", [])]
    result = child(tmp_path, ROOT / case["script"], args)
    assert result.returncode == 0, result.stderr
    for name in case["outputs"].values():
        assert (output / name).stat().st_size > 0
    markdown = (output / case["outputs"]["md"]).read_text(encoding="utf-8")
    assert CONTRACT["as_of"] in markdown
    if "json" in case["outputs"]:
        report = json.loads((output / case["outputs"]["json"]).read_text(encoding="utf-8"))
        assert report["as_of"] == CONTRACT["as_of"]
        assert {r["ticker"]: r["status"] for r in report["results"]} == case["expected"]
        assert any(
            f["trigger"] == case["required_trigger"] and f["status"] == "REVIEW"
            for r in report["results"]
            for f in r["findings"]
        )
    else:
        with (output / case["outputs"]["csv"]).open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert {r["ticker"]: r["classification"] for r in rows} == case["expected"]
    for ticker, verdict in case["expected"].items():
        assert ticker in markdown and verdict in markdown
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original


def test_socket_guard_records_a_swallowed_attempt(tmp_path):
    assert child(tmp_path, "probe", attempted=True).returncode == 0


def run_report(tmp_path, script, args, *, with_yaml=False):
    output = tmp_path / "reports"
    result = child(
        tmp_path,
        ROOT / "skills" / script,
        [*args, "--output-dir", str(output)],
        with_yaml=with_yaml,
    )
    assert result.returncode == 0, result.stderr
    (report,) = output.glob("*.json")
    return json.loads(report.read_text(encoding="utf-8"))


def test_portfolio_offline_long_short(tmp_path):
    source = tmp_path / "positions.csv"
    source.write_text(
        "symbol,asset_type,quantity,direction,price,currency\n"
        "FICTA,equity,3,LONG,20,USD\nFICTB,equity,1,SHORT,25,USD\n",
        encoding="utf-8",
    )
    report = run_report(
        tmp_path,
        "portfolio-manager/scripts/review_csv.py",
        [
            "--input",
            str(source),
            "--as-of",
            "2026-07-02T16:00:00Z",
        ],
    )
    assert report["gross_holdings_value"] == "85"
    assert report["net_holdings_value"] == "35"
    assert report["provenance"]["source"] == "local_csv"


def test_coach_offline_rule_violation(tmp_path):
    scripts = Path("trade-performance-coach/scripts")
    source = tmp_path / "trade.json"
    shutil.copyfile(
        ROOT / "skills" / scripts / "tests/fixtures/single_trade_rule_violation_loss.json", source
    )
    report = run_report(tmp_path, scripts / "review_trade_performance.py", ["--input", str(source)])
    assert report["overall_verdict"] == "COOL_DOWN"
    assert {"stop_moved", "size_creep"} <= {t["tag"] for t in report["behavioral_pattern_tags"]}


def test_drawdown_offline_partial_close(tmp_path):
    state = tmp_path / "theses"
    state.mkdir()
    thesis = {
        "thesis_id": "th_ficta_gm_20260702_0001",
        "ticker": "FICTA",
        "status": "PARTIALLY_CLOSED",
        "entry": {"actual_price": 100, "actual_date": "2026-07-02T09:30:00-04:00"},
        "position": {"shares": 100, "shares_remaining": 50, "position_value": 5000},
        "status_history": [
            {
                "status": "PARTIALLY_CLOSED",
                "at": "2026-07-02T11:00:00-04:00",
                "reason": "trim",
                "realized_pnl": -1999.99,
            }
        ],
    }
    (state / f"{thesis['thesis_id']}.yaml").write_text(yaml.safe_dump(thesis), encoding="utf-8")
    report = run_report(
        tmp_path,
        "drawdown-circuit-breaker/scripts/check_circuit_breaker.py",
        [
            "--state-dir",
            str(state),
            "--account-size",
            "100000",
            "--as-of",
            "2026-07-02T12:00:00-04:00",
        ],
        with_yaml=True,
    )
    assert report["metrics"]["realized_pnl_today"] == -1999.99
    assert report["recommendation"] == "TRADING_ALLOWED"
