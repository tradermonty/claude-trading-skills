"""Offline instruction/resource contracts; these tests do not run trading research."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml

SKILL_DIR = Path(__file__).resolve().parents[2]
EXPECTED_REFERENCES = (
    "references/selection-workflow.md",
    "references/method-cards.md",
    "references/validation-protocol.md",
    "references/worked-examples.md",
    "references/integration.md",
    "references/plan-contract.md",
    "references/sources.md",
    "assets/research-plan-template.json",
)


def _skill_text() -> str:
    return (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")


def _template() -> dict:
    return json.loads(
        (SKILL_DIR / "assets/research-plan-template.json").read_text(encoding="utf-8")
    )


def test_frontmatter_identity_and_trigger_surface() -> None:
    text = _skill_text()
    assert text.startswith("---\n")
    metadata = yaml.safe_load(text.split("---", 2)[1])
    assert metadata["name"] == SKILL_DIR.name == "quant-method-selector"
    description = metadata["description"].lower()
    for term in ("statistical", "machine learning", "feature", "backtest"):
        assert term in description


def test_required_resources_are_explicit_and_resolve_inside_skill() -> None:
    text = _skill_text()
    for rel in EXPECTED_REFERENCES:
        assert rel in text, f"Required resource is not explicitly linked: {rel}"
        assert (SKILL_DIR / rel).is_file(), f"Missing required resource: {rel}"
    for doc in [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]:
        for target in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            if urlsplit(target).scheme or target.startswith("#"):
                continue
            resolved = (doc.parent / target.split("#", 1)[0]).resolve()
            assert SKILL_DIR.resolve() in resolved.parents, f"Link leaves skill: {target}"
            assert resolved.is_file(), f"Broken resource in {doc.name}: {target}"


def test_template_cannot_masquerade_as_measured_or_ready() -> None:
    plan = _template()
    assert plan["schema_version"] == "quant-research-plan/v1"
    assert plan["readiness"] == "provisional"
    assert plan["evidence_status"] == "design_only"
    assert plan["results"] is None
    assert plan["recommendation"]["status"] == "inconclusive"
    assert plan["data"]["row_count"] is None
    assert plan["search_control"]["trial_budget"] is None
    assert plan["handoff"]["targets"] == []


def test_plan_preserves_clocks_selection_history_and_decision_contract() -> None:
    plan = _template()
    expected = {
        "target": {
            "label_start_rule",
            "label_end_rule",
            "outcome_available_rule",
            "overlap_policy",
        },
        "clock": {"feature_cutoff", "decision_time", "eligible_fill", "retraining_rule"},
        "validation": {
            "outer_schedule",
            "inner_schedule",
            "date_grouping",
            "training_label_maturity_rule",
            "purge_interval_rule",
            "training_only_operations",
            "holdout_access_history",
        },
        "search_control": {
            "prior_trials",
            "history_completeness",
            "trial_definition",
            "trial_budget",
        },
        "methods": {"baseline", "selected", "rejected_alternatives", "escalation_condition"},
        "evaluation": {
            "primary_statistical_metric",
            "primary_economic_metric",
            "cost_model",
            "meaningful_effect_threshold",
            "advance_if",
            "stop_or_simplify_if",
            "inconclusive_if",
        },
    }
    for section, fields in expected.items():
        assert fields <= plan[section].keys(), f"Incomplete handoff contract: {section}"


def test_method_catalog_is_complete_and_keeps_applicability_and_limits() -> None:
    text = (SKILL_DIR / "references/method-cards.md").read_text(encoding="utf-8")
    chunks = re.split(r"(?m)^### (M\d{2})[^\n]*\n", text)
    identifiers = chunks[1::2]
    assert identifiers == [f"M{i:02d}" for i in range(1, 21)]
    for identifier, card in zip(identifiers, chunks[2::2]):
        for label in ("Question", "Conditions", "Comparator", "Output", "Stop/misuse", "Next"):
            assert f"**{label}:**" in card, f"Missing {label} in {identifier}"
        assert re.search(r"\*\*Primary sources?:\*\*", card)
        assert "https://" in card


def test_exported_ui_metadata_is_portable_and_icons_exist() -> None:
    metadata = yaml.safe_load((SKILL_DIR / "agents/openai.yaml").read_text(encoding="utf-8"))
    interface = metadata["interface"]
    assert interface["display_name"] == "Quant Method Selector"
    assert "$quant-method-selector" in interface["default_prompt"]
    assert "products" not in metadata.get("policy", {})
    for field in ("icon_small", "icon_large"):
        icon = (SKILL_DIR / interface[field]).resolve()
        assert SKILL_DIR.resolve() in icon.parents
        assert icon.is_file()


def test_advisory_scope_has_no_production_python_or_fabricated_execution() -> None:
    production_python = [
        p
        for p in (SKILL_DIR / "scripts").rglob("*.py")
        if "tests" not in p.relative_to(SKILL_DIR / "scripts").parts and p.name != "__init__.py"
    ]
    assert production_python == []
    text = _skill_text()
    assert "no bundled data collector" in " ".join(text.split())
    assert "Keep unmeasured results null" in text
    for mode in ("Consult", "Plan", "Review", "Handoff"):
        assert f"| {mode}" in text
    for decision in ("advance", "simplify", "collect_data", "park", "reject_claim", "inconclusive"):
        assert f"`{decision}`" in text
