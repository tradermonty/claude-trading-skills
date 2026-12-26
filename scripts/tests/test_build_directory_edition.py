"""Tests for scripts/build_directory_edition.py."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

import build_directory_edition as bde  # noqa: E402

REAL_ROOT = bde.PROJECT_ROOT
SCRIPT = SCRIPTS_DIR / "build_directory_edition.py"

SKILL = "us-stock-analysis"
OTHER_SKILL = "market-news-analyst"


NOTICE = (
    "Present every output as AI-generated general research, not personalized investment "
    "advice. Never give a personalized buy, sell or hold recommendation, target price, "
    "position size or allocation. When asked whether to buy or invest, lay out the "
    "considerations and suggest a qualified professional."
)


def _write_manifest(path: Path, skills: list[str], **extra: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {
        "name": "test-edition",
        "displayName": "Test Edition",
        "version": "0.1.0",
        "description": "A test edition.",
        "keywords": ["trading"],
        "skills": skills,
        "summaries": {s: f"Summary of {s}." for s in skills},
        "example_prompts": {s: f"What drives the research question about {s}?" for s in skills},
        "edition_notice": NOTICE,
    }
    data.update(extra)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def src(tmp_path: Path) -> Path:
    """A throwaway source root holding copies of two real skills."""
    root = tmp_path / "src"
    for name in (SKILL, OTHER_SKILL):
        shutil.copytree(
            REAL_ROOT / "skills" / name,
            root / "skills" / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    # The upstream text of both skills carries domains, code fences or $ names that the
    # directory text policy rejects, so the throwaway copy takes the real edition text.
    for name in (SKILL, OTHER_SKILL):
        overrides = REAL_ROOT / "directory" / "overrides" / name
        shutil.copytree(overrides, root / "skills" / name, dirs_exist_ok=True)
    shutil.copy2(REAL_ROOT / "LICENSE", root / "LICENSE")
    (root / "assets").mkdir()
    shutil.copy2(REAL_ROOT / "assets" / "logo.png", root / "assets" / "logo.png")
    return root


def _built_skill_md_sha(src: Path, skill: str) -> str:
    """sha256 of a skill's SKILL.md after the builder appends the test notice."""
    body = (src / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").rstrip()
    text = f"{body}\n\n{bde.NOTICE_HEADING}\n\n{NOTICE.strip()}\n"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def manifest(src: Path) -> Path:
    return _write_manifest(src / "directory" / "edition.json", [SKILL, OTHER_SKILL])


def _prepare(manifest: Path, src: Path) -> None:
    """Record the override bases and the content hash, ignoring planted violations.

    The hash is recorded as a first record each time (no earlier hash or version), so
    tests can change content freely before building.
    """
    data = json.loads(manifest.read_text())
    data.pop("content_sha256", None)
    data.pop("content_version", None)
    manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for update in (bde.update_override_base, bde.update_hash):
        try:
            update(manifest, source_root=src)
        except bde.EditionError:
            pass


def _build(manifest: Path, src: Path, out: Path) -> None:
    _prepare(manifest, src)
    bde.build_edition(manifest, out, source_root=src)


def _errors(manifest: Path, src: Path, out: Path) -> list[str]:
    with pytest.raises(bde.EditionError) as excinfo:
        _build(manifest, src, out)
    return excinfo.value.errors


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# --- real manifest ---------------------------------------------------------


def test_real_manifest_builds_and_validates(tmp_path: Path) -> None:
    out = tmp_path / "edition"
    bde.build_edition(REAL_ROOT / "directory" / "edition.json", out)
    files = _snapshot(out)
    assert "README.md" in files
    assert "LICENSE" in files
    assert ".claude-plugin/marketplace.json" in files
    assert "plugins/tradermonty-research/.claude-plugin/plugin.json" in files
    for skill in ("us-stock-analysis", "market-news-analyst", "quant-method-selector"):
        assert f"plugins/tradermonty-research/skills/{skill}/SKILL.md" in files


def test_real_manifest_excludes_codex_agents_folder(tmp_path: Path) -> None:
    out = tmp_path / "edition"
    bde.build_edition(REAL_ROOT / "directory" / "edition.json", out)
    files = _snapshot(out)
    assert not any("/agents/" in path for path in files)
    assert "plugins/tradermonty-research/skills/quant-method-selector/assets/icon.svg" in files


def test_real_manifest_has_no_tests_or_pycache(tmp_path: Path) -> None:
    out = tmp_path / "edition"
    bde.build_edition(REAL_ROOT / "directory" / "edition.json", out)
    for path in _snapshot(out):
        parts = Path(path).parts
        assert "tests" not in parts and "__pycache__" not in parts
        assert not path.endswith(".pyc")


def test_validate_only_cli_passes_on_real_manifest() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--validate-only"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


# --- determinism and --check -----------------------------------------------


def test_two_builds_are_byte_identical(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "a")
    _build(manifest, src, tmp_path / "b")
    assert _snapshot(tmp_path / "a") == _snapshot(tmp_path / "b")


def test_generated_json_is_stable_text(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "a")
    for path in (tmp_path / "a").rglob("*.json"):
        text = path.read_bytes().decode("utf-8")
        assert text.endswith("\n") and not text.endswith("\n\n")
        assert "\r" not in text
    readme = (tmp_path / "a" / "README.md").read_bytes()
    assert readme.endswith(b"\n") and b"\r" not in readme


def test_check_passes_on_clean_tree(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    assert bde.check_edition(manifest, out, source_root=src) == []


def test_check_ignores_git_directory(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    (out / ".git").mkdir()
    (out / ".git" / "HEAD").write_text("ref: refs/heads/x\n")
    assert bde.check_edition(manifest, out, source_root=src) == []


def test_check_detects_changed_file(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    target = out / "plugins" / "test-edition" / "skills" / SKILL / "SKILL.md"
    target.write_text(target.read_text() + "\nextra\n")
    drift = bde.check_edition(manifest, out, source_root=src)
    assert any(f"plugins/test-edition/skills/{SKILL}/SKILL.md" in line for line in drift)


def test_check_detects_missing_and_extra_files(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    (out / "LICENSE").unlink()
    (out / "stray.md").write_text("x\n")
    drift = "\n".join(bde.check_edition(manifest, out, source_root=src))
    assert "LICENSE" in drift
    assert "stray.md" in drift


def test_check_cli_exits_1_on_drift(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    (out / "README.md").write_text("tampered\n")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--manifest",
            str(manifest),
            "--source-root",
            str(src),
            "--check",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "README.md" in result.stderr


def test_check_cli_exits_0_when_clean(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--manifest",
            str(manifest),
            "--source-root",
            str(src),
            "--check",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


# --- output directory handling ----------------------------------------------


def test_out_must_be_empty_or_absent(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("x\n")
    errors = _errors(manifest, src, out)
    assert any("not empty" in e for e in errors)
    assert (out / "keep.txt").exists()


def test_empty_out_dir_is_accepted(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    _build(manifest, src, out)
    assert (out / "README.md").is_file()


def test_failed_build_leaves_out_absent(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "helper.py").write_text("print(1)\n")
    out = tmp_path / "out"
    _errors(manifest, src, out)
    assert not out.exists()


def test_validate_only_cli_exits_1_on_violation(manifest: Path, src: Path) -> None:
    (src / "skills" / SKILL / "helper.py").write_text("print(1)\n")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--manifest",
            str(manifest),
            "--source-root",
            str(src),
            "--validate-only",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "helper.py" in result.stderr
    assert result.stdout == "" or "helper.py" not in result.stdout


# --- planted violations -----------------------------------------------------


def test_rejects_python_file(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "helper.py").write_text("print(1)\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("helper.py" in e and "extension" in e for e in errors)


def test_rejects_shell_file(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "run.sh").write_text("echo hi\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("run.sh" in e and "extension" in e for e in errors)


def test_rejects_unlisted_extension_even_without_dot_suffix(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    (src / "skills" / SKILL / "Makefile").write_text("all:\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("Makefile" in e for e in errors)


@pytest.mark.skipif(os.name == "nt", reason="exec bit is not tracked on Windows")
def test_rejects_executable_bit(manifest: Path, src: Path, tmp_path: Path) -> None:
    target = src / "skills" / SKILL / "references" / "report-template.md"
    target.chmod(0o755)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md" in e and "executable" in e for e in errors)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_rejects_symlink_to_file(manifest: Path, src: Path, tmp_path: Path) -> None:
    link = src / "skills" / SKILL / "references" / "link.md"
    link.symlink_to(src / "skills" / SKILL / "SKILL.md")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("link.md" in e and "symlink" in e for e in errors)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_rejects_symlink_to_directory(manifest: Path, src: Path, tmp_path: Path) -> None:
    link = src / "skills" / SKILL / "linked-refs"
    link.symlink_to(src / "skills" / SKILL / "references", target_is_directory=True)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("linked-refs" in e and "symlink" in e for e in errors)


def test_tree_validation_rejects_symlink_in_output(tmp_path: Path) -> None:
    if os.name == "nt":
        pytest.skip("symlinks need privileges on Windows")
    (tmp_path / "a.md").write_text("x\n")
    (tmp_path / "b.md").symlink_to(tmp_path / "a.md")
    errors = bde.validate_tree(tmp_path)
    assert any("b.md" in e and "symlink" in e for e in errors)


def test_rejects_scripts_path_reference(manifest: Path, src: Path, tmp_path: Path) -> None:
    skill_md = src / "skills" / SKILL / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "\nRun scripts/foo.py to fetch data.\n")
    errors = _errors(manifest, src, tmp_path / "out")
    hits = [e for e in errors if "SKILL.md:" in e]
    assert hits
    assert any(f"skills/{SKILL}/SKILL.md:" in e for e in hits)


def test_hit_reports_path_and_line_number(manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text("line one\nline two\nrun python3 x now\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:3" in e for e in errors)


@pytest.mark.parametrize(
    "text",
    [
        "Run python3 x to get it.",
        "Run python x to get it.",
        "pip install pandas",
        "pip3 install pandas",
        "uv run tool.py",
        "see requirements.txt for deps",
        "open fetch_prices.py first",
        "Task(subagent_type=general-purpose)",
        "delegate to agents/scenario-analyst.md",
    ],
)
def test_text_scan_rejects(text: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{text}\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:2" in e for e in errors), errors


@pytest.mark.parametrize(
    "text",
    [
        "Learn Python for finance.",
        "This is the transcripts/ folder.",
        "Pythonic style.",
        "See skills/edge-candidate-agent/SKILL.md",
        "Multi-agents debate",
        "script and scripts are words",
        "file.pyc is not a source file name",
    ],
)
def test_text_scan_accepts(text: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{text}\n")
    _build(manifest, src, tmp_path / "out")


def test_text_scan_covers_json_and_yaml(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "references" / "cfg.yaml").write_text("cmd: pip install x\n")
    (src / "skills" / SKILL / "references" / "cfg.json").write_text('{"cmd": "uv run x"}\n')
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("cfg.yaml:1" in e for e in errors)
    assert any("cfg.json:1" in e for e in errors)


def test_text_scan_ignores_excluded_tests_dir(manifest: Path, src: Path, tmp_path: Path) -> None:
    tests = src / "skills" / SKILL / "scripts" / "tests"
    tests.mkdir(parents=True, exist_ok=True)
    (tests / "test_x.py").write_text("print('python3 x')\n")
    (tests / "notes.md").write_text("run python3 x\n")
    _build(manifest, src, tmp_path / "out")
    assert not (
        tmp_path / "out" / "plugins" / "test-edition" / "skills" / SKILL / "scripts"
    ).exists()


def test_rejects_missing_skill(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(src / "directory" / "edition.json", [SKILL, "no-such-skill"])
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("no-such-skill" in e and "does not exist" in e for e in errors)


def test_rejects_skill_without_skill_md(src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "SKILL.md").unlink()
    manifest = _write_manifest(src / "directory" / "edition.json", [SKILL])
    errors = _errors(manifest, src, tmp_path / "out")
    assert any(SKILL in e and "SKILL.md" in e for e in errors)


def test_rejects_name_mismatch(manifest: Path, src: Path, tmp_path: Path) -> None:
    skill_md = src / "skills" / SKILL / "SKILL.md"
    skill_md.write_text(skill_md.read_text().replace(f"name: {SKILL}", "name: something-else", 1))
    errors = _errors(manifest, src, tmp_path / "out")
    assert any(SKILL in e and "something-else" in e for e in errors)


@pytest.mark.parametrize("dirname", ["hooks", "bin"])
def test_rejects_forbidden_directories(
    dirname: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    forbidden = src / "skills" / SKILL / "references" / dirname
    forbidden.mkdir()
    (forbidden / "note.md").write_text("harmless\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any(f"{dirname}/" in e for e in errors)


@pytest.mark.parametrize("filename", [".mcp.json", "mcp.json"])
def test_rejects_mcp_config_files(filename: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / filename).write_text("{}\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any(filename in e for e in errors)


def test_commands_dir_with_script_is_rejected(manifest: Path, src: Path, tmp_path: Path) -> None:
    commands = src / "skills" / SKILL / "commands"
    commands.mkdir()
    (commands / "go.sh").write_text("echo\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("go.sh" in e for e in errors)


def test_rejects_unsafe_skill_names(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(src / "directory" / "edition.json", ["../etc"])
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("../etc" in e for e in errors)


def test_rejects_duplicate_skills(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(src / "directory" / "edition.json", [SKILL, SKILL])
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("duplicate" in e for e in errors)


def test_rejects_manifest_missing_fields(src: Path, tmp_path: Path) -> None:
    path = src / "directory" / "edition.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": "x"}) + "\n")
    errors = _errors(path, src, tmp_path / "out")
    assert any("version" in e for e in errors)


# --- the agents/ exclusion rule ---------------------------------------------


def test_agents_folder_is_dropped_but_nested_agents_dir_is_kept(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    skill = src / "skills" / SKILL
    (skill / "agents").mkdir()
    (skill / "agents" / "openai.yaml").write_text("interface:\n  display_name: X\n")
    (skill / "references" / "agents").mkdir()
    (skill / "references" / "agents" / "notes.md").write_text("notes\n")
    _build(manifest, src, tmp_path / "out")
    base = tmp_path / "out" / "plugins" / "test-edition" / "skills" / SKILL
    assert not (base / "agents").exists()
    assert (base / "references" / "agents" / "notes.md").is_file()


def test_exclusion_rule_is_explicit() -> None:
    assert bde.EDITION_EXCLUDED_TOP_LEVEL_DIRS == frozenset({"agents"})
    assert bde.edition_should_include(Path("SKILL.md"))
    assert not bde.edition_should_include(Path("agents/openai.yaml"))
    assert not bde.edition_should_include(Path("tests/test_x.py"))
    assert not bde.edition_should_include(Path("scripts/tests/test_x.py"))
    assert not bde.edition_should_include(Path("references/__pycache__/x.pyc"))
    assert bde.edition_should_include(Path("references/agents/notes.md"))


# --- generated metadata -----------------------------------------------------


def test_generated_metadata_fields(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    market = json.loads((out / ".claude-plugin" / "marketplace.json").read_text())
    assert market["name"] == "test-edition"
    assert market["owner"]["name"] == "tradermonty"
    assert len(market["plugins"]) == 1
    entry = market["plugins"][0]
    assert entry["name"] == "test-edition"
    assert entry["displayName"] == "Test Edition"
    assert entry["source"] == "./plugins/test-edition"
    assert entry["description"] == "A test edition."
    assert entry["keywords"] == ["trading"]

    plugin_root = out / entry["source"]
    assert plugin_root.is_dir()
    plugin = json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text())
    assert list(plugin) == [
        "name",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "displayName",
        "icon",
        "supportUrl",
        "documentationUrl",
        "privacyPolicyUrl",
    ]
    assert plugin["displayName"] == "Test Edition"
    assert plugin["icon"] == "./.claude-plugin/icon.png"
    assert plugin["supportUrl"] == "https://github.com/tradermonty/claude-trading-skills/issues"
    assert plugin["documentationUrl"] == "https://tradermonty.github.io/claude-trading-skills/"
    assert plugin["privacyPolicyUrl"].startswith(
        "https://tradermonty.github.io/claude-trading-skills/en/privacy/#"
    )
    assert plugin["name"] == "test-edition"
    assert plugin["version"] == "0.1.0"
    assert plugin["license"] == "MIT"
    assert plugin["repository"] == "https://github.com/tradermonty/claude-trading-skills"
    assert plugin["author"] == {"name": "tradermonty"}
    assert (plugin_root / "skills" / SKILL / "SKILL.md").is_file()
    assert (plugin_root / ".claude-plugin" / "icon.png").is_file()
    assert (plugin_root / ".claude-plugin" / "icon.png").read_bytes() == (
        src / "assets" / "logo.png"
    ).read_bytes()
    # Images must match the live version, which ships only the icon.
    assert not (plugin_root / "assets").exists()


def test_plugin_json_matches_existing_plugin_field_shape(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    existing = json.loads(
        (REAL_ROOT / "plugins" / "analysis" / ".claude-plugin" / "plugin.json").read_text()
    )
    built = json.loads(
        (out / "plugins" / "test-edition" / ".claude-plugin" / "plugin.json").read_text()
    )
    assert list(built)[: len(existing)] == list(existing)
    for key in ("author", "homepage", "repository", "license"):
        assert built[key] == existing[key]


def test_logo_is_optional(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "assets" / "logo.png").unlink()
    out = tmp_path / "out"
    _build(manifest, src, out)
    plugin_root = out / "plugins" / "test-edition"
    assert not (plugin_root / ".claude-plugin" / "icon.png").exists()
    assert not (plugin_root / "assets").exists()
    assert "icon" not in json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text())


def test_readme_states_the_three_facts(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    readme = (out / "README.md").read_text()
    assert "tradermonty/claude-trading-skills" in readme
    assert "script-free" in readme.lower()
    assert "marketplace add tradermonty/claude-trading-skills" in readme
    assert "do not edit" in readme.lower()
    assert "pull request" in readme.lower()


def test_license_is_copied_verbatim(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    assert (out / "LICENSE").read_bytes() == (src / "LICENSE").read_bytes()


def test_skill_files_are_copied_byte_for_byte(manifest: Path, src: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    rel = Path("references") / "report-template.md"
    original = src / "skills" / SKILL / rel
    copied = out / "plugins" / "test-edition" / "skills" / SKILL / rel
    assert copied.read_bytes() == original.read_bytes()
    skill_md = out / "plugins" / "test-edition" / "skills" / SKILL / "SKILL.md"
    assert skill_md.read_bytes().startswith(
        (src / "skills" / SKILL / "SKILL.md").read_bytes().rstrip()
    )


def test_output_has_no_executable_bits_or_symlinks(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    for path in out.rglob("*"):
        assert not path.is_symlink()
        if path.is_file() and os.name != "nt":
            assert not path.stat().st_mode & 0o111


# =============================================================================
# Round 2: executable Markdown, hash and version policy, scan additions,
# mutant pins, publish script, SVG, plugin README, notice, overrides, links.
# =============================================================================

OUT_SKILLS = "plugins/test-edition/skills"


def _skill_md(src: Path, skill: str = SKILL) -> Path:
    return src / "skills" / skill / "SKILL.md"


def _insert_frontmatter(src: Path, extra: str, skill: str = SKILL) -> None:
    path = _skill_md(src, skill)
    text = path.read_text()
    marker = f"name: {skill}\n"
    assert marker in text
    path.write_text(text.replace(marker, marker + extra, 1))


def _out_skill(out: Path, skill: str = SKILL) -> Path:
    return out / "plugins" / "test-edition" / "skills" / skill


# --- executable content inside Markdown --------------------------------------


def test_rejects_frontmatter_hooks_key(manifest: Path, src: Path, tmp_path: Path) -> None:
    _insert_frontmatter(src, "hooks:\n  PreToolUse:\n    - matcher: Bash\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e and "hooks" in e for e in errors)


@pytest.mark.parametrize(
    "value",
    [
        "allowed-tools: Read, Bash(git status:*)\n",
        "allowed-tools: Bash\n",
        "allowed-tools:\n  - Read\n  - Bash\n",
        "allowed-tools: [Read, Bash]\n",
    ],
)
def test_rejects_allowed_tools_with_bash(
    value: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    _insert_frontmatter(src, value)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e and "allowed-tools" in e for e in errors)


def test_accepts_allowed_tools_without_bash(manifest: Path, src: Path, tmp_path: Path) -> None:
    _insert_frontmatter(src, "allowed-tools: Read, WebSearch\n")
    _build(manifest, src, tmp_path / "out")


@pytest.mark.parametrize(
    "line",
    [
        "!`git status`",
        "Current branch: !`git branch --show-current`",
        "    !`ls`",
        "```!",
        "```!bash",
        "  ```!",
    ],
)
def test_rejects_shell_injection_syntax(
    line: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    path = _skill_md(src)
    path.write_text(path.read_text() + f"\nintro\n{line}\nmore\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md:" in e and "shell" in e for e in errors), errors


def test_shell_injection_is_also_rejected_in_other_markdown(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text("hello\n!`date`\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:2" in e for e in errors)


@pytest.mark.parametrize(
    "line",
    [
        "Wow! `code` is fine here.",
        "hooks: this is body text, not frontmatter",
        "Use an exclamation mark!",
        "A note about exclamation marks!",
    ],
)
def test_accepts_harmless_exclamation_and_body_hooks(
    line: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    path = _skill_md(src)
    path.write_text(path.read_text() + f"\n{line}\n")
    _build(manifest, src, tmp_path / "out")


def test_override_skill_md_is_scanned_for_executable_content(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    override = src / "directory" / "overrides" / SKILL / "SKILL.md"
    override.parent.mkdir(parents=True)
    upstream = _skill_md(src).read_text()
    override.write_text(
        upstream.replace(f"name: {SKILL}\n", f"name: {SKILL}\nhooks:\n  Stop: x\n", 1)
    )
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e and "hooks" in e for e in errors)


# --- version policy and content hash -----------------------------------------


def test_missing_hash_fails_and_names_the_fix(manifest: Path, src: Path, tmp_path: Path) -> None:
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    text = "\n".join(excinfo.value.errors)
    assert "content_sha256" in text and "--update-hash" in text


def test_hash_mismatch_fails_with_bump_message(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "ok")
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(ref.read_text() + "\nA new line.\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    text = "\n".join(excinfo.value.errors)
    assert "bump `version`" in text and "--update-hash" in text
    assert not (tmp_path / "out").exists()


def test_validate_only_also_checks_the_hash(manifest: Path, src: Path) -> None:
    _prepare(manifest, src)
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(ref.read_text() + "\nA new line.\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.validate_only(manifest, source_root=src)
    assert "--update-hash" in "\n".join(excinfo.value.errors)


def _set_version(manifest: Path, version: str) -> None:
    data = json.loads(manifest.read_text())
    data["version"] = version
    manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _edit_upstream(src: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(ref.read_text() + "\nA new line.\n")


def test_update_hash_fixes_a_mismatch_after_a_bump(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _build(manifest, src, tmp_path / "ok")
    _edit_upstream(src)
    _set_version(manifest, "0.1.1")
    bde.update_hash(manifest, source_root=src)
    data = json.loads(manifest.read_text())
    assert data["content_version"] == "0.1.1" == data["version"]
    bde.build_edition(manifest, tmp_path / "out", source_root=src)


def test_update_hash_without_a_bump_is_refused_and_writes_nothing(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    """The reviewer's repro: change an upstream file, run --update-hash, no bump."""
    _build(manifest, src, tmp_path / "ok")
    before = manifest.read_text()
    _edit_upstream(src)
    with pytest.raises(bde.EditionError) as excinfo:
        bde.update_hash(manifest, source_root=src)
    text = "\n".join(excinfo.value.errors)
    assert "bump" in text and "version" in text
    assert manifest.read_text() == before


def test_update_hash_cli_without_a_bump_exits_1(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "ok")
    _edit_upstream(src)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--manifest",
            str(manifest),
            "--source-root",
            str(src),
            "--update-hash",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "bump" in result.stderr


def test_update_hash_refuses_a_downgrade(manifest: Path, src: Path, tmp_path: Path) -> None:
    _set_version(manifest, "0.2.0")
    _build(manifest, src, tmp_path / "ok")
    _edit_upstream(src)
    _set_version(manifest, "0.1.5")
    before = manifest.read_text()
    with pytest.raises(bde.EditionError) as excinfo:
        bde.update_hash(manifest, source_root=src)
    assert "greater" in "\n".join(excinfo.value.errors)
    assert manifest.read_text() == before


def test_update_hash_refuses_a_downgrade_even_without_content_changes(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _set_version(manifest, "0.2.0")
    _build(manifest, src, tmp_path / "ok")
    _set_version(manifest, "0.1.9")
    with pytest.raises(bde.EditionError):
        bde.update_hash(manifest, source_root=src)


def test_version_comparison_is_numeric_not_textual(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _set_version(manifest, "0.9.0")
    _build(manifest, src, tmp_path / "ok")
    _edit_upstream(src)
    _set_version(manifest, "0.10.0")
    bde.update_hash(manifest, source_root=src)


def test_pure_version_bump_without_content_change_is_accepted(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _build(manifest, src, tmp_path / "ok")
    digest = json.loads(manifest.read_text())["content_sha256"]
    _set_version(manifest, "0.1.1")
    assert bde.update_hash(manifest, source_root=src) == digest
    assert json.loads(manifest.read_text())["content_version"] == "0.1.1"


def test_validation_fails_when_version_differs_from_content_version(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _build(manifest, src, tmp_path / "ok")
    _set_version(manifest, "0.1.1")
    for call in (
        lambda: bde.validate_only(manifest, source_root=src),
        lambda: bde.build_edition(manifest, tmp_path / "out", source_root=src),
        lambda: bde.check_edition(manifest, tmp_path / "ok", source_root=src),
    ):
        with pytest.raises(bde.EditionError) as excinfo:
            call()
        text = "\n".join(excinfo.value.errors)
        assert "content_version" in text and "--update-hash" in text


def test_validation_fails_when_content_version_is_missing(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _build(manifest, src, tmp_path / "ok")
    data = json.loads(manifest.read_text())
    del data["content_version"]
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.validate_only(manifest, source_root=src)
    assert "content_version" in "\n".join(excinfo.value.errors)


def test_content_version_must_be_strict_semver(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "ok")
    data = json.loads(manifest.read_text())
    data["content_version"] = "0.1"
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.validate_only(manifest, source_root=src)
    assert "content_version" in "\n".join(excinfo.value.errors)


def test_update_hash_rewrites_only_the_hash_field(manifest: Path, src: Path) -> None:
    before = json.loads(manifest.read_text())
    bde.update_hash(manifest, source_root=src)
    after = json.loads(manifest.read_text())
    assert after.pop("content_sha256")
    assert after.pop("content_version") == before["version"]
    assert after == before
    assert list(after) == list(before)


def test_update_hash_refuses_when_validation_fails(manifest: Path, src: Path) -> None:
    (src / "skills" / SKILL / "helper.py").write_text("x = 1\n")
    with pytest.raises(bde.EditionError):
        bde.update_hash(manifest, source_root=src)
    assert "content_sha256" not in json.loads(manifest.read_text())


def test_hash_ignores_the_version_field(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "a")
    digest = json.loads(manifest.read_text())["content_sha256"]
    _set_version(manifest, "0.2.0")
    assert bde.update_hash(manifest, source_root=src) == digest
    bde.build_edition(manifest, tmp_path / "b", source_root=src)


def test_hash_covers_the_description(manifest: Path, src: Path, tmp_path: Path) -> None:
    _build(manifest, src, tmp_path / "a")
    data = json.loads(manifest.read_text())
    data["description"] = "A different description."
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    with pytest.raises(bde.EditionError):
        bde.build_edition(manifest, tmp_path / "b", source_root=src)


def test_content_hash_algorithm_is_pinned(tmp_path: Path) -> None:
    import hashlib

    root = tmp_path / "plugin"
    (root / "sub").mkdir(parents=True)
    (root / "b.md").write_bytes(b"bb")
    (root / "sub" / "a.md").write_bytes(b"a\n")
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "x", "version": "9.9.9"}), encoding="utf-8"
    )
    stripped = (json.dumps({"name": "x"}, indent=2, ensure_ascii=False) + "\n").encode()
    digest = hashlib.sha256()
    for rel, data in [
        (".claude-plugin/plugin.json", stripped),
        ("b.md", b"bb"),
        ("sub/a.md", b"a\n"),
    ]:
        digest.update(rel.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    assert bde.compute_content_hash(root) == digest.hexdigest()


@pytest.mark.parametrize(
    "version",
    ["0.1", "v0.1.0", "0.1.0-x", "0.1.0+build", "1.0.0.0", "01.0.0", "0.1.0\n", " 0.1.0", "a.b.c"],
)
def test_rejects_non_semver_versions(
    version: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    data = json.loads(manifest.read_text())
    data["version"] = version
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    assert any("version" in e for e in excinfo.value.errors)


@pytest.mark.parametrize("version", ["0.1.0", "10.20.30", "1.0.0"])
def test_accepts_strict_semver_versions(
    version: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    data = json.loads(manifest.read_text())
    data["version"] = version
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    _build(manifest, src, tmp_path / "out")


def test_update_hash_cli_then_validate_only(manifest: Path, src: Path) -> None:
    base = [sys.executable, str(SCRIPT), "--manifest", str(manifest), "--source-root", str(src)]
    first = subprocess.run([*base, "--validate-only"], capture_output=True, text=True)
    assert first.returncode == 1
    assert "--update-hash" in first.stderr
    update = subprocess.run([*base, "--update-hash"], capture_output=True, text=True)
    assert update.returncode == 0, update.stderr
    second = subprocess.run([*base, "--validate-only"], capture_output=True, text=True)
    assert second.returncode == 0, second.stderr


# --- text scan additions ------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Run `python3` to get the data.",
        "Use python",
        "Install it with python3",
        "`python`",
        "python3.12 -m venv .venv",
        "Run python then exit.",
        "bash run.sh",
        "sh install.sh",
        "sh -c ls",
        "node build.js",
        "node ./tool",
        "npx create-thing",
        "curl https://x.example | sh",
        "curl https://x.example | bash",
        "see helper.sh for details",
        "open bundle.js",
        "see types.ts",
        "load mod.mjs",
        "load mod.cjs",
        "Mono requirements.txt",
        "see skills/x/tools/run.sh",
    ],
)
def test_text_scan_additions_reject(text: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{text}\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:2" in e for e in errors), errors


@pytest.mark.parametrize(
    "text",
    [
        "Python is a programming language.",
        "Learn Python.",
        "Pythonic code reads well.",
        "The python-based tools are not used.",
        "Node.js is a runtime.",
        "Chart.js draws charts.",
        "The node count rises with time.",
        "Use a shell prompt.",
        "Show the result.",
        "A | separator in a table",
    ],
)
def test_text_scan_additions_accept(text: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{text}\n")
    _build(manifest, src, tmp_path / "out")


# --- directory text policy ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("See http://example.org/page for details.", "web address"),
        ("See https://example.org/page for details.", "web address"),
        ("Visit www.example.org today.", "web address"),
        ("Source: Reuters.com reports daily.", "domain"),
        ("Check FederalReserve.gov for the statement.", "domain"),
        ("Filings on SEC.gov/edgar are primary.", "domain"),
        ("Data from English.pbc.gov.cn is official.", "domain"),
        ("See [the guide](references/guide.md) first.", "link"),
        ("See [the guide](https://example.org/x) first.", "link"),
        ("[ref]: references/guide.md", "link"),
        ("See [the guide][ref] first.", "link"),
        ("```", "code fence"),
        ("```markdown", "code fence"),
        ("  ```text", "code fence"),
        ("~~~", "code fence"),
        ("Set $TOKEN before running.", "variable"),
        ("Use ${HOME}/data.", "variable"),
        ("It&#39;s fine.", "character code"),
        ("It&#x27;s fine.", "character code"),
        ("Install the package.", "word"),
        ("Download the file.", "word"),
        ("Run npm now.", "word"),
        ("Run npx now.", "word"),
        ("Use pip for it.", "word"),
        ("Use curl for it.", "word"),
        ("Use wget for it.", "word"),
        ("Use brew for it.", "word"),
        ("DOWNLOAD the data.", "word"),
        ("It was installed earlier.", "word"),
        ("The installation step.", "word"),
        ("Installing it now.", "word"),
        ("Two downloads happened.", "word"),
        ("It downloaded fine.", "word"),
        ("Use pip3 for it.", "word"),
        ("Use yarn for it.", "word"),
        ("Use pnpm for it.", "word"),
        ("Read CLAUDE.md first.", "file name"),
        ("Read AGENTS.md first.", "file name"),
        ("Edit requirements.txt now.", "file name"),
        ("Edit settings.json now.", "file name"),
        ("Edit .env now.", "file name"),
        ("A SessionStart handler.", "hook"),
        ("A PreToolUse handler.", "hook"),
        ("A PostToolUse handler.", "hook"),
        ("A UserPromptSubmit handler.", "hook"),
        ("A SubagentStop handler.", "hook"),
        ("A PreCompact handler.", "hook"),
        ("Run it with --verbose.", "option flag"),
        ("--verbose at line start.", "option flag"),
        ("Call window.open now.", "browser"),
        ("Read document.cookie now.", "browser"),
        ("Spawn a subagent.", "subagent"),
        ("Spawn a sub-agent.", "subagent"),
        ("<script>x</script>", "HTML tag"),
        ('<a href="x">y</a>', "HTML tag"),
        ("Visit bbc.co.uk daily.", "domain"),
        ("Visit boj.or.jp daily.", "domain"),
        ("Visit ecb.eu daily.", "domain"),
        ("Visit example.co today.", "domain"),
        ("Visit example.jp today.", "domain"),
        ("Visit example.uk today.", "domain"),
        ("Visit example.cn today.", "domain"),
        ("Use WebFetch for news.", "fetch tool or URL word"),
        ("Fetch specific URLs from sources.", "fetch tool or URL word"),
        ("Open the URL.", "fetch tool or URL word"),
    ],
)
def test_directory_text_policy_rejects(
    text: str, reason: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{text}\n")
    errors = _errors(manifest, src, tmp_path / "out")
    hits = [e for e in errors if "report-template.md:2" in e]
    assert hits, errors
    assert any(reason in e for e in hits), hits


@pytest.mark.parametrize(
    "text",
    [
        "Sources: Reuters, Federal Reserve, SEC EDGAR, IMF and People's Bank of China.",
        "See references/method-cards.md and assets/research-plan-template.json.",
        "Read `SKILL.md` and `config.json` first.",
        "Costs rose $5 billion, about $100 per share.",
        "The base is in place and the figure is reported.",
        "Use e.g. a ratio, i.e. a plain number, in the U.S. market.",
        "Node.js is a runtime and Chart.js draws charts.",
        "Price is $5 or $1.2B.",
        "---",
        "| --- | --- |",
        "Review the document. Then close the window.",
        "A dash -- in prose is fine.",
        "Brewer and Pipette are names, not tools.",
        "| a | b |",
        "Array index [0] and [1] shown.",
        "Use web search tools and open specific articles from official sources.",
    ],
)
def test_directory_text_policy_accepts_plain_text(
    text: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{text}\n")
    _build(manifest, src, tmp_path / "out")


def test_directory_text_policy_covers_json_and_yaml(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    refs = src / "skills" / SKILL / "references"
    (refs / "cfg.yaml").write_text("url: https://example.org\n")
    (refs / "cfg.json").write_text('{"host": "api.example.com"}\n')
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("cfg.yaml:1" in e for e in errors)
    assert any("cfg.json:1" in e for e in errors)


def test_live_unchanged_file_skips_text_policy_only_while_identical(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    skill_md = src / "skills" / OTHER_SKILL / "SKILL.md"
    # Simulate a published file that predates the text policy.
    skill_md.write_text(skill_md.read_text(encoding="utf-8") + "\nUse WebFetch.\n")
    manifest = _write_manifest(
        manifest,
        [SKILL, OTHER_SKILL],
        live_unchanged={f"{OTHER_SKILL}/SKILL.md": _built_skill_md_sha(src, OTHER_SKILL)},
    )
    _build(manifest, src, tmp_path / "ok")
    skill_md.write_text(skill_md.read_text(encoding="utf-8") + "\nOne more line.\n")
    errors = _errors(manifest, src, tmp_path / "changed")
    assert any("differs from the live version" in e for e in errors), errors
    assert not any("directory text policy" in e for e in errors), errors
    # Without the entry, the same edited file meets the text policy.
    data = json.loads(manifest.read_text())
    data["live_unchanged"] = {}
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    errors = _errors(manifest, src, tmp_path / "unlisted")
    assert any("SKILL.md" in e and "fetch tool" in e for e in errors), errors


def test_live_unchanged_does_not_exempt_other_files(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    manifest = _write_manifest(
        manifest,
        [SKILL, OTHER_SKILL],
        live_unchanged={f"{OTHER_SKILL}/SKILL.md": _built_skill_md_sha(src, OTHER_SKILL)},
    )
    ref = src / "skills" / OTHER_SKILL / "references" / "report_template.md"
    ref.write_text("intro\nUse WebFetch here.\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report_template.md:2" in e and "fetch tool" in e for e in errors), errors


def test_live_unchanged_entry_for_missing_file_fails(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(
        src / "directory" / "edition.json",
        [SKILL, OTHER_SKILL],
        live_unchanged={
            f"{OTHER_SKILL}/SKILL.md": _built_skill_md_sha(src, OTHER_SKILL),
            f"{SKILL}/references/missing.md": "0" * 64,
        },
    )
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("live_unchanged entry us-stock-analysis/references/missing.md" in e for e in errors)


@pytest.mark.parametrize(
    "value",
    [
        {"market-news-analyst/SKILL.md": "not-a-sha"},
        {"unknown-skill/SKILL.md": "0" * 64},
        {"market-news-analyst": "0" * 64},
        ["market-news-analyst/SKILL.md"],
    ],
)
def test_live_unchanged_manifest_shape_is_validated(value: object, src: Path) -> None:
    path = _write_manifest(
        src / "directory" / "edition.json", [SKILL, OTHER_SKILL], live_unchanged=value
    )
    with pytest.raises(bde.EditionError) as excinfo:
        bde.load_manifest(path)
    assert any("live_unchanged" in e for e in excinfo.value.errors)


def test_real_edition_has_no_text_policy_exemptions() -> None:
    data = json.loads((REAL_ROOT / "directory" / "edition.json").read_text())
    assert not data.get("live_unchanged")


def test_directory_text_policy_scan_function_names_line_and_reason() -> None:
    hits = bde.scan_directory_text_lines(["fine", "see https://x.org", "```"])
    assert {n for n, _ in hits} == {2, 3}
    assert all(label for _, label in hits)


def test_plugin_json_and_readme_are_outside_the_text_policy(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    plugin = out / "plugins" / "test-edition"
    assert "https://" in (plugin / ".claude-plugin" / "plugin.json").read_text()
    assert "https://" in (plugin / "README.md").read_text()


# --- pins for surviving mutants ------------------------------------------------


def test_rejects_uppercase_python_suffix(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "HELPER.PY").write_text("x = 1\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("HELPER.PY" in e and "extension" in e for e in errors)


@pytest.mark.skipif(os.name == "nt", reason="exec bit is not tracked on Windows")
@pytest.mark.parametrize("mode", [0o654, 0o645, 0o744, 0o610])
def test_rejects_group_only_and_other_only_exec_bits(
    mode: int, manifest: Path, src: Path, tmp_path: Path
) -> None:
    target = src / "skills" / SKILL / "references" / "report-template.md"
    target.chmod(mode)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md" in e and "executable" in e for e in errors)


def test_non_ascii_text_survives_as_utf8_in_generated_json(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(
        src / "directory" / "edition.json",
        [SKILL, OTHER_SKILL],
        description="Résumé of 日本語 — fine.",
        displayName="Café Research",
    )
    out = tmp_path / "out"
    _build(manifest, src, out)
    for path in (
        out / ".claude-plugin" / "marketplace.json",
        out / "plugins" / "test-edition" / ".claude-plugin" / "plugin.json",
    ):
        raw = path.read_bytes().decode("utf-8")
        assert "Résumé of 日本語 — fine." in raw
        assert "\\u" not in raw


def test_missing_license_fails(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "LICENSE").unlink()
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("LICENSE" in e for e in errors)


def test_negation_exception_needs_a_word_boundary() -> None:
    hits = bde.scan_text_lines(
        ["Mono requirements.txt", "no requirements.txt", "piano requirements.txt"]
    )
    assert [number for number, _label in hits] == [1, 3]


# --- SVG checks -------------------------------------------------------------------


@pytest.mark.parametrize(
    "svg",
    [
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><SCRIPT>alert(1)</SCRIPT></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" onload="x()"></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><rect ONCLICK = "x()"/></svg>',
    ],
)
def test_rejects_active_svg(svg: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "references" / "bad.svg").write_text(svg)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("bad.svg" in e and "svg" in e.lower() for e in errors)


def test_accepts_passive_svg(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "skills" / SKILL / "references" / "ok.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text>onboarding and fonts</text>'
        '<rect width="4" height="4"/></svg>'
    )
    _build(manifest, src, tmp_path / "out")


# --- edition notice ------------------------------------------------------------------


def test_edition_notice_is_appended_to_every_skill_md(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    for skill in (SKILL, OTHER_SKILL):
        text = (_out_skill(out, skill) / "SKILL.md").read_text()
        upstream = _skill_md(src, skill).read_text()
        assert text.startswith(upstream.rstrip())
        assert text.count("## Edition notice") == 1
        assert text.rstrip().endswith(NOTICE)
        assert text.endswith("\n") and not text.endswith("\n\n")


def test_edition_notice_is_required(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(src / "directory" / "edition.json", [SKILL], edition_notice="")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    assert any("edition_notice" in e for e in excinfo.value.errors)


def test_edition_notice_is_scanned(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(
        src / "directory" / "edition.json", [SKILL], edition_notice="Run python3 x first."
    )
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e for e in errors)


# --- plugin README ----------------------------------------------------------------------


def test_plugin_readme_covers_the_directory_requirements(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    readme = (out / "plugins" / "test-edition" / "README.md").read_text()
    assert len(readme.split()) >= 40
    for skill in (SKILL, OTHER_SKILL):
        assert f"`{skill}`" in readme
        assert f"Summary of {skill}." in readme
        assert f"What drives the research question about {skill}?" in readme
    lowered = readme.lower()
    assert "built-in web search" in lowered and "web fetch" in lowered
    assert "no personal data" in lowered
    assert "ships no code and runs nothing itself" in lowered
    assert "runs no code" not in lowered
    assert "## Not investment advice" in readme
    assert "not personalized recommendations to buy, sell, hold or allocate" in lowered
    assert "qualified professional" in lowered
    assert "https://github.com/tradermonty/claude-trading-skills/issues" in readme
    assert readme.count("full edition") == 1
    assert "privacy" in lowered
    assert readme.endswith("\n") and "\r" not in readme


def test_summaries_and_prompts_must_match_the_skill_list(src: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(
        src / "directory" / "edition.json", [SKILL, OTHER_SKILL], summaries={SKILL: "Only one."}
    )
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    assert any("summaries" in e for e in excinfo.value.errors)


# --- overrides and exclusions ----------------------------------------------------------------


def _override(src: Path, rel: str, text: str, skill: str = SKILL) -> Path:
    path = src / "directory" / "overrides" / skill / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_override_replaces_and_adds_files(manifest: Path, src: Path, tmp_path: Path) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _override(src, "references/extra.md", "# Added\n")
    out = tmp_path / "out"
    _build(manifest, src, out)
    refs = _out_skill(out) / "references"
    assert (refs / "report-template.md").read_text() == "# Replaced\n"
    assert (refs / "extra.md").read_text() == "# Added\n"
    base = json.loads(manifest.read_text())["overrides_base"]
    assert list(base) == [SKILL]
    assert list(base[SKILL]) == ["references/report-template.md"]
    assert len(base[SKILL]["references/report-template.md"]) == 64


def test_override_skill_md_still_gets_the_notice(manifest: Path, src: Path, tmp_path: Path) -> None:
    upstream = _skill_md(src).read_text()
    _override(src, "SKILL.md", upstream + "\nOverride marker.\n")
    out = tmp_path / "out"
    _build(manifest, src, out)
    text = (_out_skill(out) / "SKILL.md").read_text()
    assert "Override marker." in text and text.count("## Edition notice") == 1


def test_override_fails_when_upstream_changed(manifest: Path, src: Path, tmp_path: Path) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _build(manifest, src, tmp_path / "ok")
    upstream = src / "skills" / SKILL / "references" / "report-template.md"
    upstream.write_text(upstream.read_text() + "\nUpstream edit.\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    text = "\n".join(excinfo.value.errors)
    assert "re-check the override" in text and "--update-override-base" in text
    assert "report-template.md" in text


def test_update_override_base_accepts_the_new_upstream(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _build(manifest, src, tmp_path / "ok")
    upstream = src / "skills" / SKILL / "references" / "report-template.md"
    upstream.write_text(upstream.read_text() + "\nUpstream edit.\n")
    bde.update_override_base(manifest, source_root=src)
    bde.update_hash(manifest, source_root=src)
    bde.build_edition(manifest, tmp_path / "out", source_root=src)


def test_override_without_recorded_base_fails(manifest: Path, src: Path, tmp_path: Path) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    assert "--update-override-base" in "\n".join(excinfo.value.errors)


def test_stale_override_base_entry_fails(manifest: Path, src: Path, tmp_path: Path) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _build(manifest, src, tmp_path / "ok")
    (src / "directory" / "overrides" / SKILL / "references" / "report-template.md").unlink()
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    assert any("stale" in e for e in excinfo.value.errors)


def test_override_for_unlisted_skill_fails(manifest: Path, src: Path, tmp_path: Path) -> None:
    _override(src, "SKILL.md", "# Orphan\n", skill="not-in-edition")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("not-in-edition" in e for e in errors)


def test_override_content_is_scanned_and_type_checked(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _override(src, "references/report-template.md", "run python3 x\n")
    _override(src, "tool.sh", "echo hi\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:1" in e for e in errors)
    assert any("tool.sh" in e and "extension" in e for e in errors)


def test_exclude_drops_files_and_missing_paths_fail(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    data = json.loads(manifest.read_text())
    data["exclude"] = {SKILL: ["references/technical-analysis.md"]}
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    _override(
        src,
        "SKILL.md",
        _skill_md(src)
        .read_text()
        .replace("references/technical-analysis.md", "the technical notes"),
    )
    out = tmp_path / "out"
    _build(manifest, src, out)
    assert not (_out_skill(out) / "references" / "technical-analysis.md").exists()

    data["exclude"] = {SKILL: ["references/nope.md"]}
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    errors = _errors(manifest, src, tmp_path / "out2")
    assert any("nope.md" in e and "exclude" in e for e in errors)


def test_link_to_excluded_path_fails(manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text("See [the notes](technical-analysis.md).\n")
    data = json.loads(manifest.read_text())
    data["exclude"] = {SKILL: ["references/technical-analysis.md"]}
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:1" in e and "technical-analysis.md" in e for e in errors)


def test_link_to_missing_path_fails(manifest: Path, src: Path, tmp_path: Path) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text("See [x](missing.md) and [y](../SKILL.md).\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:1" in e and "missing.md" in e for e in errors)
    assert not any("SKILL.md)" in e for e in errors)


def test_links_that_are_not_relative_files_are_ignored(
    tmp_path: Path,
) -> None:
    # The link check itself; the directory text policy rejects most of these links anyway.
    skill_root = tmp_path / "skill"
    (skill_root / "references").mkdir(parents=True)
    (skill_root / "SKILL.md").write_text("x\n")
    (skill_root / "references" / "technical-analysis.md").write_text("x\n")
    ref = skill_root / "references" / "report-template.md"
    ref.write_text(
        "[web](https://example.com/a.md) [mail](mailto:a@b.c) [top](#intro)\n"
        "[ok](../SKILL.md#overview) [ok2](technical-analysis.md)\n"
        "```\n[example](not-a-real-file.md)\n```\n"
    )
    assert bde.scan_links(ref, skill_root, "x.md") == []


# --- publish script ------------------------------------------------------------------------------

PUBLISH = SCRIPTS_DIR / "publish_directory_edition.sh"


def _git_version() -> tuple[int, ...]:
    try:
        text = subprocess.run(
            ["git", "--version"], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return (0,)
    import re

    match = re.search(r"(\d+)\.(\d+)", text)
    return (int(match.group(1)), int(match.group(2))) if match else (0,)


requires_git_orphan = pytest.mark.skipif(
    _git_version() < (2, 42) or shutil.which("bash") is None,
    reason="git worktree add --orphan needs git 2.42 or newer",
)


class _Publish:
    def __init__(self, root: Path, edition: Path) -> None:
        # Hook selectors override cwd. Keep every Git and publisher subprocess
        # local to this disposable fixture, including during pre-push.
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_CONFIG_GLOBAL": str(root / "gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.remote = root / "remote.git"
        self.work = root / "work"
        self.edition = edition
        self.git("init", "-q", "--bare", str(self.remote), cwd=root)
        self.git("init", "-q", "-b", "main", str(self.work), cwd=root)
        self.git("remote", "add", "origin", str(self.remote))
        (self.work / "f.txt").write_text("x\n")
        self.git("add", "f.txt")
        self.git("commit", "-q", "-m", "init")
        self.git("push", "-q", "origin", "main")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.invalid", *args],
            cwd=cwd or self.work,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def publish(self, sha: str, **extra_env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(PUBLISH), str(self.edition), sha],
            cwd=self.work,
            env={**self.env, **extra_env},
            capture_output=True,
            text=True,
        )

    def remote_log(self) -> list[str]:
        out = self.git("log", "--format=%H|%an|%s", "claude-directory", cwd=self.remote)
        return out.splitlines()


@pytest.fixture
def publisher(manifest: Path, src: Path, tmp_path: Path) -> _Publish:
    edition = tmp_path / "edition"
    _build(manifest, src, edition)
    root = tmp_path / "git"
    root.mkdir()
    return _Publish(root, edition)


@requires_git_orphan
def test_publish_first_run_creates_an_orphan_branch(publisher: _Publish) -> None:
    result = publisher.publish("aaaa111")
    assert result.returncode == 0, result.stderr
    log = publisher.remote_log()
    assert len(log) == 1
    assert log[0].split("|")[1:] == ["github-actions[bot]", "Build directory edition from aaaa111"]
    roots = publisher.git(
        "rev-list", "--max-parents=0", "claude-directory", cwd=publisher.remote
    ).splitlines()
    assert len(roots) == 1
    tree = publisher.git(
        "ls-tree", "-r", "--name-only", "claude-directory", cwd=publisher.remote
    ).splitlines()
    assert ".claude-plugin/marketplace.json" in tree and "f.txt" not in tree


@requires_git_orphan
def test_publish_without_changes_makes_no_commit(publisher: _Publish) -> None:
    assert publisher.publish("aaaa111").returncode == 0
    before = publisher.remote_log()
    result = publisher.publish("bbbb222")
    assert result.returncode == 0, result.stderr
    assert "No changes" in result.stdout
    assert publisher.remote_log() == before


@requires_git_orphan
def test_publish_with_a_change_adds_one_fast_forward_commit(publisher: _Publish) -> None:
    assert publisher.publish("aaaa111").returncode == 0
    first = publisher.remote_log()
    (publisher.edition / "README.md").write_text("changed\n")
    result = publisher.publish("cccc333")
    assert result.returncode == 0, result.stderr
    log = publisher.remote_log()
    assert len(log) == 2
    assert log[1] == first[0]
    assert log[0].endswith("Build directory edition from cccc333")
    parent = publisher.git("rev-parse", "claude-directory~1", cwd=publisher.remote)
    assert parent == first[0].split("|")[0]


@requires_git_orphan
def test_publish_fails_when_the_remote_cannot_be_queried(publisher: _Publish) -> None:
    result = publisher.publish("dddd444", EDITION_REMOTE="no-such-remote")
    assert result.returncode == 1
    assert "could not query" in result.stderr
    refs = publisher.git("branch", "--list", "claude-directory")
    assert refs == ""


@requires_git_orphan
def test_publish_never_touches_the_source_branch(publisher: _Publish) -> None:
    head = publisher.git("rev-parse", "HEAD")
    branches = publisher.git("branch", "--list")
    assert publisher.publish("aaaa111").returncode == 0
    (publisher.edition / "README.md").write_text("changed\n")
    assert publisher.publish("bbbb222").returncode == 0
    assert publisher.git("rev-parse", "HEAD") == head
    assert publisher.git("status", "--porcelain") == ""
    assert (publisher.work / "f.txt").read_text() == "x\n"
    assert not (publisher.work / "README.md").exists()
    assert publisher.git("branch", "--list") == branches
    assert len(publisher.git("worktree", "list").splitlines()) == 1
    main_remote = publisher.git("rev-parse", "main", cwd=publisher.remote)
    assert main_remote == head


def test_publish_usage_errors_exit_2(tmp_path: Path) -> None:
    result = subprocess.run(["bash", str(PUBLISH)], capture_output=True, text=True)
    assert result.returncode == 2
    assert "usage" in result.stderr.lower()


def test_publish_rejects_a_directory_that_is_not_an_edition(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", str(PUBLISH), str(tmp_path), "abc"], capture_output=True, text=True
    )
    assert result.returncode == 1


# --- workflow ----------------------------------------------------------------------------------------


def test_workflow_publishes_only_from_the_upstream_repository_main() -> None:
    text = (REAL_ROOT / ".github" / "workflows" / "claude-directory-edition.yml").read_text()
    assert "github.repository == 'tradermonty/claude-trading-skills'" in text
    assert "github.ref == 'refs/heads/main'" in text
    assert "cancel-in-progress: false" in text
    assert text.count("contents: write") == 1
    assert "--force" not in text


# --- the real manifest and the directory policy ----------------------------------------------------------


REAL_MANIFEST = REAL_ROOT / "directory" / "edition.json"


@pytest.fixture(scope="module")
def real_out(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("real") / "edition"
    bde.build_edition(REAL_MANIFEST, out)
    return out


def _real_skill(real_out: Path, skill: str) -> Path:
    return real_out / "plugins" / "tradermonty-research" / "skills" / skill


def _before_notice(text: str) -> str:
    return text.split("## Edition notice")[0]


def test_real_edition_has_the_notice_on_every_skill(real_out: Path) -> None:
    manifest = json.loads(REAL_MANIFEST.read_text())
    for skill in manifest["skills"]:
        text = (_real_skill(real_out, skill) / "SKILL.md").read_text()
        assert text.count("## Edition notice") == 1
        assert manifest["edition_notice"].strip() in text


@pytest.mark.parametrize(
    "phrase",
    [
        "Buy / Hold / Sell",
        "Buy/Hold/Sell",
        "Target Price",
        "Conviction",
        "Entry strategy",
        "Position sizing",
        "Exit strategy",
        "allocation suggestion",
        "Portfolio allocation",
        "which to buy",
        "Should I invest",
        "investment recommendation",
        "Stop-loss consideration",
        "Which stock is more attractive",
        "stop-loss placement",
        "risk/reward ratio",
        "Market Positioning Insights",
        "positioning advice",
    ],
)
def test_no_edition_skill_has_personalized_recommendation_outputs(
    phrase: str, real_out: Path
) -> None:
    skills_root = real_out / "plugins" / "tradermonty-research" / "skills"
    files = sorted(skills_root.rglob("*.md"))
    assert len(files) > 20
    for path in files:
        assert phrase not in _before_notice(path.read_text()), f"{phrase!r} in {path}"


def test_us_stock_analysis_keeps_the_analytical_workflow(real_out: Path) -> None:
    base = _real_skill(real_out, "us-stock-analysis")
    text = (base / "SKILL.md").read_text()
    for needle in (
        "Fundamental Analysis",
        "Technical Analysis",
        "Stock Comparison",
        "references/financial-metrics.md",
        "references/fundamental-analysis.md",
        "references/technical-analysis.md",
        "references/report-template.md",
        "bull",
        "base",
        "bear",
    ):
        assert needle in text, needle
    template = (base / "references" / "report-template.md").read_text()
    for needle in ("Scenario", "Valuation", "Risk", "monitor"):
        assert needle in template, needle
    description = text.split("---")[1]
    assert "investment recommendations" not in description
    assert "recommendation" not in description.lower()
    for ref in ("financial-metrics.md", "fundamental-analysis.md", "technical-analysis.md"):
        assert (base / "references" / ref).is_file()


def test_quant_method_selector_drops_the_integration_reference(real_out: Path) -> None:
    base = _real_skill(real_out, "quant-method-selector")
    assert not (base / "references" / "integration.md").exists()
    text = _before_notice((base / "SKILL.md").read_text())
    assert "integration.md" not in text
    assert "not part of this edition" in text
    assert "backtest-expert" not in text


def _changed_lines(upstream: list[str], built: list[str]) -> tuple[list[str], list[str]]:
    """Lines removed from ``upstream`` and added in ``built``, in order."""
    import difflib

    removed: list[str] = []
    added: list[str] = []
    matcher = difflib.SequenceMatcher(None, upstream, built, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            removed.extend(upstream[i1:i2])
            added.extend(built[j1:j2])
    return removed, added


def test_built_market_news_scoring_matches_bundled_references(real_out: Path) -> None:
    skill = _real_skill(real_out, OTHER_SKILL)
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    template = (skill / "references/report_template.md").read_text(encoding="utf-8")
    framework = (skill / "references/impact_assessment_framework.md").read_text(encoding="utf-8")

    assert "Impact Score = (Price Impact Score × Breadth Multiplier) × Forward Modifier" in text
    assert "+ Forward-Looking Modifier" not in text
    assert "30 × 1.25 = 37.5" in text
    assert "([Price Score] × [Breadth Multiplier]) × [Forward Modifier]" in template
    assert "(10 × 3) × 1.25 = 37.5" in framework


def test_built_market_news_excludes_unverified_events(real_out: Path) -> None:
    text = (_real_skill(real_out, OTHER_SKILL) / "SKILL.md").read_text(encoding="utf-8")
    assert (
        "Keep events without verifiable price or breadth data unscored and outside the rankings."
        in " ".join(text.split())
    )
    assert "Never substitute a zero for missing data." in text
    assert "do not estimate it or substitute zero" in text
    assert "Rank only scored events from highest to lowest impact score" in text
    assert "scoring all news items" not in text.lower()
    assert "return an empty ranking and explain which inputs were missing" in " ".join(text.split())
    framework = _real_skill(real_out, OTHER_SKILL) / "references/impact_assessment_framework.md"
    assert "estimated price movements" not in framework.read_text(encoding="utf-8").lower()


def test_real_plugin_readme_and_example_prompts(real_out: Path) -> None:
    readme = (real_out / "plugins" / "tradermonty-research" / "README.md").read_text()
    assert len(readme.split()) >= 40
    manifest = json.loads(REAL_MANIFEST.read_text())
    assert set(manifest["example_prompts"]) == set(manifest["skills"])
    for prompt in manifest["example_prompts"].values():
        assert prompt in readme
        assert "should i" not in prompt.lower()
        assert "buy" not in prompt.lower()


def _kramdown_id(heading: str) -> str:
    import re

    return re.sub(r"[^A-Za-z0-9 -]", "", heading).replace(" ", "-").lower()


def test_privacy_url_anchor_matches_the_docs_heading(real_out: Path) -> None:
    plugin = json.loads(
        (
            real_out / "plugins" / "tradermonty-research" / ".claude-plugin" / "plugin.json"
        ).read_text()
    )
    url = plugin["privacyPolicyUrl"]
    base, _, anchor = url.partition("#")
    assert base == "https://tradermonty.github.io/claude-trading-skills/en/privacy/"
    heading = "TraderMonty Research plugin (Claude directory edition)"
    assert f"## {heading}\n" in (REAL_ROOT / "docs" / "en" / "privacy.md").read_text()
    assert anchor == _kramdown_id(heading) == "tradermonty-research-plugin-claude-directory-edition"
    ja = (REAL_ROOT / "docs" / "ja" / "privacy.md").read_text()
    assert "## TraderMonty Research プラグイン（Claude ディレクトリ版）\n" in ja


def test_privacy_sections_state_the_required_facts() -> None:
    en = (REAL_ROOT / "docs" / "en" / "privacy.md").read_text()
    section = en.split("## TraderMonty Research plugin (Claude directory edition)")[1]
    lowered = " ".join(section.lower().split())
    for needle in (
        "only instructions and reference text",
        "runs no scripts",
        "no network calls",
        "the plugin itself stores nothing",
        "your own workspace",
        "built-in tools",
        "anthropic",
        "receives no data",
    ):
        assert needle in lowered, needle


# =============================================================================
# Round 3: scanner bypasses, fail-closed override bases, real overrides.
# =============================================================================


@pytest.mark.parametrize(
    "block",
    [
        "hooks :\n  Stop: x\n",
        '"hooks":\n  Stop: x\n',
        "'hooks':\n  Stop: x\n",
        '"hooks" :\n  Stop: x\n',
        "Hooks:\n  Stop: x\n",
    ],
)
def test_rejects_hooks_key_bypasses(block: str, manifest: Path, src: Path, tmp_path: Path) -> None:
    _insert_frontmatter(src, block)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e and "hooks" in e for e in errors), errors


@pytest.mark.parametrize(
    "block",
    [
        'allowed-tools: "Read, Bash"\n',
        '"allowed-tools": Bash\n',
        "'allowed-tools': [Read, Bash]\n",
        "allowed-tools : Bash(git status:*)\n",
        '"allowed-tools" :\n  - Read\n  - Bash\n',
    ],
)
def test_rejects_allowed_tools_key_bypasses(
    block: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    _insert_frontmatter(src, block)
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e and "allowed-tools" in e for e in errors), errors


def test_allowed_tools_value_does_not_leak_into_the_next_key(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _insert_frontmatter(src, "allowed-tools: Read\ncomment: runs in bash\n")
    _build(manifest, src, tmp_path / "out")


def test_bom_does_not_hide_frontmatter_keys(manifest: Path, src: Path, tmp_path: Path) -> None:
    _insert_frontmatter(src, "hooks:\n  Stop: x\n")
    path = _skill_md(src)
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("SKILL.md" in e and "hooks" in e for e in errors), errors


def test_bom_on_a_clean_skill_md_is_accepted(manifest: Path, src: Path, tmp_path: Path) -> None:
    path = _skill_md(src)
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    _build(manifest, src, tmp_path / "out")


@pytest.mark.parametrize(
    "line",
    [
        "Today is (!`date`).",
        "text!`date`",
        "- item: [!`ls`]",
    ],
)
def test_rejects_shell_injection_anywhere_in_a_line(
    line: str, manifest: Path, src: Path, tmp_path: Path
) -> None:
    ref = src / "skills" / SKILL / "references" / "report-template.md"
    ref.write_text(f"intro\n{line}\n")
    errors = _errors(manifest, src, tmp_path / "out")
    assert any("report-template.md:2" in e and "shell" in e for e in errors), errors


# --- fail closed on a missing upstream ------------------------------------------------


def _rename_upstream(src: Path) -> None:
    refs = src / "skills" / SKILL / "references"
    (refs / "report-template.md").rename(refs / "report-template-v2.md")


def test_override_fails_when_its_upstream_was_renamed(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _build(manifest, src, tmp_path / "ok")
    _rename_upstream(src)
    with pytest.raises(bde.EditionError) as excinfo:
        bde.build_edition(manifest, tmp_path / "out", source_root=src)
    text = "\n".join(excinfo.value.errors)
    assert "upstream renamed or deleted" in text and "re-check the override" in text


def test_update_override_base_errors_when_the_upstream_is_missing(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _build(manifest, src, tmp_path / "ok")
    before = manifest.read_text()
    _rename_upstream(src)
    with pytest.raises(bde.EditionError) as excinfo:
        bde.update_override_base(manifest, source_root=src)
    assert "upstream renamed or deleted" in "\n".join(excinfo.value.errors)
    assert manifest.read_text() == before


def test_update_override_base_does_not_drop_an_entry_without_an_override(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    _override(src, "references/report-template.md", "# Replaced\n")
    _build(manifest, src, tmp_path / "ok")
    before = manifest.read_text()
    (src / "directory" / "overrides" / SKILL / "references" / "report-template.md").unlink()
    with pytest.raises(bde.EditionError) as excinfo:
        bde.update_override_base(manifest, source_root=src)
    assert "stale" in "\n".join(excinfo.value.errors)
    assert manifest.read_text() == before


def test_a_new_added_file_needs_no_base(manifest: Path, src: Path, tmp_path: Path) -> None:
    _override(src, "references/brand-new.md", "# New\n")
    _build(manifest, src, tmp_path / "ok")
    assert (
        "overrides_base" not in json.loads(manifest.read_text())
        or not json.loads(manifest.read_text())["overrides_base"]
    )


# --- the real overrides ---------------------------------------------------------------------


def test_real_technical_analysis_override_changes_only_the_trade_setup_wording(
    real_out: Path,
) -> None:
    upstream = (REAL_ROOT / "skills/us-stock-analysis/references/technical-analysis.md").read_text()
    built = (
        _real_skill(real_out, "us-stock-analysis") / "references/technical-analysis.md"
    ).read_text()
    changed = [
        (a, b) for a, b in zip(upstream.splitlines(), built.splitlines(), strict=True) if a != b
    ]
    assert len(upstream.splitlines()) == len(built.splitlines())
    assert [a for a, _ in changed] == [
        "- Used for stop-loss placement",
        "8. **Determine risk/reward ratio**",
    ]
    assert "typical price swings" in changed[0][1]
    assert "invalidate" in changed[1][1] and "monitor" in changed[1][1]


def test_real_market_news_override_changes_only_the_positioning_block(real_out: Path) -> None:
    rel = "references/report_template.md"
    upstream = (REAL_ROOT / "skills/market-news-analyst" / rel).read_text().splitlines()
    built = (_real_skill(real_out, "market-news-analyst") / rel).read_text().splitlines()
    removed, added = _changed_lines(upstream, built)
    assert removed == [
        "```markdown",
        "### Market Positioning Insights",
        "[What the news suggests for current market positioning]",
        "- [Overvaluation or undervaluation indications]",
        "- **Official Sources:** [e.g., FederalReserve.gov, SEC.gov]",
        "```",
    ]
    assert added == [
        'Template begins on the next line and ends at the line "End of template".',
        "",
        "### Market Signals",
        "[What the news suggests about the state of the market, described at the market level]",
        "- [Valuation signals at the index or sector level]",
        "- **Official Sources:** [e.g., Federal Reserve, SEC]",
        "",
        "End of template",
    ]
    text = "\n".join(built)
    assert "### Market Signals" in text and "Market Positioning Insights" not in text
    assert "current market positioning" not in text


def test_real_quant_override_has_no_dangling_routes_or_execution_claims(real_out: Path) -> None:
    text = _before_notice((_real_skill(real_out, "quant-method-selector") / "SKILL.md").read_text())
    assert "Route missing hypothesis/rule design upstream" not in text
    assert "ask the user to define them first" in text
    assert "verified specialist" not in text
    assert "hand it to their own tools" in text
    assert "continue with available tools" not in text


def test_real_scenario_override_runs_both_passes_without_agents(real_out: Path) -> None:
    skill = _real_skill(real_out, "scenario-analyzer")
    text = _before_notice((skill / "SKILL.md").read_text())
    # The upstream skill delegates to repo-level agents; the edition runs both passes itself.
    assert "scenario-analyst" not in text
    assert "strategy-reviewer" not in text
    assert "Task tool" not in text
    assert "#### Pass A: Primary Scenario Analysis" in text
    assert "#### Pass B: Critical Review" in text
    for name in (
        "headline_event_patterns.md",
        "sector_sensitivity_matrix.md",
        "scenario_playbooks.md",
    ):
        assert f"references/{name}" in text
        assert (skill / "references" / name).is_file()
    # No recommendation framing from the upstream report.
    assert "### Research, Not Advice" in text
    assert "not personalized investment advice" in text
    assert "Never invent sources" in " ".join(text.split())
    for phrase in ("Recommended Actions", "Final Investment Judgment", "Stocks Expected to"):
        assert phrase not in text


def test_real_overrides_base_is_recorded_for_every_replaced_file() -> None:
    manifest = json.loads(REAL_MANIFEST.read_text())
    expected = {
        "us-stock-analysis": {
            "SKILL.md",
            "references/report-template.md",
            "references/technical-analysis.md",
        },
        "market-news-analyst": {
            "SKILL.md",
            "references/report_template.md",
            "references/trusted_news_sources.md",
        },
        "scenario-analyzer": {"SKILL.md", "references/scenario_playbooks.md"},
        "quant-method-selector": {
            "SKILL.md",
            "references/method-cards.md",
            "references/sources.md",
        },
    }
    assert {skill: set(files) for skill, files in manifest["overrides_base"].items()} == expected
    assert manifest["content_version"] == manifest["version"]


@requires_git_orphan
def test_publish_isolated_from_hook_repository(
    publisher: _Publish, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outer = publisher.work
    git_dir = outer / ".git"
    sentinel = outer / "f.txt"
    sentinel.write_text("staged")
    publisher.git("add", "f.txt")
    sentinel.write_text("unstaged")

    def snapshot():
        return (
            publisher.git("show-ref"),
            publisher.git("remote", "-v"),
            (git_dir / "config").read_bytes(),
            (git_dir / "index").read_bytes(),
            sentinel.read_bytes(),
            sorted(path.name for path in outer.iterdir()),
        )

    before = snapshot()
    monkeypatch.setenv("GIT_DIR", str(git_dir))
    monkeypatch.setenv("GIT_WORK_TREE", str(outer))
    monkeypatch.setenv("GIT_INDEX_FILE", str(git_dir / "index"))
    root = tmp_path / "nested"
    root.mkdir()
    nested = _Publish(root, publisher.edition)
    result = nested.publish("aaaa111")
    assert result.returncode == 0, result.stderr
    assert len(nested.remote_log()) == 1
    assert snapshot() == before
