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


# Use the same skill ID to resolve the CLI under test and check the #507 inventory.
def personal_cli(skill_id):
    def register(test):
        test.skill_id = skill_id
        return test

    return register


@pytest.fixture
def skill(request):
    return Path(request.function.skill_id)


def child(tmp_path, script, args=(), attempted=False, *, with_dependencies=False):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR"}
    }
    env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), LOCALAPPDATA=str(home))
    env["PYTHONIOENCODING"] = "utf-8"
    marker, startup = tmp_path / "network-attempt", tmp_path / "guard-ready"
    # Keep -S and opt in to installed packages only for CLIs that need them.
    deps = str(Path(yaml.__file__).resolve().parents[1]) if with_dependencies else ""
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
        encoding="utf-8",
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


def run_report(tmp_path, script, args, *, with_dependencies=False):
    output = tmp_path / "reports"
    result = child(
        tmp_path,
        ROOT / "skills" / script,
        [*args, "--output-dir", str(output)],
        with_dependencies=with_dependencies,
    )
    assert result.returncode == 0, result.stderr
    (report,) = output.glob("*.json")
    return json.loads(report.read_text(encoding="utf-8"))


@personal_cli("portfolio-manager")
def test_portfolio_offline_long_short(tmp_path, skill):
    source = tmp_path / "positions.csv"
    source.write_text(
        "symbol,asset_type,quantity,direction,price,currency\n"
        "FICTA,equity,3,LONG,20,USD\nFICTB,equity,1,SHORT,25,USD\n",
        encoding="utf-8",
    )
    report = run_report(
        tmp_path,
        skill / "scripts/review_csv.py",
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


@personal_cli("trade-performance-coach")
def test_coach_offline_rule_violation(tmp_path, skill):
    scripts = skill / "scripts"
    source = tmp_path / "trade.json"
    shutil.copyfile(
        ROOT / "skills" / scripts / "tests/fixtures/single_trade_rule_violation_loss.json", source
    )
    report = run_report(tmp_path, scripts / "review_trade_performance.py", ["--input", str(source)])
    assert report["overall_verdict"] == "COOL_DOWN"
    assert {"stop_moved", "size_creep"} <= {t["tag"] for t in report["behavioral_pattern_tags"]}


@personal_cli("drawdown-circuit-breaker")
def test_drawdown_offline_partial_close(tmp_path, skill):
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
        skill / "scripts/check_circuit_breaker.py",
        [
            "--state-dir",
            str(state),
            "--account-size",
            "100000",
            "--as-of",
            "2026-07-02T12:00:00-04:00",
        ],
        with_dependencies=True,
    )
    assert report["metrics"]["realized_pnl_today"] == -1999.99
    assert report["recommendation"] == "TRADING_ALLOWED"


@personal_cli("trader-memory-core")
def test_memory_manual_ingest_persists_idea(tmp_path, skill):
    state = tmp_path / "theses"
    source = tmp_path / "idea.json"
    idea = {
        "ticker": "FICTA",
        "thesis_type": "growth_momentum",
        "thesis_statement": "Fictional earnings breakout",
        "entry_date": "2026-07-02",
        "entry_price": 100,
        "stop_price": 95,
    }
    source.write_text(json.dumps(idea), encoding="utf-8")
    # Use the ingest CLI directly so no launcher can re-exec outside the socket guard.
    result = child(
        tmp_path,
        ROOT / "skills" / skill / "scripts/thesis_ingest.py",
        ["--source", "manual", "--input", str(source), "--state-dir", str(state)],
        with_dependencies=True,
    )
    assert result.returncode == 0, result.stderr
    (path,) = state.glob("th_*.yaml")
    thesis = yaml.safe_load(path.read_text(encoding="utf-8"))
    index = json.loads((state / "_index.json").read_text(encoding="utf-8"))
    assert thesis["status"] == index["theses"][path.stem]["status"] == "IDEA"
    assert thesis["ticker"] == "FICTA"
    assert thesis["exit"]["stop_loss"] == 95


@personal_cli("pre-trade-discipline-gate")
def test_gate_journals_over_budget_order(tmp_path, skill):
    source, journal = tmp_path / "answers.json", tmp_path / "journal"
    candidate = {
        "symbol": "FICTA",
        "order_intent": "MANUAL_ORDER",
        "entry_in_written_plan": True,
        "stop_predefined": True,
        "size_within_plan": True,
        "planned_risk_dollars": 100,
        "actual_risk_dollars": 101,
    }
    source.write_text(json.dumps({"candidates": [candidate]}), encoding="utf-8")
    report = run_report(
        tmp_path,
        skill / "scripts/check_pre_trade_discipline.py",
        ["--answers-file", str(source), "--journal-dir", str(journal), "--as-of", "2026-07-02"],
        with_dependencies=True,
    )
    assert report["overall_decision"] == "NO_GO"
    assert "actual risk 101 exceeds planned risk 100" in report["candidate_results"][0]["reasons"]
    (entry,) = journal.glob("*.jsonl")
    assert json.loads(entry.read_text(encoding="utf-8")) == report


@personal_cli("weekly-performance-digest")
def test_weekly_digest_separates_open_trims_from_closed_pnl(tmp_path, skill):
    state = tmp_path / "theses"
    state.mkdir()
    for ticker, status, realized in [("FICTA", "CLOSED", 10), ("FICTB", "PARTIALLY_CLOSED", 5)]:
        thesis = {
            "thesis_id": f"th_{ticker.lower()}_gm_20260701_0001",
            "ticker": ticker,
            "status": status,
            "position": {"shares": 10},
            "status_history": [
                {"status": "PARTIALLY_CLOSED", "at": "2026-07-01", "realized_pnl": realized}
            ],
        }
        if status == "CLOSED":
            thesis["exit"] = {"actual_date": "2026-07-02"}
            thesis["outcome"] = {"pnl_dollars": 25}
        (state / f"{thesis['thesis_id']}.yaml").write_text(yaml.safe_dump(thesis), encoding="utf-8")
    digest = run_report(
        tmp_path,
        skill / "scripts/generate_weekly_digest.py",
        ["--state-dir", str(state), "--from-date", "2026-06-29", "--to-date", "2026-07-05"],
        with_dependencies=True,
    )
    assert digest["summary"]["total_trades"] == 1
    assert digest["summary"]["total_realized_pnl"] == 25
    assert digest["partial_trims"]["count"] == 1
    assert digest["partial_trims"]["total_realized_pnl"] == 5


@personal_cli("trade-hypothesis-ideator")
def test_ideator_extracts_fictional_journal_evidence(tmp_path, skill):
    source = tmp_path / "input.json"
    shutil.copyfile(ROOT / "skills" / skill / "examples/example_input.json", source)
    report = run_report(
        tmp_path,
        skill / "scripts/run_hypothesis_ideator.py",
        ["--input", str(source)],
        with_dependencies=True,
    )
    evidence = report["evidence_summary"]
    assert "gap_pct" in evidence["available_features"]
    rejected = "[rejected] Tried adding tick-level imbalance proxy; not robust across brokers."
    assert rejected in evidence["rejected_directions"]
    assert rejected in report["prompt_ready_text"]


@personal_cli("trade-hypothesis-ideator")
def test_ideator_recomputes_priority_from_fictional_card(tmp_path, skill):
    examples = ROOT / "skills" / skill / "examples"
    sample = json.loads((examples / "example_output.json").read_text(encoding="utf-8"))
    (card,) = sample["hypotheses"]
    card["priority_score"] = 1
    source = tmp_path / "raw.json"
    source.write_text(json.dumps({"hypotheses": [card]}), encoding="utf-8")
    report = run_report(
        tmp_path,
        skill / "scripts/run_hypothesis_ideator.py",
        ["--input", str(examples / "example_input.json"), "--hypotheses", str(source)],
        with_dependencies=True,
    )
    (ranked,) = report["hypotheses"]
    assert ranked["hypothesis_id"] == "H-001"
    assert ranked["priority_score"] == 4.65
    markdown = (tmp_path / "reports/hypothesis_report.md").read_text(encoding="utf-8")
    assert ranked["title"] in markdown


@personal_cli("signal-postmortem")
def test_postmortem_classifies_manual_short_exit(tmp_path, skill):
    source = tmp_path / "signals.json"
    signal = {
        "signal_id": "sig_ficta",
        "source_skill": "edge-signal-aggregator",
        "signal_date": "2026-06-30",
        "ticker": "FICTA",
        "predicted_direction": "SHORT",
        "entry_price": 100,
    }
    source.write_text(json.dumps([signal]), encoding="utf-8")
    output = tmp_path / "reports"
    result = child(
        tmp_path,
        ROOT / "skills" / skill / "scripts/postmortem_recorder.py",
        [
            "--signals-file",
            str(source),
            "--signal-id",
            signal["signal_id"],
            "--exit-price",
            "95",
            "--exit-date",
            "2026-07-02",
            "--output-dir",
            str(output),
        ],
    )
    assert result.returncode == 0, result.stderr
    path = output / "postmortems/pm_sig_ficta.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["return_basis"] == "actual_exit"
    assert record["realized_returns"] == {"actual": -0.05}
    assert record["outcome_category"] == "TRUE_POSITIVE"
