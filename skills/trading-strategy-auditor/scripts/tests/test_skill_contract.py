"""Skill layout, registration and committed-example contracts."""

import json
import re
import shutil
import sys
from pathlib import Path

import audit
import build_examples
import pytest

SKILL = Path(__file__).resolve().parents[2]
REPO = SKILL.parents[1]
EXAMPLES = SKILL / "assets" / "examples"
EXAMPLE_NAMES = (
    "quick-review",
    "standard-hold",
    "stopping-rule-archive",
    "illustrative-timing-hold",
    "standard-positive",
)


def test_layout_files_exist():
    for rel in (
        "SKILL.md",
        "requirements.txt",
        "assets/manifest-template.json",
        "references/manifest-schema.md",
        "references/daily-series-schema.md",
        "references/audit-checklist.md",
        "references/upstream-adapters.md",
        "references/evidence-import-schemas.md",
        "references/report-schema.md",
        "references/quick-review.md",
        "scripts/audit.py",
    ):
        assert (SKILL / rel).is_file(), rel


def test_requirements_is_stdlib_marker():
    assert (SKILL / "requirements.txt").read_text().startswith("# stdlib-only")


def test_skill_md_frontmatter():
    text = (SKILL / "SKILL.md").read_text()
    match = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", text)
    assert match and match.group(1) == "trading-strategy-auditor"
    assert "never authorizes live trading" in match.group(2)


def test_skill_md_states_limits_plainly():
    text = (SKILL / "SKILL.md").read_text()
    assert "Most real runs end `INSUFFICIENT_EVIDENCE` or `HOLD`" in text
    assert "paper observation only" in text and "never trading authorization" in text
    assert "not implemented in auditor" not in text
    assert "strategy-research-pipeline" in text


def test_auditor_is_limited_to_offline_shadow_workflow():
    pipeline = (REPO / "workflows" / "strategy-research-pipeline.yaml").read_text()
    assert "trading-strategy-auditor" not in pipeline
    linked = {
        path.stem
        for path in (REPO / "workflows").glob("*.yaml")
        if "trading-strategy-auditor" in path.read_text()
    }
    assert linked == {"research-shadow-monitoring"}
    shadow = (REPO / "workflows" / "research-shadow-monitoring.yaml").read_text()
    assert "api_profile: no-api-basic" in shadow and "No result authorizes trading." in shadow


def test_skills_index_entry():
    yaml = pytest.importorskip("yaml")
    index = yaml.safe_load((REPO / "skills-index.yaml").read_text())
    entry = next(s for s in index["skills"] if s["id"] == "trading-strategy-auditor")
    assert entry["status"] == "beta"
    assert entry["category"] == "strategy-research"
    assert entry["operational_role"]["type"] == "workflow_step"
    assert entry["timeframe"] == "research"
    assert "verification" not in entry
    assert entry["workflows"] == ["research-shadow-monitoring"]
    csv = next(i for i in entry["integrations"] if i["id"] == "csv_input")
    assert csv["requirement"] == "required"


def test_template_manifest_is_valid_json_with_schema():
    data = json.loads((SKILL / "assets" / "manifest-template.json").read_text())
    assert data["schema"] == "trading_strategy_audit_manifest" and data["schema_version"] == "1.0"


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_examples_regenerate_byte_identical(name, tmp_path):
    src = EXAMPLES / name
    work = tmp_path / name
    shutil.copytree(src, work, ignore=shutil.ignore_patterns("expected"))
    code = audit.main(
        ["--manifest", str(work / "manifest.json"), "--output-dir", str(tmp_path / "out")]
    )
    assert code == 0
    produced = next((tmp_path / "out").glob("trading_strategy_audit_*"))
    for fname in ("audit.json", "audit.md", "audit.html"):
        assert (produced / fname).read_bytes() == (src / "expected" / fname).read_bytes(), fname


def test_example_inputs_are_deterministic(tmp_path):
    build_examples.main(tmp_path)
    for name in EXAMPLE_NAMES:
        for path in sorted((EXAMPLES / name).rglob("*")):
            if path.is_file():
                rel = path.relative_to(EXAMPLES)
                assert (tmp_path / rel).read_bytes() == path.read_bytes(), str(rel)


def test_example_dispositions():
    expect = {
        "quick-review": "INSUFFICIENT_EVIDENCE",
        "standard-hold": "HOLD",
        "stopping-rule-archive": "ARCHIVE",
        "illustrative-timing-hold": "HOLD",
        "standard-positive": "SHADOW_REVIEW_CANDIDATE",
    }
    for name, want in expect.items():
        data = json.loads((EXAMPLES / name / "expected" / "audit.json").read_text())
        assert data["disposition"] == want and data["trade_authorization"] == "NOT_AUTHORIZED"


def test_examples_not_under_reports_and_leak_nothing_private():
    assert "reports" not in EXAMPLES.relative_to(REPO).parts
    for path in EXAMPLES.rglob("*"):
        if not path.is_file() or path.suffix == ".png":
            continue
        text = path.read_text(encoding="utf-8")
        assert "/Users/" not in text and "/home/" not in text, path
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text), path
        if path.suffix in (".md", ".html"):
            scrubbed = re.sub(r"\b[0-9a-f]{12}\b", "", text)  # 12-character hash prefixes
            assert not re.search(r"(?<![0-9])\d{9,}(?![0-9])", scrubbed), path


def test_python_version_floor_for_scripts():
    assert sys.version_info >= (3, 9)
