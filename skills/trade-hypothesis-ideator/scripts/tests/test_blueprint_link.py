"""Pass 2 checks the stored design independently of card scores and title inference."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from pipeline.blueprint_link import check_blueprint_ref
from pipeline.format_output import build_markdown_report
from pipeline.normalize import validate_raw_hypotheses
from pipeline.strategy_exporter import (
    build_metadata_json,
    build_strategy_yaml,
    can_export,
    export_candidate,
    infer_entry_family,
)
from run_hypothesis_ideator import _export_strategies

SKILL = Path(__file__).resolve().parents[2]


@pytest.fixture
def linked(tmp_path, base_hypothesis_card):
    raw = (SKILL / "examples/blueprint.json").read_bytes()
    (tmp_path / "design.json").write_bytes(raw)
    return dict(
        base_hypothesis_card,
        blueprint_ref={
            "path": "design.json",
            "hypothesis_id": base_hypothesis_card["hypothesis_id"],
            "specification_sha256": hashlib.sha256(raw).hexdigest(),
        },
    )


def run_pass2(tmp_path, cards, *args, scripts=SKILL / "scripts"):
    path = tmp_path / "cards.json"
    path.write_text(json.dumps({"hypotheses": cards}), encoding="utf-8")
    out = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            "-S",
            str(scripts / "run_hypothesis_ideator.py"),
            "--input",
            str(SKILL / "examples/example_input.json"),
            "--hypotheses",
            str(path),
            "--output-dir",
            str(out),
            *args,
        ],
        text=True,
        capture_output=True,
    )
    assert "Traceback" not in result.stderr, result.stderr
    assert (out / "output_bundle.json").exists(), result.stderr
    return (
        result,
        json.loads((out / "output_bundle.json").read_bytes()),
        (out / "hypothesis_report.md").read_text(encoding="utf-8"),
    )


def test_unlinked_pass2_needs_no_catalog_or_toolkit(tmp_path, base_hypothesis_card):
    scripts = SKILL / "scripts"
    shutil.copy(scripts / "run_hypothesis_ideator.py", tmp_path)
    shutil.copytree(
        scripts / "pipeline",
        tmp_path / "pipeline",
        ignore=shutil.ignore_patterns("blueprint_link.py", "__pycache__"),
    )
    result, bundle, report = run_pass2(tmp_path, [base_hypothesis_card], scripts=tmp_path)
    assert result.returncode == 0
    assert bundle["hypotheses"] == [base_hypothesis_card]
    assert "Blueprint" not in report


def test_rechecks_single_read_with_explicit_root(linked, tmp_path):
    root = tmp_path / "specs"
    root.mkdir()
    target = root / "design.json"
    (tmp_path / "design.json").rename(target)
    result, bundle, report = run_pass2(tmp_path, [linked], "--blueprint-dir", str(root))
    assert result.returncode == 0
    saved = bundle["hypotheses"][0]
    assert saved["priority_score"] == linked["priority_score"]
    assert saved["blueprint_check"]["readiness"] == "ready_for_research"
    assert saved["blueprint_check"]["execution_support"] == "unsupported"
    for term in (
        "design.json",
        "ready_for_research",
        "unsupported",
        linked["blueprint_ref"]["specification_sha256"],
    ):
        assert term in report

    # The digest covers even a trailing newline. A saved check cannot authorize reuse.
    target.write_bytes(target.read_bytes() + b"\n")
    result, bundle, report = run_pass2(tmp_path, [saved], "--blueprint-dir", str(root))
    assert result.returncode != 0
    assert bundle["hypotheses"][0]["blueprint_check"]["readiness"] == "invalid"
    assert "specification_sha256 differs" in report
    assert "ready_for_research" not in report
    assert "Run MVE" not in report


def test_missing_target_and_spoofed_checks(linked, tmp_path):
    linked["blueprint_check"] = {"readiness": "ready_for_research"}
    (tmp_path / "design.json").unlink()
    assert "ready_for_research" not in build_markdown_report({"hypotheses": [linked]})
    result, bundle, report = run_pass2(tmp_path, [linked])
    assert result.returncode == 0
    assert bundle["hypotheses"][0]["blueprint_check"]["readiness"] == "requires_resolution"
    assert "missing or unreadable" in report and "before testing" in report
    del linked["blueprint_ref"]
    assert validate_raw_hypotheses({"hypotheses": [linked]})
    assert not can_export(linked)


@pytest.mark.parametrize(
    "path", ["../x", "a/../../x", "/x", "C:/x", r"..\x", "https://example.com/x", ".", "x\x00"]
)
def test_unsafe_paths(linked, tmp_path, path):
    linked["blueprint_ref"]["path"] = path
    assert check_blueprint_ref(linked, tmp_path)["readiness"] == "invalid"


def test_symlink_escape(linked, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "design.json").symlink_to(tmp_path / "design.json")
    check = check_blueprint_ref(linked, root)
    assert check["readiness"] == "invalid" and check["specification_sha256"] is None


def test_id_conflict_takes_precedence_over_missing_file(linked, tmp_path):
    linked["hypothesis_id"] = "different-card"
    assert check_blueprint_ref(linked, tmp_path / "missing")["readiness"] == "invalid"


@pytest.mark.parametrize(
    "case,state",
    [
        ("malformed", "invalid"),
        ("source", "invalid"),
        ("provenance", "requires_resolution"),
        ("old_snapshot", "requires_resolution"),
        ("data", "requires_resolution"),
        ("id", "invalid"),
    ],
)
def test_matching_digest_is_insufficient(linked, tmp_path, case, state):
    path = tmp_path / "design.json"
    doc = json.loads(path.read_bytes())
    provenance = doc["composer_provenance"]
    if case == "source":
        provenance["recipe_refs"][1]["source_ids"].pop()
    elif case == "provenance":
        del doc["composer_provenance"]
    elif case == "old_snapshot":
        provenance["recipe_catalog"].update(snapshot_date="2000-01-01", sha256="0" * 64)
    elif case == "data":
        doc["data_contracts"][0].update(
            source="Point-in-time financial statements", status="unavailable"
        )
    elif case == "id":
        doc["hypothesis_id"] = "different-card"
    raw = b"{" if case == "malformed" else json.dumps(doc).encode()
    path.write_bytes(raw)
    linked["blueprint_ref"]["specification_sha256"] = hashlib.sha256(raw).hexdigest()
    check = check_blueprint_ref(linked, tmp_path)
    assert check["readiness"] == state, check
    assert check["errors"] or check["warnings"]


@pytest.mark.parametrize(
    "title", ["30日高値突破・5日目撤退・20日上限", "30-day breakout, day-5 early exit, 20-day cap"]
)
def test_title_cannot_enable_lossy_conversion(linked, tmp_path, title):
    # This incomplete draft has explicit exits. Neither language may trigger
    # substitution of the keyword-based exporter's 7% stop or default target.
    entry = "Enter next open after C[t] exceeds max(H[t-30:t]), excluding t."
    exit_rule = (
        "Count the entry bar as day 1. Exit next open if day 5 closes below "
        "the breakout level. Otherwise exit after day 20 at next open."
    )
    raw = json.dumps(
        {
            "schema_version": "strategy-blueprint/v1",
            "strategy_id": "draft-breakout",
            "rules": {"entry": entry, "exit": exit_rule},
            "results": None,
        }
    ).encode()
    path = tmp_path / "design.json"
    path.write_bytes(raw)
    linked["blueprint_ref"]["specification_sha256"] = hashlib.sha256(raw).hexdigest()
    linked.update(
        title=title,
        confidence="high",
        recommendation="pursue",
        thesis=title,
        proposed_rule_changes=[
            {"component": "entry_logic", "change": entry},
            {"component": "exit_logic", "change": exit_rule},
        ],
    )
    result, bundle, report = run_pass2(tmp_path, [linked], "--export-strategies")
    assert result.returncode != 0
    assert bundle["hypotheses"][0]["proposed_rule_changes"] == linked["proposed_rule_changes"]
    assert path.read_bytes() == raw
    assert "invalid" in report and title in report
    assert infer_entry_family(linked) is None
    assert not can_export(linked)
    for builder in (build_strategy_yaml, build_metadata_json):
        with pytest.raises(ValueError, match="Blueprint"):
            builder(linked, "candidate")
    assert export_candidate(linked, tmp_path) is None
    assert not list(tmp_path.rglob("*.yaml"))


@pytest.mark.parametrize("ref", [None, {}, {"path": "valid.json"}])
def test_malformed_ref_never_becomes_legacy_card(base_hypothesis_card, ref):
    card = dict(base_hypothesis_card, blueprint_ref=ref)
    assert validate_raw_hypotheses({"hypotheses": [card]})
    assert not can_export(card)


def test_mixed_batch_refused_before_any_conversion(linked, tmp_path, base_hypothesis_card):
    other = deepcopy(base_hypothesis_card)
    other.update(hypothesis_id="H-002", title="Pivot breakout", mechanism="Trend persistence")
    assert can_export(other)
    cards = [other, linked]
    with pytest.raises(ValueError, match="Blueprint"):
        _export_strategies(cards, tmp_path)
    result, bundle, report = run_pass2(tmp_path, cards, "--export-strategies")
    assert result.returncode != 0 and "No strategies exported" in result.stderr
    assert bundle["warnings"] and "unsupported" in report
    assert not list(tmp_path.rglob("strategy_exports.json"))
    assert not list(tmp_path.rglob("strategies"))


@pytest.mark.parametrize("case", ["collision", "symlink", "hardlink"])
def test_refusal_preserves_blueprint_and_report_targets(linked, tmp_path, case):
    import os

    from run_hypothesis_ideator import _run_pass2

    src = tmp_path / "design.json"
    original = src.read_bytes()
    out = tmp_path / "output_bundle.json"
    if case == "collision":
        src.rename(out)
        linked["blueprint_ref"]["path"] = out.name
        linked["blueprint_ref"]["hypothesis_id"] = "wrong-id"
    elif case == "symlink":
        out.symlink_to(src)
        linked["blueprint_ref"]["path"] = "../outside-root"
    else:
        os.link(src, out)
    cards = tmp_path / "cards.json"
    cards.write_text(json.dumps({"hypotheses": [linked]}), encoding="utf-8")
    assert _run_pass2({}, cards, tmp_path, False) != 0
    assert out.read_bytes() == original
    assert not (tmp_path / "hypothesis_report.md").exists()


def test_duplicate_key_cannot_hide_linked_batch(linked, tmp_path, base_hypothesis_card):
    from run_hypothesis_ideator import _run_pass2

    cards = tmp_path / "cards.json"
    cards.write_text(
        '{"hypotheses":'
        + json.dumps([linked])
        + ',"hypotheses":'
        + json.dumps([base_hypothesis_card])
        + "}",
        encoding="utf-8",
    )
    assert _run_pass2({}, cards, tmp_path, True) != 0
    assert not (tmp_path / "strategies").exists()
    assert not (tmp_path / "strategy_exports.json").exists()


@pytest.mark.parametrize(
    "marker", [{"schema_version": "strategy-blueprint/v1"}, {"composer_provenance": {}}]
)
def test_design_payloads_cannot_be_converted(base_hypothesis_card, marker):
    doc = dict(marker, title="Breakout")
    with pytest.raises(ValueError, match="Blueprint"):
        build_strategy_yaml(doc, "candidate")
    card = dict(base_hypothesis_card, **marker)
    assert validate_raw_hypotheses({"hypotheses": [card]})
    assert not can_export(card)
