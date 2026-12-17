"""Manifest validation details."""

import auditor_manifest as am
import fixture_builder as fb
import pytest
from auditor_io import ManifestError


def _manifest(**over):
    m = {
        "schema": "trading_strategy_audit_manifest",
        "schema_version": "1.0",
        "run_id": "r1",
        "requested_mode": "standard_audit",
        "as_of": "2025-01-15",
        "claim": fb.base_claim(),
    }
    m.update(over)
    return m


def test_valid_minimal_manifest_has_no_errors():
    assert am.validate_manifest(_manifest())["errors"] == []


@pytest.mark.parametrize(
    "schema,version",
    [("x", "1.0"), ("trading_strategy_audit_manifest", "2.0"), (None, None), (5, 1.0)],
)
def test_schema_mismatch_raises(schema, version):
    with pytest.raises(ManifestError):
        am.validate_manifest({"schema": schema, "schema_version": version})


def test_unknown_top_level_fields_are_noted_not_errors():
    m = am.validate_manifest(_manifest(extra_note="hello", another=1))
    assert m["errors"] == [] and m["unknown_fields"] == ["another", "extra_note"]


@pytest.mark.parametrize("run_id", ["", "-bad", "a" * 200, "has space", 5, None])
def test_run_id_regex(run_id):
    assert am.validate_manifest(_manifest(run_id=run_id))["errors"]


def test_duplicate_artifact_ids_and_missing_refs():
    art = {"id": "a1", "path": "x.csv", "sha256": "a" * 64, "role": "other"}
    m = am.validate_manifest(_manifest(artifacts=[art, dict(art)]))
    assert any("duplicate" in e["message"] for e in m["errors"])
    m = am.validate_manifest(
        _manifest(
            series=[
                {
                    "id": "s",
                    "artifact_id": "ghost",
                    "role": "strategy",
                    "value_column": "nav",
                    "currency": "USD",
                    "flow_treatment": "none",
                }
            ]
        )
    )
    assert m["errors"]


def test_currency_must_match_claim():
    series = {
        "id": "s",
        "artifact_id": "a1",
        "role": "strategy",
        "value_column": "nav",
        "currency": "EUR",
        "flow_treatment": "none",
    }
    art = {"id": "a1", "path": "x.csv", "sha256": "a" * 64, "role": "series_csv"}
    m = am.validate_manifest(_manifest(series=[series], artifacts=[art]))
    assert any("claim.units.currency" in e["message"] for e in m["errors"])


def test_only_one_strategy_series():
    art = {"id": "a1", "path": "x.csv", "sha256": "a" * 64, "role": "series_csv"}
    s = {
        "artifact_id": "a1",
        "role": "strategy",
        "value_column": "nav",
        "currency": "USD",
        "flow_treatment": "none",
    }
    m = am.validate_manifest(
        _manifest(series=[dict(s, id="s1"), dict(s, id="s2")], artifacts=[art])
    )
    assert any("exactly one strategy" in e["message"] for e in m["errors"])


def test_stop_rule_kind_and_required_checks_allowlist():
    claim = fb.base_claim(
        required_checks=["A99"],
        decision_criteria={"min_worthwhile_improvement": 0.01, "stop_rules": [{"kind": "bogus"}]},
    )
    errs = am.validate_manifest(_manifest(claim=claim))["errors"]
    paths = " ".join(e["path"] for e in errs)
    assert "required_checks" in paths and "stop_rules" in paths


def test_overlapping_stress_windows_rejected():
    windows = [
        {"id": "a", "label": "a", "start": "2024-01-01", "end": "2024-02-01"},
        {"id": "b", "label": "b", "start": "2024-01-15", "end": "2024-03-01"},
    ]
    assert am.validate_manifest(_manifest(stress_windows=windows))["errors"]


def test_artifact_hash_must_be_lowercase_hex():
    for bad in ("A" * 64, "a" * 63, "g" * 64, 5):
        art = {"id": "a1", "path": "x", "sha256": bad, "role": "other"}
        assert am.validate_manifest(_manifest(artifacts=[art]))["errors"]


def test_period_start_before_end():
    claim = fb.base_claim(period={"start": "2024-05-01", "end": "2024-01-01"})
    assert am.validate_manifest(_manifest(claim=claim))["errors"]
