"""selection_logic_version in the committed selected-set payload (issue #344)."""

from __future__ import annotations

import hashlib
import json
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import manage_run_state as RUN_STATE
import research_contract as RC
import skill_version as VERSION

ASSETS = SCRIPTS_DIR.parent / "assets"
AUDIT = json.loads((ASSETS / "broad-screen-audit.example.json").read_text(encoding="utf-8"))
EXAMPLE = json.loads((ASSETS / "candidate-input.example.json").read_text(encoding="utf-8"))


def _digest(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def test_examples_record_selection_logic_version_and_matching_digest():
    plan = AUDIT["deep_dive_plan"]
    payload = plan["commitment_payload"]
    assert payload["selection_logic_version"] == VERSION.SELECTION_LOGIC_VERSION
    digest = _digest(payload)
    assert plan["selected_set_sha256"] == digest

    shortlist = json.loads(
        (ASSETS / "broad-screen-shortlist.example.json").read_text(encoding="utf-8")
    )
    assert shortlist["deep_dive_plan"]["commitment_payload"] == payload
    assert shortlist["deep_dive_plan"]["selected_set_sha256"] == digest

    embedded = EXAMPLE["screening_audit"]["deep_dive_plan"]
    assert embedded["commitment_payload"] == payload
    assert embedded["selected_set_sha256"] == digest


def test_manage_run_state_requires_matching_logic_version():
    audit = deepcopy(AUDIT)
    assert RUN_STATE._validate_selection(dict(audit), audit) == ("sufficient", "selected")

    wrong = deepcopy(AUDIT)
    wrong["deep_dive_plan"]["commitment_payload"]["selection_logic_version"] = "old-logic"
    with pytest.raises(RUN_STATE.RunStateError, match="commitment_payload"):
        RUN_STATE._validate_selection(dict(wrong), wrong)

    missing = deepcopy(AUDIT)
    missing["deep_dive_plan"]["commitment_payload"].pop("selection_logic_version")
    with pytest.raises(RUN_STATE.RunStateError, match="commitment_payload"):
        RUN_STATE._validate_selection(dict(missing), missing)


def test_research_contract_rejects_missing_logic_version():
    analysis_as_of = datetime.fromisoformat(EXAMPLE["analysis_as_of"])
    source_index, _, _, _ = RC.validate_source_ledger(EXAMPLE["global_sources"], [], analysis_as_of)
    _, valid, _, review = RC.validate_screening_audit(
        AUDIT,
        EXAMPLE["screening_funnel"],
        source_index,
        analysis_as_of,
        ASSETS,
        EXAMPLE["config"],
    )
    assert valid is True
    assert not any("commitment_payload" in message for message in review)

    tampered = deepcopy(AUDIT)
    tampered["deep_dive_plan"]["commitment_payload"]["selection_logic_version"] = "old-logic"
    _, valid_tampered, _, review_tampered = RC.validate_screening_audit(
        tampered,
        EXAMPLE["screening_funnel"],
        source_index,
        analysis_as_of,
        ASSETS,
        EXAMPLE["config"],
    )
    assert valid_tampered is False
    assert any("commitment_payload" in message for message in review_tampered)
