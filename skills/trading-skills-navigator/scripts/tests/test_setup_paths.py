"""Keep Navigator setup guidance consistent with repository contracts."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml


@pytest.fixture()
def setup_text(repo_root: Path) -> str:
    return (repo_root / "skills/trading-skills-navigator/references/setup_paths.md").read_text(
        encoding="utf-8"
    )


def _assert_workflow_profiles(text: str, repo_root: Path) -> dict[str, str]:
    profiles = re.findall(r"`([a-z0-9-]+)`\*{0,2}\s*\(\s*`api_profile:\s*([a-z0-9-]+)`\s*\)", text)
    # Reject unparsed claims as well as a document with no profile claims.
    assert profiles, "No workflow api_profile claims found"
    assert len(profiles) == text.count("api_profile:"), "Unparsed api_profile claim"
    for workflow_id, profile in profiles:
        manifest = yaml.safe_load(
            (repo_root / "workflows" / f"{workflow_id}.yaml").read_text(encoding="utf-8")
        )
        assert profile == manifest["api_profile"], f"{workflow_id}: incorrect api_profile"
    return dict(profiles)


def test_api_keys_stay_out_of_conversations(setup_text: str) -> None:
    normalized = " ".join(setup_text.lower().split())
    assert "in-conversation argument" not in normalized
    assert "environment variables" in normalized
    assert "never paste" in normalized


def test_claude_code_requires_installation_into_skill_directories(setup_text: str) -> None:
    normalized = " ".join(setup_text.split())
    assert "discovered from the repo automatically" not in normalized
    assert "`.claude/skills/`" in setup_text
    assert "`~/.claude/skills/`" in setup_text
    assert "mkdir -p ~/.claude/skills" in setup_text


def test_documented_workflow_profiles_match_manifests(setup_text: str, repo_root: Path) -> None:
    profiles = _assert_workflow_profiles(setup_text, repo_root)
    assert "market-regime-daily" in profiles


@pytest.mark.parametrize("workflow_id", ["market-regime-daily", "trade-memory-loop"])
def test_profile_check_rejects_stale_claims(repo_root: Path, workflow_id: str) -> None:
    text = f"**`{workflow_id}`**\n(`api_profile: stale-profile`)"
    with pytest.raises(AssertionError, match="incorrect api_profile"):
        _assert_workflow_profiles(text, repo_root)


@pytest.mark.parametrize("text", ["No profiles", "`api_profile: mixed` without a workflow"])
def test_profile_check_cannot_pass_without_parsed_claims(repo_root: Path, text: str) -> None:
    with pytest.raises(AssertionError, match="No workflow api_profile claims found"):
        _assert_workflow_profiles(text, repo_root)
