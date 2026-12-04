"""Deep-dive budget validation and SKILL.md header/runtime version parity."""

from __future__ import annotations

import re
from pathlib import Path

import manage_run_state as RUN_STATE
import pytest
import skill_version

SKILL_MD = Path(__file__).resolve().parents[2] / "SKILL.md"


def test_budget_zero_is_a_valid_explicit_value():
    assert RUN_STATE._deep_dive_budget({"max_deep_dive_candidates": 0}, "filters") == 0


@pytest.mark.parametrize("label", ["deep_dive_plan", "filters"])
def test_missing_budget_names_the_missing_side(label):
    with pytest.raises(
        RUN_STATE.RunStateError, match=rf"{label}\.max_deep_dive_candidates is missing"
    ):
        RUN_STATE._deep_dive_budget({}, label)


@pytest.mark.parametrize("value", [-1, None, True, "3", 2.0])
def test_invalid_budget_raises_specific_error(value):
    with pytest.raises(RUN_STATE.RunStateError, match="must be an int >= 0"):
        RUN_STATE._deep_dive_budget({"max_deep_dive_candidates": value}, "filters")


def test_skill_md_header_version_matches_runtime():
    match = re.search(r"^# .*\bv(\d+(?:\.\d+)+)\b", SKILL_MD.read_text(encoding="utf-8"), re.M)
    assert match, "SKILL.md H1 header must carry a version"
    assert match.group(1) == skill_version.SKILL_VERSION
