from __future__ import annotations

import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parents[1] / "hooks" / "check_skill_frontmatter.py"
_s = importlib.util.spec_from_file_location("check_skill_frontmatter", _p)
hook = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hook)


def _skill(tmp_path, front: str) -> Path:
    d = tmp_path / "skills" / "s1"
    (d / "scripts").mkdir(parents=True)
    (d / "scripts" / "a.py").write_text('URL = "https://financialmodelingprep.com/api"\n')
    (d / "SKILL.md").write_text(f"---\nname: s1\ndescription: demo\n{front}---\nbody\n")
    return d / "SKILL.md"


def test_hook_requires_permissions_for_network_skills(tmp_path):
    errors = hook.check_skill_md(str(_skill(tmp_path, "")))
    assert len(errors) == 1 and "UNDECLARED s1" in errors[0]


def test_hook_passes_declared_skill(tmp_path):
    md = _skill(tmp_path, "permissions:\n  network: [financialmodelingprep.com]\n  env: []\n")
    assert hook.check_skill_md(str(md)) == []
