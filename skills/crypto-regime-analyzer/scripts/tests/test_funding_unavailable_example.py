"""Run the published missing-funding example through the real offline CLI."""

import json
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]


def test_funding_unavailable_example(tmp_path):
    snapshot = tmp_path / "snapshot.json"
    generator = SKILL / "assets/examples/funding_unavailable.py"
    example = (SKILL / "references/funding_unavailable_example.md").read_text(encoding="utf-8")
    assert "skills/crypto-regime-analyzer/assets/examples/funding_unavailable.py" in example
    assert "skills/crypto-regime-analyzer/scripts/crypto_regime_analyzer.py" in example
    with snapshot.open("wb") as output:
        subprocess.run([sys.executable, str(generator)], stdout=output, check=True, cwd=tmp_path)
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
    assert (tmp_path / "crypto_regime.md").is_file()
