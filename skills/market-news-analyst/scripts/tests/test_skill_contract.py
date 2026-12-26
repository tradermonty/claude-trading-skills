from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
EXPECTED_REFERENCES = (
    "references/market_event_patterns.md",
    "references/trusted_news_sources.md",
    "references/geopolitical_commodity_correlations.md",
    "references/corporate_news_impact.md",
    "references/impact_assessment_framework.md",
    "references/correlation_causation_assessment.md",
    "references/report_template.md",
    "references/reference_index.md",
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


def test_frontmatter_identifies_market_news_skill() -> None:
    metadata = _frontmatter()

    assert metadata["name"] == "market-news-analyst"
    assert "market-moving news" in metadata["description"]
    assert "past 10 days" in metadata["description"]


def test_reference_knowledge_base_is_present_and_named() -> None:
    text = _skill_text()

    for rel_path in EXPECTED_REFERENCES:
        assert (SKILL_DIR / rel_path).is_file()
        assert rel_path in text


def test_prompt_contract_requires_recency_sources_and_impact_ranking() -> None:
    text = _skill_text()

    assert "past 10 days" in text
    assert "Recommended News Sources" in text
    assert "publication dates" in text
    assert "Impact Magnitude Assessment" in text
    assert "ranked by market impact significance" in text


def test_scoring_matches_worked_examples_and_report() -> None:
    text = _skill_text()
    template = (SKILL_DIR / "references/report_template.md").read_text(encoding="utf-8")
    framework = (SKILL_DIR / "references/impact_assessment_framework.md").read_text(
        encoding="utf-8"
    )

    assert "Impact Score = (Price Impact Score × Breadth Multiplier) × Forward Modifier" in text
    assert "([Price Score] × [Breadth Multiplier]) × [Forward Modifier]" in template
    for percent, factor in [("+50%", "1.5"), ("+25%", "1.25"), ("0%", "1.0"), ("-25%", "0.75")]:
        assert f"{percent} → {factor}" in text
    assert "(10 × 3) × 1.25 = 37.5" in framework
    assert "(10 × 2) × 1.0 = 20" in framework


def test_news_availability_and_workflow_handoff() -> None:
    text = _skill_text()
    assert "WebSearch or WebFetch" in text
    assert "stop before ranking" in text
    assert "unscored" in text
    assert "hot_themes" in text
    assert "catalyst_news_brief" in text
    assert "reports/" in text and "upon user request" in text


def test_ranking_excludes_incomplete_events_in_all_prompts() -> None:
    weekly = SKILL_DIR.parents[1] / "examples/weekly-trade-strategy"
    framework = SKILL_DIR / "references/impact_assessment_framework.md"
    for prompt in (
        SKILL_MD,
        weekly / "skills/market-news-analyst/SKILL.md",
        weekly / ".claude/skills/market-news-analyst/SKILL.md",
    ):
        text = " ".join(prompt.read_text(encoding="utf-8").split())
        instructions = text + (framework.read_text(encoding="utf-8") if prompt == SKILL_MD else "")
        assert "estimated price movements" not in instructions.lower(), prompt
        assert "Measure verified price movements:" in instructions, prompt
        assert "scoring all news items" not in text.lower(), prompt
        step = text.split("### Step 3:", 1)[1].split("### Step 4:", 1)[0]
        assert "Impact Score = (Price Impact Score × Breadth Multiplier) × Forward Modifier" in step
        assert "without verifiable price or breadth data unscored and outside the rankings" in step
        assert "do not estimate it or substitute zero" in step
        ranking = step.split("**Ranking:**", 1)[1]
        assert "Rank only scored events from highest to lowest impact score" in ranking
        assert "return an empty ranking and explain which inputs were missing" in ranking
