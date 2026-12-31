"""Skill layout, registration and committed-example contracts."""

import json
import re
import tempfile
from pathlib import Path

import build_examples
import journal_fixtures as jf
import journal_model as model

SKILL = Path(__file__).resolve().parents[2]
REPO = SKILL.parents[1]
EXAMPLES = SKILL / "assets" / "examples"


def test_layout_files_exist():
    for rel in (
        "SKILL.md",
        "requirements.txt",
        "assets/event-template.json",
        "references/event-schema.md",
        "references/counting-rules.md",
        "references/holdout-protection.md",
        "references/rejection-taxonomy.md",
        "references/views-schema.md",
        "scripts/journal.py",
        "assets/examples/ten-variant/events.jsonl",
        "assets/examples/ten-variant/expected/snapshot.json",
        "assets/examples/ten-variant/expected/snapshot.md",
        "assets/examples/ten-variant/expected/diff.json",
        "assets/examples/ten-variant/expected/diff.md",
    ):
        assert (SKILL / rel).is_file(), rel


def test_requirements_stdlib_marker():
    assert (SKILL / "requirements.txt").read_text().startswith("# stdlib-only")


def test_skill_md_frontmatter():
    text = (SKILL / "SKILL.md").read_text()
    match = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", text)
    assert match and match.group(1) == "strategy-research-journal"
    assert "never authorizes trading" in match.group(2)
    assert "trader-memory-core" in match.group(2)


def test_skill_md_states_what_arrives_next():
    text = (SKILL / "SKILL.md").read_text()
    assert "Arrives in a later increment" in text
    assert "export-ledger" in text and "strategy_trial_ledger" in text
    assert "quant-method-selector" in text and "discovery ledger" in text
    assert "not statistically independent" in text


def test_every_event_template_is_valid():
    template = json.loads((SKILL / "assets" / "event-template.json").read_text())
    assert set(template["events"]) == set(model.SPECS) - {"journal_initialized"}
    for name, raw in template["events"].items():
        core = model.normalize_event(
            raw, capture="retrospective_import", recorded_at="2026-07-01T00:00:00Z"
        )
        assert core["type"] == name


def test_examples_regenerate_byte_identical():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_examples.build_all(root)
        for path in sorted((root / "ten-variant").rglob("*")):
            if path.is_file():
                rel = path.relative_to(root)
                assert (EXAMPLES / rel).read_bytes() == path.read_bytes(), str(rel)
        committed = sorted(
            p.relative_to(EXAMPLES) for p in (EXAMPLES / "ten-variant").rglob("*") if p.is_file()
        )
        built = sorted(
            p.relative_to(root) for p in (root / "ten-variant").rglob("*") if p.is_file()
        )
        assert committed == built


def test_example_journal_is_readable_in_place_without_a_lock_file():
    import journal_store as store

    before = sorted(p.name for p in (EXAMPLES / "ten-variant").iterdir())
    journal = store.read_journal(str(EXAMPLES / "ten-variant"))
    assert journal.torn is None and len(journal.events) == len(jf.ten_variant()) + 1
    assert sorted(p.name for p in (EXAMPLES / "ten-variant").iterdir()) == before


def test_example_expected_outputs_match_the_story():
    snap = json.loads((EXAMPLES / "ten-variant" / "expected" / "snapshot.json").read_text())
    counts = snap["families"][0]["counts"]
    assert counts["scored_trials"] == 10 and counts["attempted_runs"] == 11
    assert counts["exact_replays"] == 1 and counts["discarded_variants"] == 9
    assert sum(snap["rejection_summary"]["by_category"].values()) == 9


def test_skills_index_entry():
    text = (REPO / "skills-index.yaml").read_text()
    block = re.search(r"- id: strategy-research-journal\n(.*?)(?=\n- id: )", text, re.S)
    assert block, "strategy-research-journal missing from skills-index.yaml"
    body = block.group(1)
    assert "category: strategy-research" in body and "status: beta" in body
    assert "type: workflow_step" in body and "timeframe: research" in body
    assert body.split("  workflows:\n")[-1].strip() == "- research-shadow-monitoring"


def test_only_offline_shadow_workflow_uses_journal():
    linked = {
        path.stem
        for path in (REPO / "workflows").glob("*.yaml")
        if "strategy-research-journal" in path.read_text()
    }
    assert linked == {"research-shadow-monitoring"}
    shadow = (REPO / "workflows" / "research-shadow-monitoring.yaml").read_text()
    assert "api_profile: no-api-basic" in shadow
    assert "journal_destination: strategy-research-journal" in shadow


def test_guides_exist_in_both_languages():
    for lang in ("en", "ja"):
        guide = REPO / "docs" / lang / "skills" / "strategy-research-journal.md"
        assert guide.is_file()
        text = guide.read_text()
        assert "generated: false" in text and "nav_order: 106" in text


def test_pyproject_lists_this_test_path():
    assert "skills/strategy-research-journal/scripts/tests" in (REPO / "pyproject.toml").read_text()
