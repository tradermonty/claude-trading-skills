"""Issue #507. Reconcile the checked-in inventory with the two smoke definition sources."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import pytest

from scripts import check_skill_deps as deps
from scripts import ci_test_matrix as matrix
from scripts import weekly_sample
from scripts.tests import test_kanchi_personal_smoke as personal_smoke

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs/dev/smoke-sample-coverage.csv"


def nightly(skill, root=ROOT):
    """Mirror smoke_contracts_runner selection before counting any contracts."""
    manifest = root / "skills" / skill / "requirements.txt"
    if not manifest.exists():
        assert skill not in matrix.executable_test_inventory(root), f"missing manifest for {skill}"
        return "no script", False
    entries, errors = deps.parse_requirements(manifest)
    assert not errors, (skill, errors)
    if not any(not entry.optional for entry in entries.values()):
        return "ineligible", False
    if skill in deps.PENDING_SMOKE_CONTRACTS:
        return "pending", False
    contracts = deps.SMOKE_CONTRACTS.get(skill)
    assert contracts, f"missing nightly contract or explicit deferral for {skill}"
    skipped = sum(bool(contract.skip_reason) for contract in contracts)
    if skipped:
        return ("skipped" if skipped == len(contracts) else "partial"), False
    return " + ".join(
        " ".join((Path(contract.script).name, *contract.args)) for contract in contracts
    ), True


def personal_tests():
    """Index the synthetic CLI fixtures without executing or importing a skill."""
    tests = defaultdict(list)
    for name, test in vars(personal_smoke).items():
        if not name.startswith("test_"):
            continue
        marks = {mark.name for mark in getattr(test, "pytestmark", ())}
        assert not marks.intersection({"skip", "skipif", "xfail"}), f"review smoke gap for {name}"
        if hasattr(test, "skill_id"):
            tests[test.skill_id].append(name)
    for case in personal_smoke.CONTRACT["cases"]:
        skill = case["skill"]
        assert case["script"].startswith(f"skills/{skill}/scripts/")
        name = personal_smoke.test_kanchi_public_fictional_cli_contract.__name__
        tests[skill].append(f"{name}[{skill}]")
    return {skill: " + ".join(names) for skill, names in tests.items()}


def check_inventory(rows, catalog, personal, root=ROOT, manifest=None):
    manifest = manifest or weekly_sample.load_manifest()
    sample_skills = {entry["skill"] for entry in manifest["sample_skills"]}
    excluded_personal = set(manifest["excluded_personal_skills"])
    listed = [row["skill"] for row in rows]
    assert len(set(listed)) == len(listed), "duplicate catalog ID in coverage inventory"
    assert set(listed) == catalog, f"catalog mismatch: {sorted(set(listed) ^ catalog)}"
    assert personal.keys() <= catalog
    for row in rows:
        skill = row["skill"]
        contract, runnable = nightly(skill, root)
        assert row["nightly"] == contract, f"{skill}: nightly"
        assert row["synthetic_cli"] == personal.get(skill, ""), f"{skill}: synthetic_cli"
        sample = (
            "sample"
            if skill in sample_skills
            else "excluded-personal"
            if skill in excluded_personal
            else "unavailable"
        )
        assert row["weekly_sample"] == sample, f"{skill}: weekly_sample"
        smoke = runnable or skill in personal
        if skill in sample_skills:
            coverage = "both" if smoke else "sample"
        else:
            coverage = "smoke" if smoke else "excluded"
        assert row["coverage"] == coverage, f"{skill}: coverage"
        if coverage == "excluded":
            assert row["reason"].strip(), f"{skill}: reason required"


def test_catalog_inventory():
    with REPORT.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        assert reader.fieldnames == [
            "skill",
            "coverage",
            "nightly",
            "synthetic_cli",
            "weekly_sample",
            "reason",
        ]
        rows = list(reader)
        assert all(None not in row and None not in row.values() for row in rows)
    assert not deps.validate_smoke_contracts(ROOT)
    assert not deps.pending_contract_gaps(ROOT)
    manifest = weekly_sample.load_manifest()
    assert set(manifest["excluded_personal_skills"]) == set(personal_tests())
    check_inventory(
        rows, set(matrix.load_skill_metadata(ROOT)), personal_tests(), manifest=manifest
    )


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"coverage": "smoke"}, "coverage"),
        ({"coverage": "sample", "weekly_sample": "planned"}, "weekly_sample"),
        ({"coverage": "both", "synthetic_cli": "test_unknown"}, "synthetic_cli"),
        ({"nightly": "fake.py --help"}, "nightly"),
        ({"reason": "  "}, "reason"),
    ],
)
def test_reject_unsubstantiated_claims(change, problem, deferred_skill, tmp_path):
    row = {
        "skill": deferred_skill,
        "coverage": "excluded",
        "nightly": "pending",
        "synthetic_cli": "",
        "weekly_sample": "unavailable",
        "reason": "Pending a clean-room CLI contract.",
    }
    with pytest.raises(AssertionError, match=problem):
        check_inventory([{**row, **change}], {row["skill"]}, {}, tmp_path)


@pytest.mark.parametrize("listed", [[], ["stale"], ["skill", "skill"]])
def test_missing_stale_and_duplicate_ids(listed):
    with pytest.raises(AssertionError, match="catalog"):
        check_inventory([{"skill": skill} for skill in listed], {"skill"}, {})


@pytest.fixture
def deferred_skill(tmp_path, monkeypatch):
    skill = "fixture-skill"
    manifest = tmp_path / "skills" / skill / "requirements.txt"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("requests>=2.0\n", encoding="utf-8")
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", (skill,))
    return skill


def test_nightly_eligibility_and_skips(deferred_skill, monkeypatch, tmp_path):
    skill = deferred_skill
    assert nightly(skill, tmp_path) == ("pending", False)
    monkeypatch.setattr(deps, "PENDING_SMOKE_CONTRACTS", ())
    skipped = deps.SmokeContract("", skip_reason="no offline invocation")
    runnable = deps.SmokeContract(f"skills/{skill}/scripts/run.py", ("--help",))
    monkeypatch.setitem(deps.SMOKE_CONTRACTS, skill, [skipped])
    assert nightly(skill, tmp_path) == ("skipped", False)
    monkeypatch.setitem(deps.SMOKE_CONTRACTS, skill, [runnable, skipped])
    assert nightly(skill, tmp_path) == ("partial", False)
    monkeypatch.setitem(deps.SMOKE_CONTRACTS, skill, [runnable])
    assert nightly(skill, tmp_path) == ("run.py --help", True)
    # An optional-only manifest is outside the runner's scope even with a contract.
    manifest = tmp_path / "skills" / skill / "requirements.txt"
    manifest.write_text("requests  # optional: test fallback\n", encoding="utf-8")
    assert nightly(skill, tmp_path) == ("ineligible", False)
