"""Skill layout, registration and example regeneration.

Acceptance mapping (issue checkbox 6, PR 1):

| Checkbox item | Test |
|---|---|
| English skill instructions, references, synthetic fixtures | test_layout_files_exist, test_skill_md_frontmatter |
| synthetic fixtures regenerate byte-identically | test_examples_regenerate_byte_identical, test_example_analysis_matches_expected |
| research-only beta under strategy-research | test_skills_index_entry |
| offline CLI with the documented subcommands | test_cli_help_lists_subcommands |
| the auditor export ships; the journal export is still a follow-up | test_cli_help_lists_subcommands, test_docs_state_the_journal_export_comes_later |
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess  # nosec B404 - test only; runs this skill's own CLI
import sys
from pathlib import Path

import build_examples
import portfolio_analyzer as CLI
import pytest

SKILL = Path(__file__).resolve().parents[2]
ROOT = SKILL.parents[1]
EXAMPLE = SKILL / "assets" / "examples" / "issue-60-30-10"
REFERENCES = (
    "manifest-schema.md",
    "series-and-alignment.md",
    "portfolio-math.md",
    "analysis-metrics.md",
    "report-schema.md",
)


def test_layout_files_exist():
    for rel in (
        "SKILL.md",
        "requirements.txt",
        "assets/manifest-template.json",
        "scripts/portfolio_analyzer.py",
    ):
        assert (SKILL / rel).is_file(), rel
    for name in REFERENCES:
        assert (SKILL / "references" / name).is_file(), name
    assert (EXAMPLE / "manifest.json").is_file()


def test_skill_md_frontmatter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\nname: ([a-z0-9-]+)\ndescription: (.+?)\n---\n", text, re.S)
    assert match and match.group(1) == "strategy-portfolio-analyzer"
    assert "research-only" in text.lower() or "research only" in text.lower()


def test_manifest_template_is_a_versioned_manifest():
    tpl = json.loads((SKILL / "assets" / "manifest-template.json").read_text(encoding="utf-8"))
    assert (
        tpl["schema"] == "strategy_portfolio_analysis_manifest" and tpl["schema_version"] == "1.0"
    )
    for key in ("strategies", "scenarios", "calendar", "rebalance", "costs", "cash"):
        assert key in tpl


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_examples_regenerate_byte_identical(tmp_path):
    build_examples.build(tmp_path / "example", tmp_path / "scratch")
    built = {
        p.relative_to(tmp_path / "example"): digest(p)
        for p in sorted((tmp_path / "example").rglob("*"))
        if p.is_file()
    }
    committed = {
        p.relative_to(EXAMPLE): digest(p) for p in sorted(EXAMPLE.rglob("*")) if p.is_file()
    }
    assert built == committed


def test_example_analysis_matches_expected(tmp_path):
    out = tmp_path / "out"
    assert (
        CLI.main(
            ["analyze", "--manifest", str(EXAMPLE / "manifest.json"), "--output-dir", str(out)]
        )
        == 0
    )
    folder = next(out.iterdir())
    listed = json.loads((EXAMPLE / "expected" / "files.json").read_text(encoding="utf-8"))
    produced = {
        str(p.relative_to(folder)): digest(p) for p in sorted(folder.rglob("*")) if p.is_file()
    }
    assert produced == listed


def test_example_shows_the_issue_numbers():
    report = json.loads((EXAMPLE / "expected" / "analysis.json").read_text(encoding="utf-8"))
    rows = {s["id"]: s for s in report["scenarios"]}
    assert rows["base"]["weights"]["equity"] == 0.6 and rows["funded"]["weights"]["cand"] == 0.1
    assert rows["alt-cash-funded"]["weights"]["cash"] == pytest.approx(0.2)
    assert report["redundancy"]["holdings"]["overlap_matrix"]["equity"]["cand"] == pytest.approx(
        0.6
    )
    assert report["redundancy"]["holdings"]["overlap_matrix"]["equity"]["div"] == "unknown"
    assert rows["trim-div"]["diagnostic"] is True


def registry():
    index = ROOT / "skills-index.yaml"
    if not index.is_file():
        pytest.skip("skills-index.yaml is not present next to this copy of the skill")
    return index.read_text(encoding="utf-8")


def test_skills_index_entry():
    text = registry()
    match = re.search(r"- id: strategy-portfolio-analyzer\n(.*?)(?=\n- id: )", text, re.S)
    assert match, "skills-index.yaml needs a strategy-portfolio-analyzer entry"
    block = match.group(1)
    assert "category: strategy-research" in block
    assert "status: beta" in block
    assert "type: research_only" in block
    assert "verification" not in block


def test_cli_help_lists_subcommands():
    proc = subprocess.run(  # nosec B603 - fixed argv built from sys.executable and local paths
        [sys.executable, str(SKILL / "scripts" / "portfolio_analyzer.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "usage:" in proc.stdout and "analyze" in proc.stdout and "validate" in proc.stdout
    assert "export-auditor" in proc.stdout and "export-journal" not in proc.stdout


def test_docs_state_the_journal_export_comes_later():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "follow-up" in text and "export-auditor" in text
    assert "journal" in text.lower()
    assert "recommended allocation" not in text.lower()
