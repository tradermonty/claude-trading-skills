"""Run both published missing-funding examples through the real offline CLI."""

import json
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]


def _run_example(snapshot, tmp_path, case, asset):
    """Check the published comparison against the CLI without executing Markdown."""
    example = (SKILL / "references/funding_unavailable_example.md").read_text(encoding="utf-8")
    assert f"skills/crypto-regime-analyzer/assets/examples/{asset.name}" in example
    assert "skills/crypto-regime-analyzer/scripts/crypto_regime_analyzer.py" in example
    original = snapshot.read_bytes()
    assert json.loads(original)["funding"] == {}
    subprocess.run(
        [
            sys.executable,
            str(SKILL / "scripts/crypto_regime_analyzer.py"),
            "--input-json",
            str(snapshot),
            "--output-dir",
            str(tmp_path),
        ],
        check=True,
        cwd=tmp_path,
    )
    report = json.loads((tmp_path / "crypto_regime.json").read_text(encoding="utf-8"))
    assert report["components"]["funding"]["data_available"] is False
    composite = report["composite"]
    assert snapshot.read_bytes() == original
    assert composite["components_total"] == 6
    assert len(report["components"]) == 6

    # An absent funding key alone cannot distinguish these two outcomes.
    rows = [line for line in example.splitlines() if line.startswith(f"| {case}.")]
    assert len(rows) == 1
    cells = [cell.strip().strip("`") for cell in rows[0].strip("|").split("|")]
    assert cells[1:3] == [
        f"{composite['components_available']}/{composite['components_total']}",
        f"{composite['available_weight']:.0%}",
    ]
    assert cells[-2:] == [json.dumps(composite["score"]), composite["zone"]]
    markdown = (tmp_path / "crypto_regime.md").read_text(encoding="utf-8")
    return report, markdown


def test_funding_unavailable_example(tmp_path):
    snapshot = tmp_path / "snapshot.json"
    generator = SKILL / "assets/examples/funding_unavailable.py"
    with snapshot.open("wb") as output:
        subprocess.run([sys.executable, str(generator)], stdout=output, check=True, cwd=tmp_path)

    report, markdown = _run_example(snapshot, tmp_path, "A", generator)
    composite = report["composite"]
    missing = {key for key, value in report["components"].items() if not value["data_available"]}
    assert missing == {"funding"}
    assert composite["components_available"] == 5
    assert composite["available_weight"] == 0.85
    assert composite["effective_weights"] == {
        "btc_trend": 0.2941,
        "alt_breadth": 0.2353,
        "dominance": 0.1765,
        "drawdown_vol": 0.1765,
        "momentum_thrust": 0.1176,
    }
    assert composite["score"] == 93.2
    assert composite["zone"] == "RISK_ON"
    assert "93.2 / 100 — RISK_ON" in markdown


def test_insufficient_coverage_example(tmp_path):
    fixture = SKILL / "assets/examples/insufficient_coverage.json"
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_bytes(fixture.read_bytes())
    data = json.loads(snapshot.read_bytes())
    assert data["series"] == {"BTC": [45000.0, 45210.5]}
    assert data["dominance_series"] == []

    report, markdown = _run_example(snapshot, tmp_path, "B", fixture)
    assert all(c["data_available"] is False for c in report["components"].values())
    composite = report["composite"]
    assert composite["components_available"] == 0
    assert composite["available_weight"] == 0
    assert composite["effective_weights"] == {}
    assert composite["score"] is None
    assert composite["zone"] == "UNKNOWN"
    assert "Zone: UNKNOWN" in markdown
    assert "0/6 components, 0% model weight" in markdown
