import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ISSUE_TEMPLATE_DIR = ROOT / ".github" / "ISSUE_TEMPLATE"
PR_TEMPLATE = ROOT / ".github" / "pull_request_template.md"
PRE_COMMIT_CONFIG = ROOT / ".pre-commit-config.yaml"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"

EXPECTED_FORM_LABELS = {
    "bug_report.yml": ["bug"],
    "skill_improvement.yml": ["enhancement"],
    "workflow_recipe.yml": ["documentation"],
    "real_use_pitfall.yml": ["documentation"],
    "contact_request.yml": ["question"],
}
EXPECTED_CHOOSER_FILES = set(EXPECTED_FORM_LABELS) | {"config.yml"}

FORM_REQUIRED_KEYS = {"name", "description", "title", "labels", "body"}
FORM_ALLOWED_KEYS = FORM_REQUIRED_KEYS | {"assignees"}
BODY_TYPES = {"markdown", "input", "textarea", "dropdown", "checkboxes"}
USER_INPUT_TYPES = BODY_TYPES - {"markdown"}
ITEM_ALLOWED_KEYS = {
    "markdown": {"type", "attributes"},
    "input": {"type", "id", "attributes", "validations"},
    "textarea": {"type", "id", "attributes", "validations"},
    "dropdown": {"type", "id", "attributes", "validations"},
    "checkboxes": {"type", "id", "attributes", "validations"},
}
ATTRIBUTE_ALLOWED_KEYS = {
    "markdown": {"value"},
    "input": {"label", "description", "placeholder", "value"},
    "textarea": {"label", "description", "placeholder", "value", "render"},
    "dropdown": {"label", "description", "multiple", "options"},
    "checkboxes": {"label", "description", "options"},
}
ATTRIBUTE_REQUIRED_KEYS = {
    "markdown": {"value"},
    "input": {"label", "description"},
    "textarea": {"label", "description"},
    "dropdown": {"label", "description", "options"},
    "checkboxes": {"label", "description", "options"},
}
VALIDATION_ALLOWED_KEYS = {"required"}
CHECKBOX_OPTION_ALLOWED_KEYS = {"label", "required"}
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
JAPANESE_TEXT = re.compile(r"[ぁ-んァ-ン一-龯]")

EXPECTED_CONTACT_LINKS = [
    "https://github.com/tradermonty/claude-trading-skills/blob/main/PROJECT_VISION.md",
    "https://tradermonty.github.io/claude-trading-skills/",
]

FMP_PACKAGE_DRIFT_COMMAND = (
    "python3 scripts/package_skills.py --check "
    "--skill pead-screener "
    "--skill earnings-trade-analyzer "
    "--skill ibd-distribution-day-monitor "
    "--skill vcp-screener "
    "--skill parabolic-short-trade-planner "
    "--skill ftd-detector "
    "--skill canslim-screener "
    "--skill macro-regime-detector "
    "--skill market-top-detector "
    "--skill us-undervalued-growth-screener "
    "--skill earnings-calendar "
    "--skill economic-calendar-fetcher "
    "--skill institutional-flow-tracker "
    "--skill cot-contrarian-detector "
    "--skill value-dividend-screener "
    "--skill dividend-growth-pullback-screener "
    "--skill kanchi-dividend-sop "
    "--skill stockbee-20pct-study "
    "--skill stockbee-episodic-pivot-analyzer "
    "--skill stockbee-exhaustion-hammer-screener "
    "--skill stockbee-momentum-burst-screener "
    "--skill stockbee-setup-fluency-trainer "
    "--skill pair-trade-screener "
    "--skill signal-postmortem "
    "--skill technical-analyst "
    "--skill downtrend-duration-analyzer "
    "--skill trader-memory-core "
    "--skill news-reaction-failure-analyzer "
    "--skill options-strategy-advisor "
    "--skill theme-detector"
)


def load_yaml(path: Path) -> object:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def assert_nonblank_string(value: object, context: tuple[object, ...]) -> str:
    assert isinstance(value, str), context
    assert value.strip(), context
    return value


def test_community_guides_are_reachable_from_both_readmes() -> None:
    for filename in ("README.md", "README.ja.md"):
        readme = (ROOT / filename).read_text(encoding="utf-8")
        for guide in ("CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md"):
            assert f"]({guide})" in readme, (filename, guide)
            assert (ROOT / guide).is_file(), guide
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "no financial advice" in guide.lower()
    assert "skills/<skill-name>/requirements.txt" in guide
    assert "contributor-covenant.org/" in (ROOT / "CODE_OF_CONDUCT.md").read_text(encoding="utf-8")


def test_public_contact_request_does_not_solicit_incident_details() -> None:
    form = load_yaml(ISSUE_TEMPLATE_DIR / "contact_request.yml")
    assert {item["type"] for item in form["body"]} == {"markdown", "checkboxes"}
    assert "public" in form["description"].lower()
    for guide in ("CODE_OF_CONDUCT.md", "SECURITY.md"):
        assert "issues/new?template=contact_request.yml" in (ROOT / guide).read_text(
            encoding="utf-8"
        )


def test_issue_template_directory_has_exact_chooser_files() -> None:
    actual_files = {path.name for path in ISSUE_TEMPLATE_DIR.iterdir() if path.is_file()}
    assert actual_files == EXPECTED_CHOOSER_FILES


def test_issue_template_config_has_exact_contact_links() -> None:
    config = load_yaml(ISSUE_TEMPLATE_DIR / "config.yml")

    assert isinstance(config, dict)
    assert set(config) == {"blank_issues_enabled", "contact_links"}
    assert config["blank_issues_enabled"] is False

    contact_links = config["contact_links"]
    assert isinstance(contact_links, list)
    assert [link.get("url") for link in contact_links] == EXPECTED_CONTACT_LINKS
    for index, link in enumerate(contact_links):
        assert isinstance(link, dict), index
        assert set(link) == {"name", "url", "about"}, index
        for key in ("name", "url", "about"):
            value = assert_nonblank_string(link[key], (index, key))
            if key != "url":
                assert JAPANESE_TEXT.search(value), (index, key)


def test_issue_forms_match_github_schema_invariants() -> None:
    form_names: set[str] = set()

    for filename, expected_labels in EXPECTED_FORM_LABELS.items():
        form = load_yaml(ISSUE_TEMPLATE_DIR / filename)
        assert isinstance(form, dict), filename
        assert FORM_REQUIRED_KEYS <= set(form), filename
        assert set(form) <= FORM_ALLOWED_KEYS, (filename, set(form) - FORM_ALLOWED_KEYS)

        name = assert_nonblank_string(form["name"], (filename, "name"))
        description = assert_nonblank_string(form["description"], (filename, "description"))
        title = assert_nonblank_string(form["title"], (filename, "title"))
        assert len(name) <= 64, filename
        assert len(description) <= 200, filename
        assert len(title) <= 256, filename
        assert JAPANESE_TEXT.search(name), (filename, "name")
        assert JAPANESE_TEXT.search(description), (filename, "description")
        assert name not in form_names, (filename, name)
        form_names.add(name)

        assert form["labels"] == expected_labels, filename
        if "assignees" in form:
            assert isinstance(form["assignees"], list), filename
            assert all(isinstance(value, str) for value in form["assignees"]), filename

        body = form["body"]
        assert isinstance(body, list), filename
        assert body, filename
        assert len(body) <= 10, filename
        assert any(item.get("type") in USER_INPUT_TYPES for item in body), filename

        ids: set[str] = set()
        labels: set[str] = set()
        acknowledgement_options: list[str] | None = None

        for index, item in enumerate(body):
            assert isinstance(item, dict), (filename, index)
            item_type = item.get("type")
            assert item_type in BODY_TYPES, (filename, index, item_type)
            assert set(item) <= ITEM_ALLOWED_KEYS[item_type], (
                filename,
                index,
                set(item) - ITEM_ALLOWED_KEYS[item_type],
            )

            attributes = item.get("attributes")
            assert isinstance(attributes, dict), (filename, index, "attributes")
            assert ATTRIBUTE_REQUIRED_KEYS[item_type] <= set(attributes), (
                filename,
                index,
                "required attributes",
            )
            assert set(attributes) <= ATTRIBUTE_ALLOWED_KEYS[item_type], (
                filename,
                index,
                set(attributes) - ATTRIBUTE_ALLOWED_KEYS[item_type],
            )

            if item_type == "markdown":
                assert_nonblank_string(attributes["value"], (filename, index, "value"))
                continue

            item_id = assert_nonblank_string(item.get("id"), (filename, index, "id"))
            assert SAFE_ID.fullmatch(item_id), (filename, item_id)
            assert item_id not in ids, (filename, item_id)
            ids.add(item_id)

            label = assert_nonblank_string(attributes["label"], (filename, item_id, "label"))
            description_text = assert_nonblank_string(
                attributes["description"], (filename, item_id, "description")
            )
            assert label not in labels, (filename, label)
            labels.add(label)
            assert JAPANESE_TEXT.search(label), (filename, item_id, "label")
            assert JAPANESE_TEXT.search(description_text), (
                filename,
                item_id,
                "description",
            )

            validations = item.get("validations", {})
            assert isinstance(validations, dict), (filename, item_id, "validations")
            assert set(validations) <= VALIDATION_ALLOWED_KEYS, (filename, item_id)
            if "required" in validations:
                assert isinstance(validations["required"], bool), (filename, item_id)

            if item_type not in {"dropdown", "checkboxes"}:
                continue

            options = attributes["options"]
            assert isinstance(options, list), (filename, item_id, "options")
            assert options, (filename, item_id, "options")

            if item_type == "dropdown":
                normalized_options: list[str] = []
                for option in options:
                    option_text = assert_nonblank_string(option, (filename, item_id, "option"))
                    assert option_text.casefold() != "none", (filename, item_id)
                    normalized_options.append(option_text)
                assert len(normalized_options) == len(set(normalized_options)), (
                    filename,
                    item_id,
                    "duplicate options",
                )
                continue

            checkbox_labels: list[str] = []
            for option in options:
                assert isinstance(option, dict), (filename, item_id, "option")
                assert set(option) <= CHECKBOX_OPTION_ALLOWED_KEYS, (
                    filename,
                    item_id,
                    set(option) - CHECKBOX_OPTION_ALLOWED_KEYS,
                )
                option_label = assert_nonblank_string(
                    option.get("label"), (filename, item_id, "option label")
                )
                assert JAPANESE_TEXT.search(option_label), (
                    filename,
                    item_id,
                    "option label",
                )
                assert option.get("required") is True, (filename, item_id)
                checkbox_labels.append(option_label)
            assert len(checkbox_labels) == len(set(checkbox_labels)), (
                filename,
                item_id,
                "duplicate options",
            )
            if item_id == "acknowledgements":
                acknowledgement_options = checkbox_labels

        assert acknowledgement_options is not None, filename
        acknowledgements = " ".join(acknowledgement_options).casefold()
        for phrase in ("secret", "api key", "personal", "financial advice"):
            assert phrase in acknowledgements, (filename, phrase)
        assert "broker execution" in acknowledgements, filename


def test_pull_request_template_matches_local_and_ci_gates() -> None:
    template = PR_TEMPLATE.read_text(encoding="utf-8")

    required_commands = [
        "python3.11 -m pytest",
        "bash scripts/run_all_tests.sh",
        "ruff check skills/ scripts/",
        "ruff format --check skills/ scripts/",
        "codespell --toml pyproject.toml skills/ scripts/",
        "pre-commit run --all-files",
        "git diff --check",
        "python3 scripts/validate_skills_index.py",
        "python3 scripts/validate_skills_index.py --strict-workflows",
        "python3 scripts/validate_skills_index.py --strict-metadata",
        "python3 scripts/validate_skillsets.py",
        "python3 scripts/generate_skill_docs.py --check",
        "python3 scripts/generate_workflow_docs.py --check",
        "python3 scripts/generate_skillset_docs.py --check",
        "python3 scripts/generate_catalog_from_index.py --check",
        "python3 scripts/check_skill_catalog.py",
        "python3 skills/trading-skills-navigator/scripts/build_snapshot.py --check",
        "python3 scripts/generate_fmp_client.py --check",
        "python3 scripts/check_package_drift_for_changed_skills.py",
        FMP_PACKAGE_DRIFT_COMMAND,
        "python3 scripts/check_provider_contracts.py check",
    ]
    for command in required_commands:
        assert command in template, command

    required_phrases = [
        "Local validation / ローカル検証",
        "CI and generated-artifact gates / CI・生成物ゲート",
        "N/A",
        "EN and JA",
        ".skill",
        "financial advice",
        "broker execution",
        "secrets",
        "personal information",
        "金融助言",
        "個人情報",
    ]
    for phrase in required_phrases:
        assert phrase in template, phrase

    assert "README/catalog output" not in template
    assert "README/CLAUDE catalog output" in template
    assert "Website EN/JA skill catalogs" in template


def test_website_skill_catalog_guard_is_wired_to_pre_commit_and_metadata_ci() -> None:
    config = load_yaml(PRE_COMMIT_CONFIG)
    assert isinstance(config, dict)
    repos = config.get("repos")
    assert isinstance(repos, list)
    local = next(repo for repo in repos if repo.get("repo") == "local")
    hooks = local.get("hooks")
    assert isinstance(hooks, list)
    hook = next(item for item in hooks if item.get("id") == "website-skill-catalog-check")

    assert hook.get("entry") == "python3 scripts/check_skill_catalog.py"
    assert hook.get("pass_filenames") is False
    files = hook.get("files")
    assert isinstance(files, str)
    pattern = re.compile(files)
    for path in (
        "skills-index.yaml",
        "scripts/check_skill_catalog.py",
        "docs/en/skill-catalog.md",
        "docs/ja/skill-catalog.md",
    ):
        assert pattern.fullmatch(path), path

    workflow = load_yaml(CI_WORKFLOW)
    assert isinstance(workflow, dict)
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict)
    metadata = jobs.get("metadata")
    assert isinstance(metadata, dict)
    steps = metadata.get("steps")
    assert isinstance(steps, list)
    matching_steps = [
        step
        for step in steps
        if step.get("run") == "python3 scripts/generate_catalog_from_index.py --check"
    ]
    assert len(matching_steps) == 1
    assert matching_steps[0].get("name") == "README catalog drift check"


def test_fmp_package_drift_ci_step_matches_constant() -> None:
    workflow = load_yaml(CI_WORKFLOW)
    assert isinstance(workflow, dict)
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict)
    metadata = jobs.get("metadata")
    assert isinstance(metadata, dict)
    steps = metadata.get("steps")
    assert isinstance(steps, list)
    # CI checks every skill's package (issue #503), a superset of the pre-commit
    # hook's FMP skill list.
    matching_steps = [
        step for step in steps if step.get("name") == "Skill package drift check (all skills)"
    ]
    assert len(matching_steps) == 1
    assert matching_steps[0].get("run") == "python3 scripts/package_skills.py --check"


def test_fmp_package_drift_pre_commit_hook_matches_constant() -> None:
    config = load_yaml(PRE_COMMIT_CONFIG)
    assert isinstance(config, dict)
    repos = config.get("repos")
    assert isinstance(repos, list)
    local = next(repo for repo in repos if repo.get("repo") == "local")
    hooks = local.get("hooks")
    assert isinstance(hooks, list)

    skills = FMP_PACKAGE_DRIFT_COMMAND.split("--skill ")[1:]
    skills = [s.strip() for s in skills]
    assert skills  # sanity: parsed at least one skill name

    package_hook = next(h for h in hooks if h.get("id") == "fmp-package-drift")
    assert package_hook.get("entry") == FMP_PACKAGE_DRIFT_COMMAND
    package_files = package_hook.get("files")
    assert isinstance(package_files, str)
    for skill in skills:
        assert re.search(package_files, f"skills/{skill}/SKILL.md"), skill
        assert re.search(package_files, f"skill-packages/{skill}.skill"), skill

    client_hook = next(h for h in hooks if h.get("id") == "fmp-client-drift")
    client_files = client_hook.get("files")
    assert isinstance(client_files, str)
    for skill in skills:
        assert re.search(client_files, f"skills/{skill}/scripts/fmp_client.py"), skill
        assert re.search(client_files, f"skills/{skill}/scripts/_fmp_compat.py"), skill
