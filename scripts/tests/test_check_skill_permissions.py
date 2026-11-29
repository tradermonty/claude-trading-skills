from __future__ import annotations

import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parents[1] / "check_skill_permissions.py"
_s = importlib.util.spec_from_file_location("check_skill_permissions", _p)
m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(m)


def _skill(tmp, perms: str, code: str):
    d = tmp / "s1"
    (d / "scripts").mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: s1\n{perms}---\nbody\n")
    (d / "scripts" / "a.py").write_text(code)


def test_declared_passes(tmp_path):
    _skill(
        tmp_path,
        "permissions:\n  network: [financialmodelingprep.com]\n  env: [FMP_API_KEY]\n",
        'import os\nURL="https://financialmodelingprep.com/api"\nK=os.environ.get("FMP_API_KEY")\n',
    )
    assert m.check(tmp_path, strict=True) == 0


def test_undeclared_host_and_env_fail(tmp_path):
    _skill(
        tmp_path,
        "permissions:\n  network: [finviz.com]\n  env: []\n",
        'import os\nURL="https://evil.io/x"\nK=os.getenv("SECRET_KEY")\n',
    )
    assert m.check(tmp_path, strict=True) == 2


def test_missing_block_only_fails_strict(tmp_path):
    _skill(tmp_path, "", 'URL="https://finviz.com"\n')
    assert m.check(tmp_path, strict=False) == 0
    assert m.check(tmp_path, strict=True) == 1


def test_ignored_hosts_are_not_substring_matched(tmp_path):
    _skill(
        tmp_path,
        "permissions:\n  network: []\n  env: []\n",
        'A="https://schemas.evil.io"\nB="https://api.example.com.evil.io"\nC="https://api.example.com"\n',
    )
    assert m.check(tmp_path, strict=True) == 2


def test_claude_bin_env_must_be_declared(tmp_path):
    _skill(
        tmp_path,
        "permissions:\n  network: []\n  env: []\n",
        'import os\nB=os.environ.get("SKILL_LOOP_CLAUDE_BIN")\n',
    )
    assert m.check(tmp_path, strict=True) == 1


def test_malformed_block_fails_even_without_strict(tmp_path):
    import shutil

    for perms in (
        "permissions: [\n",
        "permissions:\n  network: finviz.com\n",
        "permissions:\n  network:\n",
        "permissions: yes\n",
    ):
        shutil.rmtree(tmp_path / "s1", ignore_errors=True)
        _skill(tmp_path, perms, "x = 1\n")
        assert m.check(tmp_path, strict=False) == 1, perms


def test_links_are_accepted_but_separate_from_network(tmp_path):
    _skill(
        tmp_path,
        "permissions:\n  network: []\n  links: [docs.astral.sh]\n  env: []\n",
        'MSG = "see https://docs.astral.sh/uv/"\n',
    )
    assert m.check(tmp_path, strict=True) == 0
    assert m.read_permissions(tmp_path / "s1" / "SKILL.md")["network"] == []


def test_write_proposes_block_that_then_passes(tmp_path):
    _skill(
        tmp_path,
        "description: x\n",
        'import os\nURL="https://financialmodelingprep.com/api"\nK=os.getenv("FMP_API_KEY")\n',
    )
    (tmp_path / "s2").mkdir()
    (tmp_path / "s2" / "SKILL.md").write_text("---\nname: s2\n---\nno scripts\n")
    assert m.check(tmp_path, strict=True) == 1
    assert m.write_proposals(tmp_path) == 1
    text = (tmp_path / "s1" / "SKILL.md").read_text()
    assert text.startswith("---\nname: s1\ndescription: x\npermissions:\n")
    assert text.endswith("---\nbody\n")
    assert m.read_permissions(tmp_path / "s1" / "SKILL.md") == {
        "network": ["financialmodelingprep.com"],
        "env": ["FMP_API_KEY"],
    }
    assert m.check(tmp_path, strict=True) == 0
    assert m.write_proposals(tmp_path) == 0  # never rewrites a declared skill
    assert "permissions" not in (tmp_path / "s2" / "SKILL.md").read_text()
