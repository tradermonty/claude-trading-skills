"""Manifest fields that arrive with the evidence release: pins, full-audit evidence, grid provenance."""

import copy
import tempfile
from pathlib import Path

import auditor_manifest as am
import fixture_builder as fb
import pytest

HEX = "a" * 64


def _base_manifest():
    with tempfile.TemporaryDirectory() as tmp:
        return copy.deepcopy(fb.standard_case(Path(tmp) / "c").manifest)


BASE = _base_manifest()


def _manifest(**over):
    base = copy.deepcopy(BASE)
    base["artifacts"] = base["artifacts"] + over.pop("artifacts", [])
    base.update(over)
    return base


def _artifact(aid, role):
    return {"id": aid, "path": f"{aid}.json", "sha256": HEX, "role": role, "scope": {}}


def test_expected_pins_are_parsed():
    m = _manifest(
        artifacts=[_artifact("pan", "upstream_report"), _artifact("drf", "strategy_draft")],
        upstream_evidence=[
            {
                "artifact_id": "pan",
                "kind": "research_panel_check",
                "expected": {"check_hash": HEX, "input_hash": "b" * 64},
                "accepted_gate_flags": ["look_ahead_unchecked"],
            },
            {
                "artifact_id": "pan",
                "kind": "edge_strategy_review",
                "expected": {"draft_id": "draft-1", "draft_artifact_id": "drf"},
            },
        ],
    )
    out = am.validate_manifest(m)
    assert out["errors"] == []
    first, second = out["upstream_evidence"]
    assert first["expected"] == {"check_hash": HEX, "input_hash": "b" * 64}
    assert first["accepted_gate_flags"] == ["look_ahead_unchecked"]
    assert second["expected"] == {"draft_id": "draft-1", "draft_artifact_id": "drf"}


@pytest.mark.parametrize(
    "expected",
    [
        {"check_hash": "ABC"},
        {"check_hash": 5},
        {"input_hash": ["x"]},
        {"draft_id": 5},
        {"draft_id": ""},
        {"draft_artifact_id": "Not An Id"},
        "text",
        ["x"],
    ],
)
def test_bad_expected_pins_are_manifest_errors(expected):
    m = _manifest(
        artifacts=[_artifact("pan", "upstream_report")],
        upstream_evidence=[
            {"artifact_id": "pan", "kind": "research_panel_check", "expected": expected}
        ],
    )
    assert am.validate_manifest(m)["errors"]


def test_missing_expected_is_empty_pins():
    m = _manifest(
        artifacts=[_artifact("pan", "upstream_report")],
        upstream_evidence=[{"artifact_id": "pan", "kind": "research_panel_check"}],
    )
    out = am.validate_manifest(m)
    assert out["errors"] == [] and out["upstream_evidence"][0]["expected"] == {}


def _full(**over):
    base = {
        "frozen_rules_artifact": "rules",
        "code_artifact": "code",
        "code_ref": None,
        "environment_artifact": "env",
        "data_artifacts": ["dat"],
        "seeds": [7],
        "replay": ["rep"],
        "perturbation": ["per"],
        "sensitivity": ["sen"],
    }
    base.update(over)
    return base


FULL_ARTIFACTS = [
    ("rules", "frozen_rules"),
    ("code", "code_snapshot"),
    ("env", "environment_record"),
    ("dat", "other"),
    ("rep", "replay_evidence"),
    ("per", "perturbation_evidence"),
    ("sen", "sensitivity_evidence"),
]


def test_full_audit_evidence_is_parsed_in_full():
    m = _manifest(
        artifacts=[_artifact(a, r) for a, r in FULL_ARTIFACTS],
        full_audit_evidence=_full(code_ref={"repo": "example/repo", "commit": "abc1234"}),
    )
    out = am.validate_manifest(m)
    assert out["errors"] == []
    fa = out["full_audit_evidence"]
    assert fa["frozen_rules_artifact"] == "rules" and fa["seeds"] == [7]
    assert fa["code_ref"] == {"repo": "example/repo", "commit": "abc1234"}
    assert fa["replay"] == ["rep"] and fa["data_artifacts"] == ["dat"]
    assert sorted(fa["artifact_ids"]) == sorted(a for a, _ in FULL_ARTIFACTS)


@pytest.mark.parametrize(
    "over",
    [
        {"frozen_rules_artifact": "code"},
        {"code_artifact": "rules"},
        {"environment_artifact": "dat-missing"},
        {"replay": ["per"]},
        {"perturbation": ["rep"]},
        {"sensitivity": ["rep"]},
        {"seeds": [True]},
        {"seeds": ["7"]},
        {"code_ref": {"repo": 5, "commit": "abc1234"}},
        {"code_ref": {"repo": "r", "commit": "not a commit!"}},
        {"code_ref": "x"},
        {"data_artifacts": "dat"},
    ],
)
def test_full_audit_evidence_references_are_checked(over):
    m = _manifest(
        artifacts=[_artifact(a, r) for a, r in FULL_ARTIFACTS], full_audit_evidence=_full(**over)
    )
    assert am.validate_manifest(m)["errors"]


def test_sensitivity_grid_provenance_field_is_accepted():
    m = _manifest()
    m["claim"]["provenance"]["sensitivity_grid"] = {"fixed_before_testing": True}
    assert am.validate_manifest(m)["errors"] == []
