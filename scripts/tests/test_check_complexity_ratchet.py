"""Tests for scripts/check_complexity_ratchet.py (issue #925)."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

import scripts.check_complexity_ratchet as ratchet


def _complex_func_source(name: str = "too_complex", branches: int = 21) -> str:
    body = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(branches))
    return f"def {name}(x: int) -> int:\n{body}\n    return -1\n"


def _repo(
    tmp_path: Path,
    source: str,
    entries: list[dict] | None,
    *,
    max_complexity: int = 20,
) -> tuple[Path, Path]:
    script = tmp_path / "skills" / "demo" / "scripts" / "calc.py"
    script.parent.mkdir(parents=True)
    script.write_text(textwrap.dedent(source), encoding="utf-8")
    tests_dir = tmp_path / "skills" / "demo" / "scripts" / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_calc.py").write_text(
        _complex_func_source("ignored_test", 25), encoding="utf-8"
    )
    baseline = tmp_path / "baseline.json"
    if entries is not None:
        baseline.write_text(
            json.dumps({"max_complexity": max_complexity, "entries": entries}),
            encoding="utf-8",
        )
    return tmp_path, baseline


SIMPLE_SOURCE = """
def simple(x: int) -> int:
    return x + 1
"""


def test_simple_function_passes_and_tests_dir_is_excluded(tmp_path: Path) -> None:
    root, baseline = _repo(tmp_path, SIMPLE_SOURCE, [])
    problems, limit, total = ratchet.run(root, baseline)
    assert problems == []
    assert limit == 20
    assert total == 0


def test_new_function_above_limit_fails(tmp_path: Path) -> None:
    root, baseline = _repo(tmp_path, _complex_func_source("new_heavy", 21), [])
    problems, _, total = ratchet.run(root, baseline)
    assert total == 1
    assert len(problems) == 1
    assert "`new_heavy` has McCabe complexity 22 > 20" in problems[0]


def test_baselined_exact_complexity_passes(tmp_path: Path) -> None:
    entry = {"path": "skills/demo/scripts/calc.py", "function": "legacy", "complexity": 22}
    root, baseline = _repo(tmp_path, _complex_func_source("legacy", 21), [entry])
    problems, _, total = ratchet.run(root, baseline)
    assert problems == []
    assert total == 1


def test_baselined_function_increase_fails(tmp_path: Path) -> None:
    entry = {"path": "skills/demo/scripts/calc.py", "function": "legacy", "complexity": 22}
    root, baseline = _repo(tmp_path, _complex_func_source("legacy", 23), [entry])
    problems, _, _ = ratchet.run(root, baseline)
    assert any("complexity increased from 22 to 24" in p for p in problems)


def test_baselined_function_decrease_requires_lowering_baseline(tmp_path: Path) -> None:
    entry = {"path": "skills/demo/scripts/calc.py", "function": "legacy", "complexity": 24}
    root, baseline = _repo(tmp_path, _complex_func_source("legacy", 21), [entry])
    problems, _, _ = ratchet.run(root, baseline)
    assert any("complexity decreased from 24 to 22" in p for p in problems)


def test_refactored_function_under_limit_requires_removing_entry(tmp_path: Path) -> None:
    entry = {"path": "skills/demo/scripts/calc.py", "function": "legacy", "complexity": 22}
    root, baseline = _repo(tmp_path, SIMPLE_SOURCE, [entry])
    problems, _, _ = ratchet.run(root, baseline)
    assert any("now <= 20; remove this entry" in p for p in problems)


@pytest.mark.parametrize(
    "bad,msg",
    [
        ({"function": "f", "complexity": 21}, "'path'"),
        ({"path": "a.py", "function": " ", "complexity": 21}, "'function'"),
        ({"path": "a.py", "function": "f", "complexity": 20}, "integer 'complexity' > 20"),
        ({"path": "a.py", "function": "f", "complexity": True}, "integer 'complexity' > 20"),
    ],
)
def test_invalid_baseline_entries_fail(tmp_path: Path, bad: dict, msg: str) -> None:
    root, baseline = _repo(tmp_path, SIMPLE_SOURCE, [bad])
    problems, _, _ = ratchet.run(root, baseline)
    assert any(msg in p for p in problems)


def test_duplicate_baseline_entry_fails(tmp_path: Path) -> None:
    entry = {"path": "skills/demo/scripts/calc.py", "function": "legacy", "complexity": 22}
    root, baseline = _repo(tmp_path, _complex_func_source("legacy", 21), [entry, entry])
    problems, _, _ = ratchet.run(root, baseline)
    assert any("duplicate entry" in p for p in problems)


def test_main_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root, baseline = _repo(tmp_path, _complex_func_source("new_heavy", 21), [])
    assert ratchet.main(["--root", str(root), "--baseline", str(baseline)]) == 1
    assert "complexity ratchet problem" in capsys.readouterr().err

    assert ratchet.main(["--root", str(root), "--baseline", str(baseline), "--write-baseline"]) == 0
    assert "Wrote 1" in capsys.readouterr().out

    assert ratchet.main(["--root", str(root), "--baseline", str(baseline)]) == 0
    assert "Complexity ratchet OK" in capsys.readouterr().out


def test_repository_baseline_is_clean() -> None:
    problems, limit, total = ratchet.run(ratchet.ROOT, ratchet.DEFAULT_BASELINE)
    assert problems == []
    assert limit == 20
    _, entries, errors = ratchet.load_baseline(ratchet.DEFAULT_BASELINE)
    assert errors == []
    assert total == len(entries)
    assert not any(e["path"] == "scripts/check_complexity_ratchet.py" for e in entries)
