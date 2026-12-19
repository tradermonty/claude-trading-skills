"""Exercise both published paper-trading guides using only fictional local state."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("lang", "other"), [("en", "ja"), ("ja", "en")])
def test_beginner_path_links_to_practice_and_vcp_drill(lang, other):
    docs = ROOT / "docs" / lang
    chooser = (docs / "find-your-workflow.md").read_text(encoding="utf-8")
    assert f"/{lang}/paper-trading/" in chooser.split("## ", 1)[0]
    page = (docs / "paper-trading.md").read_text(encoding="utf-8")
    metadata = yaml.safe_load(page.split("---", 2)[1])
    assert metadata["permalink"] == f"/{lang}/paper-trading/"
    assert metadata["lang_peer"] == f"/{other}/paper-trading/"
    trainer = "stockbee-setup-fluency-trainer"
    assert f"/{lang}/skills/{trainer}/" in page
    instructions = (docs / "skills" / f"{trainer}.md").read_text(encoding="utf-8")
    for stage in ("capture", "replay", "reveal"):
        assert stage in page and f"decision_replay.py {stage}" in instructions


@pytest.mark.skipif(not Path("/bin/bash").exists(), reason="Guide requires a POSIX shell")
@pytest.mark.parametrize("lang", ["en", "ja"])
def test_paper_trade_records_and_reviews_the_simulated_loss(tmp_path, lang):
    page = (ROOT / "docs" / lang / "paper-trading.md").read_text(encoding="utf-8")
    steps = re.findall(r"^```bash\n(.*?)\n```$", page, re.M | re.S)
    assert len(steps) == 3
    # No inherited credentials, caller's checkout override or existing journal.
    skill = Path("skills/trader-memory-core")
    shutil.copytree(
        ROOT / skill, tmp_path / skill, ignore=shutil.ignore_patterns("tests", "__pycache__")
    )
    scratch = tmp_path / "practice runs"
    scratch.mkdir()
    run = subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-eu", "-o", "pipefail", "-c", "\n".join(steps)],
        cwd=tmp_path,
        env={
            "HOME": str(tmp_path),
            "TMPDIR": str(scratch),
            "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
            "PYTHONUTF8": "1",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert not (tmp_path / "state").exists()
    practice = Path(run.stdout.splitlines()[0])
    assert practice.parent.samefile(scratch), run.stdout + run.stderr
    (file,) = (practice / "theses").glob("*.yaml")
    thesis = yaml.safe_load(file.read_text(encoding="utf-8"))
    assert thesis["ticker"] == "ZZPAP"
    assert [item["status"] for item in thesis["status_history"]] == [
        "IDEA",
        "ENTRY_READY",
        "ACTIVE",
        "CLOSED",
    ]
    assert thesis["exit"]["stop_loss"] == thesis["exit"]["actual_price"] == 98
    assert thesis["exit"]["exit_reason"] == "stop_hit"
    assert thesis["outcome"]["pnl_dollars"] == -2
    assert thesis["outcome"]["mae_pct"] is thesis["outcome"]["mfe_pct"] is None
    report = file.parents[1] / "journal" / f"pm_{file.stem}.md"
    lesson = thesis["outcome"]["lessons_learned"]
    assert lesson and lesson in report.read_text(encoding="utf-8")
    assert lesson in run.stdout and "| P&L ($) | -2.0 |" in run.stdout
