"""Validator tests — one per error code, plus happy path.

Each test builds a minimal repository layout in tmp_path and asserts the
validator emits the specific error code.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

# Make scripts/ importable
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

from validate_skills_index import Finding, validate  # noqa: E402

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def write_skill(project_root: Path, skill_id: str, frontmatter_name: str | None = None) -> None:
    """Create skills/<id>/SKILL.md with frontmatter."""
    if frontmatter_name is None:
        frontmatter_name = skill_id
    skill_dir = project_root / "skills" / skill_id
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"""---
name: {frontmatter_name}
description: Test skill {skill_id}.
---

# {skill_id}
""",
        encoding="utf-8",
    )


def write_index(project_root: Path, skills: list[dict]) -> None:
    import yaml as _yaml

    payload = {
        "schema_version": 1,
        "categories": [
            "market-regime",
            "core-portfolio",
            "dividend-income",
            "swing-opportunity",
            "trade-planning",
            "trade-memory",
            "strategy-research",
            "advanced-satellite",
            "meta",
        ],
        "skills": skills,
    }
    (project_root / "skills-index.yaml").write_text(
        _yaml.safe_dump(payload, sort_keys=False), encoding="utf-8"
    )


def _with_japanese_fields(content: dict) -> dict:
    """Return a localized copy so unrelated workflow tests satisfy WF014."""
    payload = copy.deepcopy(content)
    payload.setdefault("display_name_ja", "サンプルワークフロー")
    payload.setdefault("when_to_run_ja", "テスト時に実行します。")
    payload.setdefault("when_not_to_run_ja", "条件外では実行しません。")

    for prereq in payload.get("prerequisite_workflows") or []:
        if isinstance(prereq, dict):
            prereq.setdefault("rationale_ja", "上流の成果物が必要です。")
    for manual_input in payload.get("manual_inputs") or []:
        if isinstance(manual_input, dict):
            manual_input.setdefault("description_ja", "手動入力の説明です。")
    for step in payload.get("steps") or []:
        if not isinstance(step, dict):
            continue
        step.setdefault("name_ja", "ステップを実行する")
        if step.get("decision_gate"):
            step.setdefault("decision_question_ja", "続行してよいですか？")

    payload.setdefault("manual_review", [])
    manual_review = payload.get("manual_review") or []
    payload.setdefault("manual_review_ja", ["確認します。" for _ in manual_review])
    for output in payload.get("final_outputs") or []:
        if isinstance(output, dict):
            output.setdefault("description_ja", "最終出力の説明です。")
    return payload


def write_workflow(
    project_root: Path,
    workflow_id: str,
    content: dict,
    *,
    localize: bool = True,
) -> Path:
    import yaml as _yaml

    workflows_dir = project_root / "workflows"
    workflows_dir.mkdir(parents=True, exist_ok=True)
    path = workflows_dir / f"{workflow_id}.yaml"
    payload = _with_japanese_fields(content) if localize else content
    path.write_text(_yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def codes(findings: list[Finding]) -> list[str]:
    return [f.code for f in findings if f.severity == "error"]


def warning_codes(findings: list[Finding]) -> list[str]:
    return [f.code for f in findings if f.severity == "warning"]


def minimal_skill(skill_id: str, **overrides) -> dict:
    base = {
        "id": skill_id,
        "display_name": skill_id.replace("-", " ").title(),
        "category": "core-portfolio",
        "status": "production",
        "summary": f"Summary for {skill_id}.",
        "timeframe": "weekly",
        "difficulty": "intermediate",
        "integrations": [
            {
                "id": "local_calculation",
                "type": "calculation",
                "requirement": "not_required",
                "note": "Pure local calculation.",
            }
        ],
        "inputs": ["test_input"],
        "outputs": ["test_output"],
        "workflows": [],
        "operational_role": {
            "type": "standalone",
            "rationale": "Runs directly as an intentionally independent tool.",
        },
        "verification": {
            "instruction_contract": "not_verified",
            "unit_tests": "not_verified",
            "workflow_contract": "not_applicable",
            "end_to_end_replay": "not_applicable",
            "data_provenance": "not_verified",
            "financial_logic_review": "not_verified",
            "empirical_validation": "not_verified",
            "security_review": "not_verified",
        },
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_happy_path_default_mode(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(tmp_path, [minimal_skill("alpha"), minimal_skill("beta")])

    findings = validate(tmp_path)
    assert codes(findings) == [], findings


def test_happy_path_strict_workflows_no_workflows(tmp_path: Path) -> None:
    """No workflows[] references and no workflows/ directory → still passes strict-workflows."""
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha")])

    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_warns_when_workflows_reference_missing_in_default(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", workflows=["nonexistent"])])

    findings = validate(tmp_path)  # default mode
    assert codes(findings) == [], findings
    assert "WF001" in warning_codes(findings)


# ---------------------------------------------------------------------------
# Index-level error codes
# ---------------------------------------------------------------------------


def test_idx001_duplicate_skill_id(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha"), minimal_skill("alpha")])
    findings = validate(tmp_path)
    assert "IDX001" in codes(findings)


def test_idx002_index_entry_without_folder(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha"), minimal_skill("ghost")])
    findings = validate(tmp_path)
    assert "IDX002" in codes(findings)


def test_idx003_folder_without_index_entry(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "orphan")
    write_index(tmp_path, [minimal_skill("alpha")])
    findings = validate(tmp_path)
    assert "IDX003" in codes(findings)


def test_idx004_frontmatter_name_mismatch(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha", frontmatter_name="wrong-name")
    write_index(tmp_path, [minimal_skill("alpha")])
    findings = validate(tmp_path)
    assert "IDX004" in codes(findings)


def test_idx005_invalid_category(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", category="bogus")])
    findings = validate(tmp_path)
    assert "IDX005" in codes(findings)


def test_idx006_invalid_status(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", status="bogus")])
    findings = validate(tmp_path)
    assert "IDX006" in codes(findings)


def test_idx007_invalid_integration_type(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                integrations=[{"id": "x", "type": "bogus", "requirement": "required"}],
            )
        ],
    )
    findings = validate(tmp_path)
    assert "IDX007" in codes(findings)


def test_idx008_invalid_requirement(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                integrations=[{"id": "x", "type": "broker", "requirement": "bogus"}],
            )
        ],
    )
    findings = validate(tmp_path)
    assert "IDX008" in codes(findings)


def test_idx009_empty_summary(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", summary="   ")])
    findings = validate(tmp_path)
    assert "IDX009" in codes(findings)


def test_idx010_missing_schema_version(tmp_path: Path) -> None:
    """schema_version absent or not equal to supported version → hard error."""
    import yaml as _yaml

    write_skill(tmp_path, "alpha")
    payload = {
        # schema_version intentionally missing
        "categories": [
            "market-regime",
            "core-portfolio",
            "dividend-income",
            "swing-opportunity",
            "trade-planning",
            "trade-memory",
            "strategy-research",
            "advanced-satellite",
            "meta",
        ],
        "skills": [minimal_skill("alpha")],
    }
    (tmp_path / "skills-index.yaml").write_text(_yaml.safe_dump(payload), encoding="utf-8")
    findings = validate(tmp_path)
    assert "IDX010" in codes(findings)


def test_idx010_wrong_schema_version(tmp_path: Path) -> None:
    import yaml as _yaml

    write_skill(tmp_path, "alpha")
    payload = {
        "schema_version": 999,
        "categories": [
            "market-regime",
            "core-portfolio",
            "dividend-income",
            "swing-opportunity",
            "trade-planning",
            "trade-memory",
            "strategy-research",
            "advanced-satellite",
            "meta",
        ],
        "skills": [minimal_skill("alpha")],
    }
    (tmp_path / "skills-index.yaml").write_text(_yaml.safe_dump(payload), encoding="utf-8")
    findings = validate(tmp_path)
    assert "IDX010" in codes(findings)


def test_idx011_missing_categories_block(tmp_path: Path) -> None:
    """categories block absent → hard error."""
    import yaml as _yaml

    write_skill(tmp_path, "alpha")
    payload = {
        "schema_version": 1,
        # categories intentionally missing
        "skills": [minimal_skill("alpha")],
    }
    (tmp_path / "skills-index.yaml").write_text(_yaml.safe_dump(payload), encoding="utf-8")
    findings = validate(tmp_path)
    assert "IDX011" in codes(findings)


def test_idx011_categories_not_canonical(tmp_path: Path) -> None:
    """categories block present but not the canonical 8 → hard error."""
    import yaml as _yaml

    write_skill(tmp_path, "alpha")
    payload = {
        "schema_version": 1,
        "categories": ["market-regime", "extra-bogus"],  # subset/different
        "skills": [minimal_skill("alpha")],
    }
    (tmp_path / "skills-index.yaml").write_text(_yaml.safe_dump(payload), encoding="utf-8")
    findings = validate(tmp_path)
    assert "IDX011" in codes(findings)


def test_idx011_categories_with_duplicate(tmp_path: Path) -> None:
    """All 8 canonical categories present, but one is duplicated → hard error.

    set() comparison alone would miss this; length check catches it.
    """
    import yaml as _yaml

    write_skill(tmp_path, "alpha")
    payload = {
        "schema_version": 1,
        "categories": [
            "market-regime",
            "market-regime",  # duplicated — set() would still equal VALID_CATEGORIES
            "core-portfolio",
            "dividend-income",
            "swing-opportunity",
            "trade-planning",
            "trade-memory",
            "strategy-research",
            "advanced-satellite",
            "meta",
        ],
        "skills": [minimal_skill("alpha")],
    }
    (tmp_path / "skills-index.yaml").write_text(_yaml.safe_dump(payload), encoding="utf-8")
    findings = validate(tmp_path)
    assert "IDX011" in codes(findings)


def test_idx012_unknown_integration_warns_in_default(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                integrations=[
                    {
                        "id": "unknown",
                        "type": "unknown",
                        "requirement": "unknown",
                        "note": "TODO",
                    }
                ],
            )
        ],
    )
    findings = validate(tmp_path)
    assert "IDX012" in warning_codes(findings)
    assert codes(findings) == []  # default mode: no errors


def test_idx012_unknown_integration_errors_in_strict_metadata(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                integrations=[
                    {
                        "id": "unknown",
                        "type": "unknown",
                        "requirement": "unknown",
                        "note": "TODO",
                    }
                ],
            )
        ],
    )
    findings = validate(tmp_path, strict_metadata=True)
    assert "IDX012" in codes(findings)


def test_idx015_missing_role_warns_by_default_and_in_strict_workflows(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha")
    del skill["operational_role"]
    write_index(tmp_path, [skill])

    default_findings = validate(tmp_path)
    workflow_findings = validate(tmp_path, strict_workflows=True)

    assert [finding.code for finding in default_findings].count("IDX015") == 1
    assert "IDX015" in warning_codes(default_findings)
    assert [finding.code for finding in workflow_findings].count("IDX015") == 1
    assert "IDX015" in warning_codes(workflow_findings)
    assert "WF015" not in codes(workflow_findings)


def test_idx015_missing_role_errors_in_strict_metadata(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha")
    del skill["operational_role"]
    write_index(tmp_path, [skill])

    assert "IDX015" in codes(validate(tmp_path, strict_metadata=True))


@pytest.mark.parametrize(
    "operational_role",
    [
        "standalone",
        {},
        {"type": "bogus"},
        {"type": "standalone"},
        {"type": "standalone", "rationale": "   "},
        {"type": "standalone", "rationale": 123},
        {"type": "workflow_step", "rationale": "unexpected"},
        {"type": "workflow_step", 1: "unexpected"},
        # Two unknown keys of mutually incomparable types: one alone leaves a
        # single-element set, which sorts without ever comparing. Only a second
        # key of a different type forces the comparison that used to raise.
        {"type": "workflow_step", 1: "unexpected", "extra": "unexpected"},
    ],
)
def test_idx015_malformed_role_always_errors(tmp_path: Path, operational_role: object) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", operational_role=operational_role)])

    assert "IDX015" in codes(validate(tmp_path))


# ---------------------------------------------------------------------------
# Workflow-level error codes (require --strict-workflows)
# ---------------------------------------------------------------------------


def _setup_minimal_workflow_repo(tmp_path: Path, **wf_overrides) -> None:
    """Create one skill + one valid workflow that we then mutate."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    base_wf = {
        "schema_version": 1,
        "id": "sample",
        "display_name": "Sample",
        "cadence": "daily",
        "estimated_minutes": 15,
        "required_skills": ["alpha"],
        "optional_skills": [],
        "artifacts": [
            {"id": "art1", "produced_by_step": 1, "required": True},
        ],
        "steps": [
            {
                "step": 1,
                "name": "Run alpha",
                "skill": "alpha",
                "produces": ["art1"],
                "decision_gate": False,
            }
        ],
        "journal_destination": "beta",
    }
    base_wf.update(wf_overrides)
    write_workflow(tmp_path, "sample", base_wf)


def test_wf001_workflow_file_missing(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", workflows=["ghost"])])
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF001" in codes(findings)


def test_wf015_optional_only_skill_is_a_workflow_step(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill(
                "beta",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "display_name": "Sample",
            "required_skills": ["alpha"],
            "optional_skills": ["beta"],
            "artifacts": [],
            "steps": [
                {
                    "step": 1,
                    "name": "Run alpha",
                    "skill": "alpha",
                    "decision_gate": False,
                }
            ],
            "journal_destination": "alpha",
        },
    )

    findings = validate(tmp_path, strict_workflows=True)
    assert "WF015" not in codes(findings), findings
    assert "WF016" not in codes(findings), findings


def test_wf015_rejects_standalone_role_with_forward_reference(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(tmp_path)
    import yaml as _yaml

    index_path = tmp_path / "skills-index.yaml"
    index = _yaml.safe_load(index_path.read_text(encoding="utf-8"))
    index["skills"][0]["operational_role"] = {
        "type": "standalone",
        "rationale": "Incorrectly classified for this fixture.",
    }
    index_path.write_text(_yaml.safe_dump(index, sort_keys=False), encoding="utf-8")

    assert "WF015" in codes(validate(tmp_path, strict_workflows=True))


def test_wf016_rejects_dangling_workflow_back_reference(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(tmp_path)
    import yaml as _yaml

    index_path = tmp_path / "skills-index.yaml"
    index = _yaml.safe_load(index_path.read_text(encoding="utf-8"))
    index["skills"][1]["workflows"] = ["sample"]
    index_path.write_text(_yaml.safe_dump(index, sort_keys=False), encoding="utf-8")

    assert "WF016" in codes(validate(tmp_path, strict_workflows=True))


@pytest.mark.parametrize(
    "workflows",
    [
        None,
        {},
        123,
        "sample",
        ["sample", 123],
        ["sample", "sample"],
        [""],
    ],
)
def test_wf016_rejects_malformed_workflow_backrefs_without_crashing(
    tmp_path: Path, workflows: object
) -> None:
    _setup_minimal_workflow_repo(tmp_path)
    import yaml as _yaml

    index_path = tmp_path / "skills-index.yaml"
    index = _yaml.safe_load(index_path.read_text(encoding="utf-8"))
    index["skills"][0]["workflows"] = workflows
    index_path.write_text(_yaml.safe_dump(index, sort_keys=False), encoding="utf-8")

    findings = validate(tmp_path, strict_workflows=True)
    assert [finding.code for finding in findings].count("WF016") == 1


def test_wf016_missing_workflow_backrefs_warns_by_default_and_errors_when_strict(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha")
    del skill["workflows"]
    write_index(tmp_path, [skill])

    default_findings = validate(tmp_path)
    strict_findings = validate(tmp_path, strict_workflows=True)
    assert "WF016" in warning_codes(default_findings)
    assert "WF016" in codes(strict_findings)


def test_repository_operational_roles_match_all_workflow_references() -> None:
    project_root = SCRIPTS_DIR.parent
    findings = validate(project_root, strict_metadata=True, strict_workflows=True)
    role_findings = [
        finding for finding in findings if finding.code in {"IDX015", "WF015", "WF016"}
    ]

    assert role_findings == []


def test_wf002_workflow_id_filename_mismatch(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(tmp_path, id="wrong-id")
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF002" in codes(findings)


def test_wf003_step_skill_missing(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        required_skills=["alpha"],
        steps=[
            {
                "step": 1,
                "name": "Use ghost",
                "skill": "ghost-skill",
                "decision_gate": False,
            }
        ],
        artifacts=[],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF003" in codes(findings)


def test_wf004_depends_on_future_step(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        required_skills=["alpha"],
        artifacts=[],
        steps=[
            {
                "step": 1,
                "name": "First",
                "skill": "alpha",
                "depends_on": [2],
                "decision_gate": False,
            },
            {
                "step": 2,
                "name": "Second",
                "skill": "alpha",
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF004" in codes(findings)


def test_wf005_decision_gate_missing_question(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        required_skills=["alpha"],
        artifacts=[],
        steps=[
            {
                "step": 1,
                "name": "Decide",
                "skill": "alpha",
                "decision_gate": True,
                # decision_question intentionally missing
            }
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF005" in codes(findings)


@pytest.mark.parametrize("invalid_value", [None, "", "   ", 123])
def test_wf014_top_level_translation_must_be_non_empty_string(
    tmp_path: Path, invalid_value: object
) -> None:
    _setup_minimal_workflow_repo(tmp_path)
    workflow_path = tmp_path / "workflows" / "sample.yaml"

    import yaml as _yaml

    workflow = _yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    workflow["display_name_ja"] = invalid_value
    write_workflow(tmp_path, "sample", workflow, localize=False)

    findings = validate(tmp_path, strict_workflows=True)
    wf014 = [finding for finding in findings if finding.code == "WF014"]
    assert wf014, findings
    assert any("display_name_ja" in finding.message for finding in wf014)


def test_wf014_nested_translations_are_required(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        prerequisite_workflows=[
            {"id": "upstream", "artifact": "upstream_output", "rationale": "Needed"}
        ],
        manual_inputs=[
            {
                "id": "operator_input",
                "required": False,
                "used_by_steps": [1],
                "description": "Operator input",
            }
        ],
        steps=[
            {
                "step": 1,
                "name": "Decide",
                "skill": "alpha",
                "produces": ["art1"],
                "decision_gate": True,
                "decision_question": "Continue?",
            }
        ],
        manual_review=["Review the result"],
        final_outputs=[{"id": "decision", "description": "Decision output"}],
    )
    workflow_path = tmp_path / "workflows" / "sample.yaml"

    import yaml as _yaml

    workflow = _yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    del workflow["prerequisite_workflows"][0]["rationale_ja"]
    del workflow["manual_inputs"][0]["description_ja"]
    del workflow["steps"][0]["name_ja"]
    del workflow["steps"][0]["decision_question_ja"]
    del workflow["final_outputs"][0]["description_ja"]
    workflow["manual_review_ja"] = []
    write_workflow(tmp_path, "sample", workflow, localize=False)

    findings = validate(tmp_path, strict_workflows=True)
    messages = [finding.message for finding in findings if finding.code == "WF014"]
    assert any("prerequisite_workflows[0].rationale_ja" in message for message in messages)
    assert any("manual_inputs[0].description_ja" in message for message in messages)
    assert any("steps[0].name_ja" in message for message in messages)
    assert any("steps[0].decision_question_ja" in message for message in messages)
    assert any("manual_review_ja" in message for message in messages)
    assert any("final_outputs[0].description_ja" in message for message in messages)


@pytest.mark.parametrize(
    "field,invalid_value",
    [
        ("prerequisite_workflows", {"id": "upstream"}),
        ("manual_inputs", {"id": "operator_input"}),
        ("steps", None),
        ("steps", {"step": 1}),
        ("steps", ["not-a-mapping"]),
        ("final_outputs", {"id": "decision"}),
        ("manual_inputs", ["not-a-mapping"]),
    ],
)
def test_wf014_translation_collections_must_be_lists_of_mappings(
    tmp_path: Path, field: str, invalid_value: object
) -> None:
    _setup_minimal_workflow_repo(tmp_path, **{field: invalid_value})

    findings = validate(tmp_path, strict_workflows=True)
    messages = [finding.message for finding in findings if finding.code == "WF014"]
    assert any(field in message for message in messages), findings


def test_wf014_manual_review_source_must_be_a_list(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        manual_review="Review this output.",
        manual_review_ja=[],
    )

    findings = validate(tmp_path, strict_workflows=True)
    messages = [finding.message for finding in findings if finding.code == "WF014"]
    assert any("manual_review must be a list" in message for message in messages), findings


def test_wf014_not_enforced_without_strict_workflows(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(tmp_path)
    workflow_path = tmp_path / "workflows" / "sample.yaml"

    import yaml as _yaml

    workflow = _yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    del workflow["display_name_ja"]
    write_workflow(tmp_path, "sample", workflow, localize=False)

    findings = validate(tmp_path, strict_workflows=False)
    assert "WF014" not in codes(findings)


def test_wf006_journal_destination_missing(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(tmp_path, journal_destination="ghost-skill")
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF006" in codes(findings)


def test_wf007_artifact_consumed_before_produced(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        required_skills=["alpha"],
        artifacts=[
            {"id": "late_artifact", "produced_by_step": 2, "required": True},
        ],
        steps=[
            {
                "step": 1,
                "name": "Try to consume early",
                "skill": "alpha",
                "consumes": ["late_artifact"],
                "decision_gate": False,
            },
            {
                "step": 2,
                "name": "Produce late",
                "skill": "alpha",
                "produces": ["late_artifact"],
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF007" in codes(findings)


def test_wf008_deprecated_skill_required(tmp_path: Path) -> None:
    write_skill(tmp_path, "old-skill")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill("old-skill", status="deprecated", workflows=["sample"]),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["old-skill"],
            "artifacts": [],
            "steps": [
                {
                    "step": 1,
                    "name": "Use deprecated",
                    "skill": "old-skill",
                    "decision_gate": False,
                }
            ],
            "journal_destination": "beta",
        },
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF008" in codes(findings)


def test_wf009_required_skill_not_in_steps(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        required_skills=["alpha", "beta"],  # beta is required but never used in a step
        artifacts=[],
        steps=[
            {
                "step": 1,
                "name": "Use alpha only",
                "skill": "alpha",
                "decision_gate": False,
            }
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF009" in codes(findings)


def test_wf011_optional_skill_not_in_index(tmp_path: Path) -> None:
    """optional_skills entry that does not exist in skills-index.yaml → error."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["alpha"],
            "optional_skills": ["ghost-skill"],  # does not exist
            "artifacts": [],
            "steps": [{"step": 1, "name": "Run", "skill": "alpha", "decision_gate": False}],
            "journal_destination": "beta",
        },
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF011" in codes(findings)


@pytest.mark.parametrize("field", ["required_skills", "optional_skills"])
@pytest.mark.parametrize(
    "invalid_value",
    [
        False,
        0,
        {},
        "",
        None,
        "alpha",
        3,
        True,
        {"alpha": 1},
        ["alpha", {"skill": "alpha"}],
        [["alpha"]],
        [3],
    ],
)
def test_skill_lists_must_be_lists(tmp_path: Path, field: str, invalid_value: object) -> None:
    """A non-list field or non-string entry is a WF-PARSE error, not ghost skills or a crash."""
    _setup_minimal_workflow_repo(tmp_path, **{field: invalid_value})

    findings = validate(tmp_path, strict_workflows=True)
    parse_messages = [f.message for f in findings if f.code == "WF-PARSE"]
    assert any(field in message for message in parse_messages), findings
    assert "WF011" not in codes(findings)


@pytest.mark.parametrize("field", ["required_skills", "optional_skills"])
@pytest.mark.parametrize("omitted", [False, True], ids=["empty-list", "omitted"])
def test_skill_lists_default_to_empty(tmp_path: Path, field: str, omitted: bool) -> None:
    import yaml

    _setup_minimal_workflow_repo(tmp_path, **{field: []})
    if omitted:
        path = tmp_path / "workflows" / "sample.yaml"
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        del workflow[field]
        path.write_text(yaml.safe_dump(workflow), encoding="utf-8")

    findings = validate(tmp_path, strict_workflows=True)
    assert "WF-PARSE" not in codes(findings)
    # The non-optional alpha step still needs a required skill.
    assert ("WF010" in codes(findings)) == (field == "required_skills")


def test_wf012_artifact_produced_by_step_mismatch(tmp_path: Path) -> None:
    """artifact says produced_by_step=N but step N does not list it in produces."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["alpha"],
            "artifacts": [
                {"id": "ghost_artifact", "produced_by_step": 1, "required": True},
            ],
            "steps": [
                # Step 1 declares NO produces → mismatch
                {"step": 1, "name": "Run", "skill": "alpha", "decision_gate": False}
            ],
            "journal_destination": "beta",
        },
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF012" in codes(findings)


def test_wf012_step_produces_undeclared_artifact(tmp_path: Path) -> None:
    """step produces an artifact id that is not in artifacts: → error."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["alpha"],
            "artifacts": [],  # nothing declared
            "steps": [
                {
                    "step": 1,
                    "name": "Run",
                    "skill": "alpha",
                    "produces": ["mystery"],
                    "decision_gate": False,
                }
            ],
            "journal_destination": "beta",
        },
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF012" in codes(findings)


def _setup_wf013_repo(
    tmp_path: Path,
    *,
    artifacts: list[dict],
    steps: list[dict],
) -> None:
    """Create a valid two-skill workflow for WF013 contract tests."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["alpha"],
            "optional_skills": [],
            "artifacts": artifacts,
            "steps": steps,
            "journal_destination": "beta",
        },
    )


def test_wf013_kanchi_weekly_intermediate_required_artifact_is_dangling(tmp_path: Path) -> None:
    """A pre-fix kanchi-weekly-style required intermediate artifact must fail."""
    _setup_wf013_repo(
        tmp_path,
        artifacts=[
            {"id": "kanchi_candidates", "produced_by_step": 3, "required": True},
            {"id": "stock_memo", "produced_by_step": 3, "required": True},
            {"id": "kanchi_thesis_entry", "produced_by_step": 6, "required": True},
        ],
        steps=[
            {
                "step": 3,
                "name": "Run Kanchi underwriting",
                "skill": "alpha",
                "produces": ["kanchi_candidates", "stock_memo"],
                "decision_gate": False,
            },
            {
                "step": 6,
                "name": "Register candidate thesis",
                "skill": "alpha",
                "consumes": ["kanchi_candidates"],
                "produces": ["kanchi_thesis_entry"],
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    wf013 = [finding for finding in findings if finding.code == "WF013"]
    assert len(wf013) == 1, findings
    assert "stock_memo" in wf013[0].message


def test_wf013_final_required_artifact_passes(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[
            {
                "id": "final_report",
                "produced_by_step": 2,
                "required": True,
                "downstream_hints": ["another-workflow"],
            }
        ],
        steps=[
            {"step": 1, "name": "Prepare", "skill": "alpha", "decision_gate": False},
            {
                "step": 2,
                "name": "Report",
                "skill": "alpha",
                "produces": ["final_report"],
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_wf013_terminal_artifact_without_downstream_hints_passes(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[{"id": "terminal_output", "produced_by_step": 2, "required": True}],
        steps=[
            {"step": 1, "name": "Prepare", "skill": "alpha", "decision_gate": False},
            {
                "step": 2,
                "name": "Finish",
                "skill": "alpha",
                "produces": ["terminal_output"],
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_wf013_multiple_final_required_artifacts_pass(tmp_path: Path) -> None:
    artifacts = [
        {"id": "final_report", "produced_by_step": 2, "required": True},
        {"id": "audit_record", "produced_by_step": 2, "required": True},
    ]
    _setup_wf013_repo(
        tmp_path,
        artifacts=artifacts,
        steps=[
            {"step": 1, "name": "Prepare", "skill": "alpha", "decision_gate": False},
            {
                "step": 2,
                "name": "Publish",
                "skill": "alpha",
                "produces": ["final_report", "audit_record"],
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_wf013_intermediate_optional_artifact_may_be_dangling(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[{"id": "notes", "produced_by_step": 1, "required": False}],
        steps=[
            {
                "step": 1,
                "name": "Prepare",
                "skill": "alpha",
                "produces": ["notes"],
                "decision_gate": False,
            },
            {"step": 2, "name": "Finish", "skill": "alpha", "decision_gate": False},
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_wf013_required_artifact_consumed_by_later_step_passes(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[{"id": "input_data", "produced_by_step": 1, "required": True}],
        steps=[
            {
                "step": 1,
                "name": "Prepare",
                "skill": "alpha",
                "produces": ["input_data"],
                "decision_gate": False,
            },
            {
                "step": 2,
                "name": "Use data",
                "skill": "alpha",
                "consumes": ["input_data"],
                "decision_gate": False,
            },
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_wf013_required_must_be_yaml_boolean_true(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[{"id": "notes", "produced_by_step": 1, "required": "true"}],
        steps=[
            {
                "step": 1,
                "name": "Prepare",
                "skill": "alpha",
                "produces": ["notes"],
                "decision_gate": False,
            },
            {"step": 2, "name": "Finish", "skill": "alpha", "decision_gate": False},
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF013" not in codes(findings)


def test_wf013_ignores_non_integer_step_when_finding_final_step(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[{"id": "terminal", "produced_by_step": 2, "required": True}],
        steps=[
            {"step": 1, "name": "Prepare", "skill": "alpha", "decision_gate": False},
            {
                "step": 2,
                "name": "Finish",
                "skill": "alpha",
                "produces": ["terminal"],
                "decision_gate": False,
            },
            {"step": "3", "name": "Invalid", "skill": "alpha", "decision_gate": False},
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF013" not in codes(findings)


def test_wf013_does_not_stack_on_wf012_mismatch(tmp_path: Path) -> None:
    _setup_wf013_repo(
        tmp_path,
        artifacts=[{"id": "broken", "produced_by_step": 1, "required": True}],
        steps=[
            {"step": 1, "name": "Prepare", "skill": "alpha", "decision_gate": False},
            {"step": 2, "name": "Finish", "skill": "alpha", "decision_gate": False},
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF012" in codes(findings)
    assert "WF013" not in codes(findings)


def test_wf013_current_workflow_corpus_passes() -> None:
    project_root = Path(__file__).resolve().parents[2]
    findings = validate(project_root, strict_workflows=True, strict_metadata=True)
    assert codes(findings) == [], findings


def test_wf010_step_skill_not_in_required_skills(tmp_path: Path) -> None:
    _setup_minimal_workflow_repo(
        tmp_path,
        required_skills=[],  # alpha used in step 1 (non-optional) but not in required_skills
        artifacts=[],
        steps=[
            {
                "step": 1,
                "name": "Use alpha non-optional",
                "skill": "alpha",
                "decision_gate": False,
            }
        ],
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert "WF010" in codes(findings)


# ---------------------------------------------------------------------------
# Cross-cutting: optional steps and optional artifacts
# ---------------------------------------------------------------------------


def test_optional_step_skill_in_optional_skills_passes(tmp_path: Path) -> None:
    """Optional step.skill in optional_skills (not required_skills) should pass."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "extra")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill(
                "extra",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["alpha"],
            "optional_skills": ["extra"],
            "artifacts": [],
            "steps": [
                {"step": 1, "name": "Required", "skill": "alpha", "decision_gate": False},
                {
                    "step": 2,
                    "name": "Optional",
                    "skill": "extra",
                    "optional": True,
                    "decision_gate": False,
                },
            ],
            "journal_destination": "beta",
        },
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


def test_consume_optional_artifact_passes(tmp_path: Path) -> None:
    """Consuming required: false artifact produced by an earlier step is OK."""
    write_skill(tmp_path, "alpha")
    write_skill(tmp_path, "beta")
    write_index(
        tmp_path,
        [
            minimal_skill(
                "alpha",
                workflows=["sample"],
                operational_role={"type": "workflow_step"},
            ),
            minimal_skill("beta"),
        ],
    )
    write_workflow(
        tmp_path,
        "sample",
        {
            "schema_version": 1,
            "id": "sample",
            "required_skills": ["alpha"],
            "artifacts": [
                {"id": "opt", "produced_by_step": 1, "required": False},
            ],
            "steps": [
                {
                    "step": 1,
                    "name": "Produce optional",
                    "skill": "alpha",
                    "optional": True,
                    "produces": ["opt"],
                    "decision_gate": False,
                },
                {
                    "step": 2,
                    "name": "Consume optional",
                    "skill": "alpha",
                    "consumes": ["opt"],
                    "decision_gate": False,
                },
            ],
            "journal_destination": "beta",
        },
    )
    findings = validate(tmp_path, strict_workflows=True)
    assert codes(findings) == [], findings


# ---------------------------------------------------------------------------
# strict-metadata
# ---------------------------------------------------------------------------


def test_knowledge_only_marker_is_strictly_validated(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")

    write_index(tmp_path, [minimal_skill("alpha", knowledge_only="yes")])
    findings = validate(tmp_path)
    assert any(f.code == "IDX014" and "boolean" in f.message for f in findings)

    write_index(
        tmp_path,
        [minimal_skill("alpha", status="beta", verification=None, knowledge_only=True)],
    )
    findings = validate(tmp_path)
    assert any(f.code == "IDX014" and "production" in f.message for f in findings)


def test_knowledge_only_conflicts_with_executable_python(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    script = tmp_path / "skills/alpha/scripts/pkg/run.py"
    script.parent.mkdir(parents=True)
    script.write_text("def main():\n    return 0\n", encoding="utf-8")
    write_index(tmp_path, [minimal_skill("alpha", knowledge_only=True)])

    findings = validate(tmp_path)

    assert any(f.code == "IDX014" and "executable" in f.message for f in findings)


def test_script_free_production_accepts_knowledge_only_marker(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", knowledge_only=True)])

    findings = validate(tmp_path)

    assert not any(f.code == "IDX014" for f in findings)


def test_production_missing_verification_warns_by_default(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha")
    skill.pop("verification")
    write_index(tmp_path, [skill])

    findings = validate(tmp_path)

    assert codes(findings) == []
    assert [f.code for f in findings].count("IDX013") == 1
    assert any(f.code == "IDX013" and f.severity == "warning" for f in findings)


def test_production_missing_verification_warns_with_strict_workflows_only(
    tmp_path: Path,
) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha")
    skill.pop("verification")
    write_index(tmp_path, [skill])

    findings = validate(tmp_path, strict_workflows=True)

    assert codes(findings) == []
    assert [f.code for f in findings].count("IDX013") == 1


@pytest.mark.parametrize("strict_workflows", [False, True])
def test_production_missing_verification_errors_with_strict_metadata(
    tmp_path: Path, strict_workflows: bool
) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha")
    skill.pop("verification")
    write_index(tmp_path, [skill])

    findings = validate(
        tmp_path,
        strict_metadata=True,
        strict_workflows=strict_workflows,
    )

    idx013 = [f for f in findings if f.code == "IDX013"]
    assert len(idx013) == 1
    assert idx013[0].severity == "error"


def test_non_production_may_omit_verification(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    skill = minimal_skill("alpha", status="beta")
    skill.pop("verification")
    write_index(tmp_path, [skill])

    findings = validate(tmp_path, strict_metadata=True)

    assert "IDX013" not in [f.code for f in findings]


@pytest.mark.parametrize(
    ("verification", "message_fragment"),
    [
        ([], "must be a mapping"),
        (
            {
                "instruction_contract": "not_verified",
                "unit_tests": "not_verified",
                "workflow_contract": "not_applicable",
                "end_to_end_replay": "not_applicable",
                "data_provenance": "not_verified",
                "financial_logic_review": "not_verified",
                "empirical_validation": "not_verified",
            },
            "missing keys",
        ),
        (
            {
                **minimal_skill("unused")["verification"],
                "unexpected_axis": "passed",
            },
            "unknown keys",
        ),
        (
            {
                **minimal_skill("unused")["verification"],
                "unit_tests": "failed",
            },
            "invalid value",
        ),
        (
            {
                **minimal_skill("unused")["verification"],
                "unit_tests": None,
            },
            "invalid value",
        ),
        (
            {
                **minimal_skill("unused")["verification"],
                "unit_tests": ["passed"],
            },
            "invalid value",
        ),
    ],
)
def test_present_verification_block_is_strictly_validated_in_all_modes(
    tmp_path: Path,
    verification: object,
    message_fragment: str,
) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", verification=verification)])

    for kwargs in (
        {},
        {"strict_workflows": True},
        {"strict_metadata": True},
        {"strict_workflows": True, "strict_metadata": True},
    ):
        findings = validate(tmp_path, **kwargs)
        idx013 = [f for f in findings if f.code == "IDX013"]
        assert len(idx013) == 1, (kwargs, findings)
        assert idx013[0].severity == "error"
        assert message_fragment in idx013[0].message


@pytest.mark.parametrize(
    ("override", "expected_code"),
    [
        ({"category": ["core-portfolio"]}, "IDX005"),
        ({"status": ["production"]}, "IDX006"),
        ({"timeframe": ["weekly"]}, "IDX-META"),
        ({"difficulty": {"value": "advanced"}}, "IDX-META"),
        (
            {"integrations": [{"id": "x", "type": ["broker"], "requirement": "required"}]},
            "IDX007",
        ),
        (
            {"integrations": [{"id": "x", "type": "broker", "requirement": {"value": "required"}}]},
            "IDX008",
        ),
    ],
)
def test_enum_type_mismatches_report_findings_instead_of_crashing(
    tmp_path: Path, override: dict, expected_code: str
) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", **override)])

    for kwargs in (
        {},
        {"strict_workflows": True},
        {"strict_metadata": True},
        {"strict_workflows": True, "strict_metadata": True},
    ):
        findings = validate(tmp_path, **kwargs)
        assert expected_code in [finding.code for finding in findings]


def test_mixed_type_unknown_verification_keys_report_idx013(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    verification = {**minimal_skill("alpha")["verification"], "unexpected_axis": "passed"}
    verification[1] = "passed"
    write_index(tmp_path, [minimal_skill("alpha", verification=verification)])

    for kwargs in (
        {},
        {"strict_workflows": True},
        {"strict_metadata": True},
        {"strict_workflows": True, "strict_metadata": True},
    ):
        findings = validate(tmp_path, **kwargs)
        assert [finding.code for finding in findings].count("IDX013") == 1


def test_categories_rejects_unhashable_items_without_crashing(tmp_path: Path) -> None:
    import yaml as _yaml

    write_skill(tmp_path, "alpha")
    payload = {
        "schema_version": 1,
        "categories": [
            "market-regime",
            "core-portfolio",
            "dividend-income",
            "swing-opportunity",
            "trade-planning",
            "trade-memory",
            "strategy-research",
            "advanced-satellite",
            {"bad": "meta"},
        ],
        "skills": [minimal_skill("alpha")],
    }
    (tmp_path / "skills-index.yaml").write_text(
        _yaml.safe_dump(payload, sort_keys=False), encoding="utf-8"
    )

    findings = validate(tmp_path, strict_metadata=True)

    assert "IDX011" in codes(findings)


def test_strict_metadata_rejects_unknown_timeframe(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", timeframe="unknown")])
    findings = validate(tmp_path, strict_metadata=True)
    assert any(f.code == "IDX-META" and f.severity == "error" for f in findings)


def test_default_mode_warns_on_unknown_timeframe(tmp_path: Path) -> None:
    write_skill(tmp_path, "alpha")
    write_index(tmp_path, [minimal_skill("alpha", timeframe="unknown")])
    findings = validate(tmp_path)
    assert "IDX-META" in warning_codes(findings)
    assert codes(findings) == []


# ---------------------------------------------------------------------------
# Sanity: missing index file
# ---------------------------------------------------------------------------


def test_missing_index_file(tmp_path: Path) -> None:
    findings = validate(tmp_path)
    assert any(f.code == "IDX-MISSING" for f in findings)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


@pytest.mark.parametrize(
    "invalid_item", [{"Review budget": "before running"}, 7, True, None, [], "", "   "]
)
def test_wf014_rejects_invalid_english_manual_review_items(tmp_path: Path, invalid_item) -> None:
    _setup_minimal_workflow_repo(tmp_path, manual_review=[invalid_item])
    findings = validate(tmp_path, strict_workflows=True)
    assert any(
        f.code == "WF014" and "manual_review[0] must be a non-empty string" in f.message
        for f in findings
    ), findings


@pytest.mark.parametrize("invalid_list", [None, "Review this", {"Review": "this"}])
def test_wf014_rejects_invalid_english_manual_review_collection(
    tmp_path: Path, invalid_list
) -> None:
    _setup_minimal_workflow_repo(tmp_path, manual_review=invalid_list, manual_review_ja=[])
    findings = validate(tmp_path, strict_workflows=True)
    assert any(f.code == "WF014" and "manual_review must be a list" in f.message for f in findings)


def test_wf014_rejects_missing_english_manual_review(tmp_path: Path) -> None:
    import yaml

    _setup_minimal_workflow_repo(tmp_path)
    path = tmp_path / "workflows/sample.yaml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    del wf["manual_review"]
    write_workflow(tmp_path, "sample", wf, localize=False)
    assert any(
        f.code == "WF014" and "manual_review must be a list" in f.message
        for f in validate(tmp_path, strict_workflows=True)
    )


def test_wf014_accepts_quoted_colon_and_rejects_yaml_mapping(tmp_path: Path) -> None:
    import yaml

    _setup_minimal_workflow_repo(tmp_path, manual_review=["Review budget: before running"])
    assert "WF014" not in codes(validate(tmp_path, strict_workflows=True))
    path = tmp_path / "workflows/sample.yaml"
    text = path.read_text(encoding="utf-8")
    # safe_dump quotes this item. Remove just those quotes to reproduce #782.
    assert "'Review budget: before running'" in text
    path.write_text(
        text.replace("'Review budget: before running'", "Review budget: before running"),
        encoding="utf-8",
    )
    assert isinstance(yaml.safe_load(path.read_text(encoding="utf-8"))["manual_review"][0], dict)
    assert any(
        f.code == "WF014" and "manual_review[0]" in f.message
        for f in validate(tmp_path, strict_workflows=True)
    )


def _unit_evidence_repo(root: Path):
    import yaml
    from validate_skills_index import unit_test_inputs_sha256

    write_skill(root, "alpha")
    skill = minimal_skill("alpha")
    skill["verification"]["unit_tests"] = "passed"
    write_index(root, [skill])
    folder = root / "skills/alpha"
    for name in (
        "scripts/main.py",
        "scripts/tests/test_cli.py",
        "scripts/tests/fixtures/report.json",
        "tests/fixtures/nested/rows.jsonl",
        "tests/test_boundary.py",
        "schemas/report.schema.json",
        "requirements.txt",
    ):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("original", encoding="utf-8")

    baseline = root / "docs/dev/production-verification-baseline.yaml"
    baseline.parent.mkdir(parents=True)
    evidence = [
        {"inputs_sha256": unit_test_inputs_sha256(folder)},
        {"command": "python -m pytest skills/alpha/tests"},
        {"assessed_date": "2026-12-19"},
    ]
    override = {"unit_tests": {"value": "passed", "evidence": evidence}}
    baseline.write_text(yaml.safe_dump({"skills": [{"id": "alpha", "overrides": override}]}))
    assert not validate(root, strict_metadata=True)
    return folder, baseline


@pytest.mark.parametrize(
    "name",
    [
        "scripts/main.py",
        "scripts/tests/test_cli.py",
        "scripts/tests/fixtures/report.json",
        "tests/fixtures/nested/rows.jsonl",
        "tests/test_boundary.py",
        "schemas/report.schema.json",
        "requirements.txt",
        "scripts/new.py",
    ],
)
def test_strict_metadata_rejects_changed_unit_inputs(tmp_path, name):
    folder, _ = _unit_evidence_repo(tmp_path)
    (folder / name).write_text("changed", encoding="utf-8")
    assert "IDX016" in codes(validate(tmp_path, strict_metadata=True))
    assert "IDX016" not in codes(validate(tmp_path))


def test_unit_input_rename_and_reset(tmp_path):
    folder, _ = _unit_evidence_repo(tmp_path)
    (folder / "scripts/__pycache__").mkdir()
    (folder / "scripts/__pycache__/main.pyc").write_bytes(b"cache")
    (folder / "tests/fixtures/.DS_Store").write_bytes(b"metadata")
    assert not validate(tmp_path, strict_metadata=True)
    (folder / "scripts/main.py").rename(folder / "scripts/renamed.py")
    assert "IDX016" in codes(validate(tmp_path, strict_metadata=True))
    write_index(tmp_path, [minimal_skill("alpha")])
    assert not validate(tmp_path, strict_metadata=True)


@pytest.mark.parametrize("content", [None, "skills: []", "skills: [invalid]", "skills: ["])
def test_claimed_pass_needs_unit_evidence(tmp_path, content):
    _, baseline = _unit_evidence_repo(tmp_path)
    if content is None:
        baseline.unlink()
    else:
        baseline.write_text(content, encoding="utf-8")
    assert "IDX016" in codes(validate(tmp_path, strict_metadata=True))


@pytest.mark.parametrize("change", ["digest", "date", "command", "duplicate"])
def test_unit_pass_requires_dated_command_and_single_digest(tmp_path, change):
    import yaml

    _, baseline = _unit_evidence_repo(tmp_path)
    data = yaml.safe_load(baseline.read_text())
    evidence = data["skills"][0]["overrides"]["unit_tests"]["evidence"]
    if change == "duplicate":
        evidence.append(evidence[0].copy())
    elif change == "date":
        evidence[2]["assessed_date"] = "2026-02-30"
    elif change == "command":
        evidence[1]["command"] = " "
    else:
        evidence.pop(0)
    baseline.write_text(yaml.safe_dump(data))
    assert "IDX016" in codes(validate(tmp_path, strict_metadata=True))


def _instruction_evidence_repo(root):
    import yaml
    from validate_skills_index import instruction_inputs_sha256

    folder, baseline = _unit_evidence_repo(root)
    skill = minimal_skill("alpha")
    skill["verification"]["instruction_contract"] = "passed"
    write_index(root, [skill])
    for name in ("references/format.md", "assets/sample.json", "scripts/run.sh"):
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("original")
    evidence = [
        {"inputs_sha256": instruction_inputs_sha256(folder)},
        {"assessed_commit": "a" * 40},
        {"command": "python -m pytest skills/alpha/tests"},
        {"assessed_date": "2026-12-20"},
    ]
    data = yaml.safe_load(baseline.read_text())
    data["skills"][0]["overrides"]["instruction_contract"] = {
        "value": "passed",
        "evidence": evidence,
    }
    baseline.write_text(yaml.safe_dump(data))
    assert not validate(root, strict_metadata=True)
    return folder, baseline


@pytest.mark.parametrize(
    "name",
    [
        "SKILL.md",
        "scripts/main.py",
        "scripts/run.sh",
        "scripts/tests/test_cli.py",
        "references/format.md",
        "assets/sample.json",
        "schemas/report.schema.json",
        "requirements.txt",
    ],
)
def test_instruction_evidence_covers_the_delivered_skill_and_tests(tmp_path, name):
    folder, _ = _instruction_evidence_repo(tmp_path)
    path = folder / name
    path.write_text(path.read_text() + "\nchanged\n")
    assert "IDX017" in codes(validate(tmp_path, strict_metadata=True))
    assert "IDX017" not in codes(validate(tmp_path))
    write_index(tmp_path, [minimal_skill("alpha")])
    assert not validate(tmp_path, strict_metadata=True)


def test_instruction_evidence_ignores_local_cache_but_catches_renamed_reference(tmp_path):
    folder, _ = _instruction_evidence_repo(tmp_path)
    (folder / "scripts/__pycache__").mkdir()
    (folder / "scripts/__pycache__/main.pyc").write_bytes(b"cache")
    assert not validate(tmp_path, strict_metadata=True)
    (folder / "references/format.md").rename(folder / "references/new.md")
    assert "IDX017" in codes(validate(tmp_path, strict_metadata=True))


@pytest.mark.parametrize("change", ["commit", "date", "command", "duplicate", "reset", "absent"])
def test_instruction_claim_requires_its_own_dated_evidence(tmp_path, change):
    import yaml

    _, baseline = _instruction_evidence_repo(tmp_path)
    data = yaml.safe_load(baseline.read_text())
    overrides = data["skills"][0]["overrides"]
    evidence = overrides["instruction_contract"]["evidence"]
    if change == "absent":
        del overrides["instruction_contract"]
    elif change == "reset":
        overrides["instruction_contract"]["value"] = "not_verified"
    elif change == "duplicate":
        evidence.append(evidence[0].copy())
    elif change == "commit":
        evidence[1]["assessed_commit"] = "HEAD"
    elif change == "command":
        evidence[2]["command"] = ""
    else:
        evidence[3]["assessed_date"] = "not-a-date"
    baseline.write_text(yaml.safe_dump(data))
    assert "IDX017" in codes(validate(tmp_path, strict_metadata=True))


def _security_evidence_repo(root):
    import yaml
    from validate_skills_index import instruction_inputs_sha256

    folder, baseline = _unit_evidence_repo(root)
    skill = minimal_skill("alpha")
    skill["verification"]["security_review"] = "passed"
    write_index(root, [skill])
    evidence = [
        {"inputs_sha256": instruction_inputs_sha256(folder)},
        {"assessed_commit": "b" * 40},
        {"assessed_date": "2026-12-21"},
        {"collector": "review command"},
        {"reviewed_files": "scripts/main.py"},
        {"reviewer": "fixture"},
    ]
    record = {"security_review": {"value": "passed", "evidence": evidence}}
    baseline.write_text(yaml.safe_dump({"skills": [{"id": "alpha", "overrides": record}]}))
    assert not validate(root, strict_metadata=True)
    return folder, baseline


@pytest.mark.parametrize(
    "name", ["scripts/main.py", "scripts/tests/test_cli.py", "requirements.txt", "SKILL.md"]
)
def test_security_review_drift_requires_refresh_or_reset(tmp_path, name):
    folder, _ = _security_evidence_repo(tmp_path)
    (folder / name).write_text((folder / name).read_text() + "\nchanged\n")
    assert "IDX018" in codes(validate(tmp_path, strict_metadata=True))
    assert "IDX018" not in codes(validate(tmp_path))
    write_index(tmp_path, [minimal_skill("alpha")])
    assert not validate(tmp_path, strict_metadata=True)


@pytest.mark.parametrize(
    "failure",
    [
        "missing",
        "duplicate",
        "no_review",
        "new_scan",
        "no_baseline",
        "bad_date",
        "bad_commit",
        "no_files",
    ],
)
def test_security_review_must_have_unique_evidence(tmp_path, failure):
    import yaml

    _, baseline = _security_evidence_repo(tmp_path)
    data = yaml.safe_load(baseline.read_text())
    evidence = data["skills"][0]["overrides"]["security_review"]["evidence"]
    if failure == "missing":
        evidence.pop(0)
    elif failure == "duplicate":
        evidence.append(evidence[0].copy())
    elif failure == "no_review":
        evidence.pop()
    elif failure == "new_scan":
        evidence[-1] = {"scan": "clean"}
    elif failure == "bad_date":
        evidence[2]["assessed_date"] = "2026-02-30"
    elif failure == "bad_commit":
        evidence[1]["assessed_commit"] = "main"
    elif failure == "no_files":
        evidence.pop(-2)
    else:
        data["skills"].clear()
    baseline.write_text(yaml.safe_dump(data))
    assert "IDX018" in codes(validate(tmp_path, strict_metadata=True))
