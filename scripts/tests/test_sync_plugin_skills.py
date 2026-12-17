"""Tests for scripts/sync_plugin_skills.py."""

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

import sync_plugin_skills as sync  # noqa: E402


def test_portfolio_exports_from_an_isolated_plugin_copy(tmp_path: Path) -> None:
    """Exercise the runtime dependency, without the source checkout or other plugins."""
    plugin = tmp_path / "portfolio"
    shutil.copytree(sync.PROJECT_ROOT / "plugins" / "portfolio", plugin)
    script = """
import importlib.util
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
module_path = root / 'skills/trade-hypothesis-ideator/scripts/pipeline/strategy_exporter.py'
spec = importlib.util.spec_from_file_location('isolated_exporter', module_path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
contract = module.CANDIDATE_CONTRACT_PATH.resolve()
assert root.resolve() in contract.parents
card = json.loads((root / 'skills/trade-hypothesis-ideator/examples/example_output.json').read_text())['hypotheses'][0]
card['recommendation'] = 'pursue'
card['title'] = 'VCP pivot breakout'
out = module.export_candidate(card, root / 'output')
assert out is not None
assert (out / 'strategy.yaml').is_file()
assert (out / 'metadata.json').is_file()
"""
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script, str(plugin)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_portfolio_includes_a_runnable_exit_manager(tmp_path: Path) -> None:
    """A newly catalogued skill must also run from the cached portfolio pack."""
    plugin = tmp_path / "portfolio"
    shutil.copytree(sync.PROJECT_ROOT / "plugins" / "portfolio", plugin)
    proc = subprocess.run(
        [sys.executable, "-I", str(plugin / "skills/exit-manager/scripts/exit_manager.py")],
        input=json.dumps(
            [{"symbol": "TEST", "qty": 1, "avg_entry_price": 100, "current_price": 95}]
        ),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    decision = json.loads(proc.stdout.splitlines()[-1])["decisions"][0]
    assert decision["decision"] == "SELL"
    assert decision["reason"] == "stop_loss"


@pytest.fixture(autouse=True)
def _isolate_from_hook_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(key, raising=False)


def _write_plugin(
    root: Path,
    theme: str,
    skill_names: list[str],
    *,
    with_symlink_skill: bool = False,
) -> Path:
    theme_dir = root / "plugins" / theme
    (theme_dir / ".codex-plugin").mkdir(parents=True)
    (theme_dir / "assets").mkdir(parents=True)
    (theme_dir / "skills").mkdir(parents=True)
    manifest = {
        "name": f"trading-skills-{theme}",
        "skills": [f"./skills/{name}" for name in skill_names],
    }
    (theme_dir / ".codex-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    if with_symlink_skill:
        target = root / "skills" / skill_names[0]
        (theme_dir / "skills" / skill_names[0]).symlink_to(target, target_is_directory=True)
    return theme_dir


def _make_skill(root: Path, name: str) -> Path:
    skill_dir = root / "skills" / name
    (skill_dir / "scripts" / "tests").mkdir(parents=True)
    (skill_dir / "references").mkdir()
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Demo.\n---\n", encoding="utf-8"
    )
    (skill_dir / "requirements.txt").write_text("# stdlib-only\n", encoding="utf-8")
    (skill_dir / "scripts" / "run.py").write_text("print('ok')\n", encoding="utf-8")
    (skill_dir / "scripts" / "tests" / "test_run.py").write_text(
        "def test_run():\n    pass\n", encoding="utf-8"
    )
    (skill_dir / "references" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    return skill_dir


def test_sync_replaces_symlinks_with_packageable_copies(tmp_path: Path) -> None:
    _make_skill(tmp_path, "demo-skill")
    logo = tmp_path / "assets" / "logo.png"
    logo.parent.mkdir()
    logo.write_bytes(b"logo-bytes")
    _write_plugin(tmp_path, "analysis", ["demo-skill"], with_symlink_skill=True)

    assert (
        sync.sync_plugins(
            plugins_dir=tmp_path / "plugins",
            skills_dir=tmp_path / "skills",
            logo_src=logo,
        )
        == 0
    )

    dest = tmp_path / "plugins" / "analysis" / "skills" / "demo-skill"
    assert dest.is_dir() and not dest.is_symlink()
    assert (dest / "SKILL.md").is_file() and not (dest / "SKILL.md").is_symlink()
    assert (dest / "scripts" / "run.py").read_text(encoding="utf-8") == "print('ok')\n"
    assert not (dest / "scripts" / "tests").exists()
    logo_dest = tmp_path / "plugins" / "analysis" / "assets" / "logo.png"
    assert logo_dest.is_file() and not logo_dest.is_symlink()
    assert logo_dest.read_bytes() == b"logo-bytes"
    assert sync.iter_symlinks(tmp_path / "plugins") == []
    assert sync.check_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )


def test_check_detects_stale_copy_and_symlink(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _make_skill(tmp_path, "demo-skill")
    logo = tmp_path / "assets" / "logo.png"
    logo.parent.mkdir()
    logo.write_bytes(b"logo-bytes")
    _write_plugin(tmp_path, "analysis", ["demo-skill"])

    sync.sync_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    dest_skill_md = tmp_path / "plugins" / "analysis" / "skills" / "demo-skill" / "SKILL.md"
    dest_skill_md.write_text("stale\n", encoding="utf-8")
    assert not sync.check_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    assert "DRIFT:" in capsys.readouterr().err

    sync.sync_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    link = tmp_path / "plugins" / "analysis" / "skills" / "demo-skill" / "extra-link"
    link.symlink_to("SKILL.md")
    assert not sync.check_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    assert "symlink" in capsys.readouterr().err


def test_check_rejects_unexpected_and_missing_skills(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _make_skill(tmp_path, "demo-skill")
    _make_skill(tmp_path, "other-skill")
    logo = tmp_path / "assets" / "logo.png"
    logo.parent.mkdir()
    logo.write_bytes(b"logo")
    _write_plugin(tmp_path, "analysis", ["demo-skill"])
    sync.sync_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    extra = tmp_path / "plugins" / "analysis" / "skills" / "other-skill"
    extra.mkdir()
    (extra / "SKILL.md").write_text("x\n", encoding="utf-8")

    assert not sync.check_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    err = capsys.readouterr().err
    assert "unexpected skill copy" in err

    # Manifest lists a skill with no copy.
    manifest = tmp_path / "plugins" / "analysis" / ".codex-plugin" / "plugin.json"
    manifest.write_text(
        json.dumps(
            {
                "name": "trading-skills-analysis",
                "skills": ["./skills/demo-skill", "./skills/other-skill"],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "plugins" / "analysis" / "skills" / "other-skill").rename(
        tmp_path / "plugins" / "analysis" / "skills" / "gone-skill"
    )
    assert not sync.check_plugins(
        plugins_dir=tmp_path / "plugins",
        skills_dir=tmp_path / "skills",
        logo_src=logo,
    )
    err = capsys.readouterr().err
    assert "missing skill copy" in err


def test_skill_name_from_manifest_path_rejects_traversal() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        sync._skill_name_from_manifest_path("./skills/../evil")
    with pytest.raises(ValueError, match="Unsupported"):
        sync._skill_name_from_manifest_path("skills/demo")


def test_main_check_and_sync_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _make_skill(tmp_path, "demo-skill")
    logo = tmp_path / "assets" / "logo.png"
    logo.parent.mkdir()
    logo.write_bytes(b"logo")
    _write_plugin(tmp_path, "analysis", ["demo-skill"], with_symlink_skill=True)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sync_plugin_skills.py",
            "--plugins-dir",
            str(tmp_path / "plugins"),
            "--skills-dir",
            str(tmp_path / "skills"),
            "--logo",
            str(logo),
            "--check",
        ],
    )
    assert sync.main() == 1

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sync_plugin_skills.py",
            "--plugins-dir",
            str(tmp_path / "plugins"),
            "--skills-dir",
            str(tmp_path / "skills"),
            "--logo",
            str(logo),
        ],
    )
    assert sync.main() == 0

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sync_plugin_skills.py",
            "--plugins-dir",
            str(tmp_path / "plugins"),
            "--skills-dir",
            str(tmp_path / "skills"),
            "--logo",
            str(logo),
            "--check",
        ],
    )
    assert sync.main() == 0


def test_plugin_check_rejects_local_files_even_when_in_source(tmp_path: Path) -> None:
    source = _make_skill(tmp_path, "demo")
    _write_plugin(tmp_path, "analysis", ["demo"])
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"logo")
    args = dict(plugins_dir=tmp_path / "plugins", skills_dir=tmp_path / "skills", logo_src=logo)
    for name in (".env", "scripts/.coverage.worker", ".env.example"):
        (source / name).write_text("fixture")
    sync.sync_plugins(**args)
    dest = tmp_path / "plugins/analysis/skills/demo"
    assert not (dest / ".env").exists()
    assert not (dest / "scripts/.coverage.worker").exists()
    assert (dest / ".env.example").read_text() == "fixture"
    assert sync.check_plugins(**args)
    (dest / ".env").write_text("fixture")
    assert not sync.check_plugins(**args)
    assert (source / ".env").read_text() == "fixture"
