"""Tests for scripts/build_directory_edition.py."""

from __future__ import annotations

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


def _write_manifest(path: Path, skills: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "name": "test-edition",
                "displayName": "Test Edition",
                "version": "0.1.0",
                "description": "A test edition.",
                "keywords": ["trading"],
                "skills": skills,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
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
    shutil.copy2(REAL_ROOT / "LICENSE", root / "LICENSE")
    (root / "assets").mkdir()
    shutil.copy2(REAL_ROOT / "assets" / "logo.png", root / "assets" / "logo.png")
    return root


@pytest.fixture
def manifest(src: Path) -> Path:
    return _write_manifest(src / "directory" / "edition.json", [SKILL, OTHER_SKILL])


def _build(manifest: Path, src: Path, out: Path) -> None:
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
        "Python: No executable scripts, so no `requirements.txt`.",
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
    ]
    assert plugin["name"] == "test-edition"
    assert plugin["version"] == "0.1.0"
    assert plugin["license"] == "MIT"
    assert plugin["repository"] == "https://github.com/tradermonty/claude-trading-skills"
    assert plugin["author"] == {"name": "tradermonty"}
    assert (plugin_root / "skills" / SKILL / "SKILL.md").is_file()
    assert (plugin_root / "assets" / "logo.png").is_file()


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
    assert list(built) == list(existing)
    for key in ("author", "homepage", "repository", "license"):
        assert built[key] == existing[key]


def test_logo_is_optional(manifest: Path, src: Path, tmp_path: Path) -> None:
    (src / "assets" / "logo.png").unlink()
    out = tmp_path / "out"
    _build(manifest, src, out)
    assert not (out / "plugins" / "test-edition" / "assets").exists()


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
    original = src / "skills" / SKILL / "SKILL.md"
    copied = out / "plugins" / "test-edition" / "skills" / SKILL / "SKILL.md"
    assert copied.read_bytes() == original.read_bytes()


def test_output_has_no_executable_bits_or_symlinks(
    manifest: Path, src: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    _build(manifest, src, out)
    for path in out.rglob("*"):
        assert not path.is_symlink()
        if path.is_file() and os.name != "nt":
            assert not path.stat().st_mode & 0o111
