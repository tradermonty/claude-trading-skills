from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
EXPECTED_REFERENCES = (
    "references/headline_event_patterns.md",
    "references/sector_sensitivity_matrix.md",
    "references/scenario_playbooks.md",
)


def _skill_text() -> str:
    return SKILL_MD.read_text(encoding="utf-8")


def _frontmatter() -> dict:
    text = _skill_text()
    assert text.startswith("---\n")
    _prefix, raw_yaml, _body = text.split("---", 2)
    metadata = yaml.safe_load(raw_yaml)
    assert isinstance(metadata, dict)
    return metadata


def test_frontmatter_identifies_scenario_analyzer_skill() -> None:
    metadata = _frontmatter()

    assert metadata["name"] == "scenario-analyzer"
    assert "18-month scenarios" in metadata["description"]
    assert "strategy-reviewer" in metadata["description"]


def test_required_references_are_present_and_named() -> None:
    text = _skill_text()

    for rel_path in EXPECTED_REFERENCES:
        assert (SKILL_DIR / rel_path).is_file()
        assert rel_path in text


def test_orchestration_contract_keeps_primary_and_review_agents() -> None:
    text = _skill_text()

    assert 'subagent_type: "scenario-analyst"' in text
    assert 'subagent_type: "strategy-reviewer"' in text
    assert "probabilities sum to 100%" in text
    assert "reports/scenario_analysis_<topic>_YYYYMMDD.md" in text
    assert "1st/2nd/3rd-order impacts" in text


def test_declared_outputs_match_the_markdown_report() -> None:
    """Both ticker lists and the second opinion live inside one report."""
    root = SKILL_DIR.parents[1]
    catalog = yaml.safe_load((root / "skills-index.yaml").read_text(encoding="utf-8"))
    entry = next(item for item in catalog["skills"] if item["id"] == SKILL_DIR.name)
    assert entry["inputs"] == ["news_headline"]
    assert set(entry["outputs"]) == {"scenario_report", "stock_picks"}
    assert entry["knowledge_only"] is True
    template = _skill_text().split("```markdown\n", 1)[1].split("```", 1)[0]
    for header in (
        "Related News Articles",
        "Base Case",
        "Bull Case",
        "Bear Case",
        "Stocks Expected to Benefit",
        "Stocks Expected to Be Hurt",
        "Second Opinion / Review",
        "Monitoring Points",
    ):
        assert header in template
    assert "URL" in template and "UTC" in template


def test_only_the_orchestrator_saves_after_review() -> None:
    root = SKILL_DIR.parents[1]
    text = _skill_text()
    command = (root / "commands/scenario-analyzer.md").read_text(encoding="utf-8")
    assert "skills/scenario-analyzer/SKILL.md" in command
    steps = []
    for agent in ("scenario-analyst", "strategy-reviewer"):
        source = (root / f"agents/{agent}.md").read_text(encoding="utf-8")
        assert yaml.safe_load(source.split("---", 2)[1])["name"] == agent
        assert "reports/scenario_analysis_" not in source
        steps.append(text.index(f'subagent_type: "{agent}"'))
    assert steps[0] < steps[1] < text.index("Step 3.3: Save the Report")
    assert "Only the orchestrator writes" in text


def test_missing_evidence_and_failed_steps_stop_publication() -> None:
    text = _skill_text()
    gates = text.split("### Stop conditions", 1)[1].split("\n## ", 1)[0]
    assert "do not save a report" in gates
    for condition in (
        "blank headline",
        "WebSearch",
        "source URL",
        "scenario-analyst",
        "strategy-reviewer",
        "100%",
        "existing file",
        "write fails",
    ):
        assert condition in gates
    assert "never invent" in gates.lower()
    assert "research only" in text.lower()
