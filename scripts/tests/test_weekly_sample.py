"""Issue #506: weekly live skill sample contract, rendering and CI guard."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from scripts import weekly_sample as ws

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "scripts/tests/fixtures/weekly_sample"
SAMPLE_DATE = "2026-12-25"
AS_OF = "2026-12-24"


def _entry(skill: str) -> dict:
    if skill == "market-breadth-analyzer":
        return {
            "skill": skill,
            "prerequisites_available": True,
            "exit_code": 0,
            "as_of": AS_OF,
            "universe_size": 100,
            "fetched_count": 100,
            "required_field_coverage": 1.0,
            "result_count": 1,
            "result": {
                "composite_score": 45.9,
                "zone": "Neutral",
                "exposure_guidance": "60-75%",
                "data_source": "public_csv",
            },
        }
    if skill == "uptrend-analyzer":
        return {
            "skill": skill,
            "prerequisites_available": True,
            "exit_code": 0,
            "as_of": AS_OF,
            "universe_size": 100,
            "fetched_count": 100,
            "required_field_coverage": 1.0,
            "result_count": 1,
            "result": {
                "composite_score": 42.3,
                "zone": "Neutral",
                "exposure_guidance": "Reduced Exposure (60-80%)",
                "data_source": "public_csv",
            },
        }
    return {
        "skill": skill,
        "prerequisites_available": True,
        "exit_code": 0,
        "as_of": AS_OF,
        "universe_size": 6,
        "fetched_count": 6,
        "required_field_coverage": 1.0,
        "result_count": 1,
        "result": {
            "composite_score": 61.0,
            "regime_label": "Contraction",
            "data_source": "yfinance",
        },
    }


@pytest.fixture
def manifest():
    return ws.load_manifest()


@pytest.fixture
def bundle(manifest):
    return {
        "schema_version": 1,
        "sample_date": SAMPLE_DATE,
        "skills": [_entry(entry["skill"]) for entry in manifest["sample_skills"]],
    }


def _find(bundle: dict, skill: str) -> dict:
    return next(entry for entry in bundle["skills"] if entry["skill"] == skill)


def _spec(manifest: dict, skill: str) -> dict:
    return next(entry for entry in manifest["sample_skills"] if entry["skill"] == skill)


def _extract(entry: dict, fixture: dict) -> dict:
    skill = entry["skill"]
    if skill in {"market-breadth-analyzer", "uptrend-analyzer"}:
        coverage = fixture["evaluation_coverage"]
        result = {
            "composite_score": fixture["composite"]["composite_score"],
            "zone": fixture["composite"]["zone"],
            "exposure_guidance": fixture["composite"]["exposure_guidance"],
            "data_source": "public_csv",
        }
        non_null = sum(value is not None for value in result.values())
        return {
            "skill": skill,
            "prerequisites_available": True,
            "exit_code": 0,
            "as_of": fixture["data_provenance"]["as_of"],
            "universe_size": coverage["universe_size"],
            "fetched_count": coverage["evaluated"],
            "required_field_coverage": non_null / len(result),
            "result_count": 1,
            "result": result,
        }
    components = [
        component
        for component in fixture["components"].values()
        if component["data_available"] and component.get("current_date")
    ]
    result = {
        "composite_score": fixture["composite"]["composite_score"],
        "regime_label": fixture["regime"]["regime_label"],
        "data_source": fixture["metadata"]["data_source"],
    }
    non_null = sum(value is not None for value in result.values())
    quality = fixture["composite"]["data_quality"]
    return {
        "skill": skill,
        "prerequisites_available": True,
        "exit_code": 0,
        "as_of": max(component["current_date"] for component in components),
        "universe_size": quality["total_components"],
        "fetched_count": quality["available_count"],
        "required_field_coverage": non_null / len(result),
        "result_count": 1,
        "result": result,
    }


def test_manifest_matches_catalog_commands_and_fixtures(manifest):
    from scripts import ci_test_matrix as matrix

    catalog = set(matrix.load_skill_metadata(ROOT))
    sample = {entry["skill"] for entry in manifest["sample_skills"]}
    excluded = set(manifest["excluded_personal_skills"])
    assert sample | excluded <= catalog
    assert not sample & excluded
    assert ws.validate_manifest(manifest) == []
    extracted = []
    for entry in manifest["sample_skills"]:
        assert (ROOT / entry["command"][1]).is_file()
        fixture = json.loads((FIXTURES / f"{entry['skill']}.json").read_text(encoding="utf-8"))
        extracted.append(_extract(entry, fixture))
    bundle = {"schema_version": 1, "sample_date": "2026-12-25", "skills": extracted}
    assert ws.validate_bundle(bundle, manifest) == []
    committed = json.loads(
        (ROOT / "docs/_data/weekly-sample/2026-12-25.json").read_text(encoding="utf-8")
    )
    assert committed == bundle
    macro_entry = next(
        entry for entry in manifest["sample_skills"] if entry["skill"] == "macro-regime-detector"
    )
    macro_fixture = json.loads(
        (FIXTURES / "macro-regime-detector.json").read_text(encoding="utf-8")
    )
    macro_fixture["composite"]["composite_score"] = None
    partial = _extract(macro_entry, macro_fixture)
    assert partial["required_field_coverage"] == 2 / 3
    assert (
        ws.validate_bundle(
            {"schema_version": 1, "sample_date": "2026-12-25", "skills": [partial]},
            {**manifest, "sample_skills": [macro_entry]},
        )
        == []
    )
    assert ws.classify_skill(partial, macro_entry, date(2026, 12, 25)) == (
        "DEGRADED",
        "not_evaluable",
    )


def test_manifest_rejects_bad_specs(manifest):
    bad = copy.deepcopy(manifest)
    bad["sample_skills"][0]["max_age_days"] = 31
    assert ("/sample_skills/0", "invalid_manifest") in ws.validate_manifest(bad)
    bad = copy.deepcopy(manifest)
    bad["excluded_personal_skills"].append(bad["sample_skills"][0]["skill"])
    assert ws.validate_manifest(bad)
    bad = copy.deepcopy(manifest)
    bad["sample_skills"][0]["result_fields"]["data_source"]["values"] = ["fmp"]
    assert ("/sample_skills/0", "invalid_manifest") in ws.validate_manifest(bad)
    bad = copy.deepcopy(manifest)
    bad["sample_skills"][0]["result_fields"].pop("data_source")
    assert ("/sample_skills/0", "invalid_manifest") in ws.validate_manifest(bad)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b["skills"][0]["result"].__setitem__("raw_prices", [1, 2]),
        lambda b: b["skills"].__setitem__(0, {**b["skills"][0], "skill": "portfolio-manager"}),
        lambda b: b["skills"].__setitem__(0, {**b["skills"][0], "skill": "not-a-skill"}),
        lambda b: b["skills"].append(copy.deepcopy(b["skills"][0])),
        lambda b: b["skills"].pop(),
        lambda b: b["skills"][0]["result"].__setitem__("composite_score", True),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "[x](https://e)"),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "![x](https://e)"),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "<img src=x>"),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "{{ site.data }}"),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "{% x %}"),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "a|b"),
        lambda b: b["skills"][0]["result"].__setitem__("exposure_guidance", "a" * 81),
        lambda b: b["skills"][0].__setitem__("as_of", "2026-12-30"),
        lambda b: b["skills"][0].__setitem__("required_field_coverage", 1.5),
        lambda b: b["skills"][0].__setitem__("result_count", 101),
        lambda b: b["skills"][0].__setitem__("prerequisites_available", False),
        lambda b: b["skills"][0].__setitem__("exit_code", 1),
        lambda b: b["skills"][0].__setitem__("exit_code", None),
        lambda b: b["skills"][0].__setitem__("fetched_count", 0),
        lambda b: b["skills"][0].__setitem__("result_count", 0),
        lambda b: b["skills"][0].pop("result"),
        lambda b: b.__setitem__("schema_version", 2),
        lambda b: b.__setitem__("extra", "x"),
    ],
)
def test_invalid_bundles_fail_validation(bundle, manifest, mutate):
    mutate(bundle)
    assert ws.validate_bundle(bundle, manifest)


def test_huge_integer_is_a_validation_error_not_an_overflow(bundle, manifest):
    bundle["skills"][0]["result"]["composite_score"] = 10**400
    assert ws.validate_bundle(bundle, manifest)
    bundle = copy.deepcopy(bundle)
    bundle["skills"][0]["required_field_coverage"] = 10**400
    assert ws.validate_bundle(bundle, manifest)


def test_render_refuses_when_existing_data_has_issues(bundle, manifest, tmp_path):
    docs = tmp_path / "docs"
    data_dir = docs / "_data" / "weekly-sample"
    data_dir.mkdir(parents=True)
    (data_dir / "2026-12-18.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ws.DocsIssuesError) as excinfo:
        ws.render_bundle(bundle, manifest, docs)
    assert any("2026-12-18.json" in issue for issue in excinfo.value.issues)
    assert not (docs / "en/weekly-sample/2026-12-25/index.md").exists()


def test_duplicate_json_key_and_non_finite_numbers(tmp_path):
    path = tmp_path / "dup.json"
    path.write_text('{"schema_version": 1, "schema_version": 1}', encoding="utf-8")
    with pytest.raises(ws.ValidationError) as excinfo:
        ws._load_json(path, ws.MAX_BUNDLE_BYTES)
    assert ("/", "duplicate_key") in excinfo.value.issues
    path.write_text('{"x": NaN}', encoding="utf-8")
    with pytest.raises(ws.ValidationError) as excinfo:
        ws._load_json(path, ws.MAX_BUNDLE_BYTES)
    assert ("/", "non_finite_number") in excinfo.value.issues
    path.write_text("{}" + " " * (ws.MAX_BUNDLE_BYTES + 1), encoding="utf-8")
    with pytest.raises(ws.ValidationError) as excinfo:
        ws._load_json(path, ws.MAX_BUNDLE_BYTES)
    assert ("/", "file_too_large") in excinfo.value.issues


def test_classification_statuses_and_priorities(manifest):
    sample = date(2026, 12, 25)
    spec = _spec(manifest, "market-breadth-analyzer")
    base = _entry("market-breadth-analyzer")
    assert ws.classify_skill(base, spec, sample) == ("PASSED", None)

    low = copy.deepcopy(base)
    low["result_count"] = 0
    low["result"] = None
    low["required_field_coverage"] = 0.7
    assert ws.classify_skill(low, spec, sample) == ("DEGRADED", "low_coverage")

    partial = copy.deepcopy(base)
    partial["universe_size"] = 100
    partial["fetched_count"] = 90
    partial["required_field_coverage"] = 1.0
    partial["result_count"] = 1
    assert ws.classify_skill(partial, spec, sample) == ("DEGRADED", "partial_fetch")

    stale = copy.deepcopy(base)
    stale["as_of"] = "2026-12-01"
    assert ws.classify_skill(stale, spec, sample) == ("DEGRADED", "stale_data")
    stale_low = copy.deepcopy(low)
    stale_low["as_of"] = "2026-12-01"
    assert ws.classify_skill(stale_low, spec, sample) == ("DEGRADED", "stale_data")
    low_partial = copy.deepcopy(low)
    low_partial["fetched_count"] = 70
    assert ws.classify_skill(low_partial, spec, sample) == ("DEGRADED", "low_coverage")

    no_matches = copy.deepcopy(base)
    no_matches["result_count"] = 0
    no_matches["result"] = None
    assert ws.classify_skill(no_matches, spec, sample) == ("NO_MATCHES", None)

    zero = copy.deepcopy(base)
    zero["fetched_count"] = 0
    zero["universe_size"] = 0
    zero["required_field_coverage"] = 0.0
    zero["result_count"] = 0
    zero["result"] = None
    zero["as_of"] = "2026-12-01"
    assert ws.classify_skill(zero, spec, sample) == ("FAILED", "provider_failure")

    failed = {
        "skill": "market-breadth-analyzer",
        "prerequisites_available": True,
        "exit_code": 2,
    }
    assert ws.classify_skill(failed, spec, sample) == ("FAILED", "nonzero_exit")
    skipped = {
        "skill": "market-breadth-analyzer",
        "prerequisites_available": False,
        "exit_code": None,
    }
    assert ws.classify_skill(skipped, spec, sample) == ("SKIPPED", "prerequisites_missing")

    macro_spec = _spec(manifest, "macro-regime-detector")
    macro = _entry("macro-regime-detector")
    macro["fetched_count"] = 3
    macro["required_field_coverage"] = 2 / 3
    macro["result"]["composite_score"] = None
    assert ws.classify_skill(macro, macro_spec, sample) == ("DEGRADED", "not_evaluable")
    macro_zero = copy.deepcopy(macro)
    macro_zero["fetched_count"] = 6
    macro_zero["required_field_coverage"] = 1.0
    macro_zero["result_count"] = 0
    macro_zero["result"] = None
    assert ws.classify_skill(macro_zero, macro_spec, sample) == ("NO_MATCHES", None)


def test_render_pages_failed_and_skipped_are_visible(bundle, manifest, tmp_path):
    failed = {
        "skill": "uptrend-analyzer",
        "prerequisites_available": True,
        "exit_code": 2,
    }
    bundle["skills"][1] = failed
    bundle["skills"][0]["prerequisites_available"] = False
    bundle["skills"][0]["exit_code"] = None
    for key in (
        "as_of",
        "universe_size",
        "fetched_count",
        "required_field_coverage",
        "result_count",
        "result",
    ):
        bundle["skills"][0].pop(key)
    docs = tmp_path / "docs"
    (docs / "_data/weekly-sample").mkdir(parents=True)
    (docs / "_data/weekly-sample/2026-12-25.json").write_text(json.dumps(bundle), encoding="utf-8")
    written = ws.render_bundle(bundle, manifest, docs)
    assert len(written) == 4
    en = (docs / "en/weekly-sample/2026-12-25/index.md").read_text(encoding="utf-8")
    ja = (docs / "ja/weekly-sample/2026-12-25/index.md").read_text(encoding="utf-8")
    assert "SKIPPED" in en and "FAILED" in en and "PASSED" in en
    assert "not investment advice" in en
    assert "投資助言ではありません" in ja
    assert "parent: Weekly sample" in en
    assert "parent: 週次サンプル" in ja
    assert "nav_exclude: true" in en
    assert "generated: true" in en
    assert "lang_peer: /ja/weekly-sample/2026-12-25/" in en
    first = en
    ws.render_bundle(bundle, manifest, docs)
    assert (docs / "en/weekly-sample/2026-12-25/index.md").read_text(encoding="utf-8") == first
    assert ws.check_docs(docs, manifest) == []


def test_check_docs_detects_tampering_and_unexpected_files(bundle, manifest, tmp_path):
    docs = tmp_path / "docs"
    data_dir = docs / "_data/weekly-sample"
    data_dir.mkdir(parents=True)
    (data_dir / "2026-12-25.json").write_text(json.dumps(bundle), encoding="utf-8")
    ws.render_bundle(bundle, manifest, docs)
    assert ws.check_docs(docs, manifest) == []
    page = docs / "en/weekly-sample/2026-12-25/index.md"
    page.write_text("tampered", encoding="utf-8")
    assert any("out of date" in issue for issue in ws.check_docs(docs, manifest))
    ws.render_bundle(bundle, manifest, docs)
    extra = docs / "ja/weekly-sample/stray.md"
    extra.write_text("stray", encoding="utf-8")
    assert any("unexpected weekly sample page" in issue for issue in ws.check_docs(docs, manifest))
    extra.unlink()
    page.unlink()
    assert any("missing weekly sample page" in issue for issue in ws.check_docs(docs, manifest))


def test_check_docs_rejects_bad_data_files_and_empty_directories(bundle, manifest, tmp_path):
    docs = tmp_path / "docs"
    data_dir = docs / "_data/weekly-sample"
    data_dir.mkdir(parents=True)
    (data_dir / "2026-12-25.json").write_text(json.dumps(bundle), encoding="utf-8")
    ws.render_bundle(bundle, manifest, docs)
    assert ws.check_docs(docs, manifest) == []
    (data_dir / "2026-12-25.json").write_text("{broken", encoding="utf-8")
    issues = ws.check_docs(docs, manifest)
    assert any("invalid_json" in issue for issue in issues)
    (data_dir / "2026-12-25.json").write_text(json.dumps(bundle), encoding="utf-8")
    mismatched = copy.deepcopy(bundle)
    mismatched["sample_date"] = "2026-12-24"
    (data_dir / "2026-12-26.json").write_text(json.dumps(mismatched), encoding="utf-8")
    issues = ws.check_docs(docs, manifest)
    assert any("sample_date does not match file name" in issue for issue in issues)
    (data_dir / "2026-12-26.json").unlink()
    (data_dir / "notes.txt").write_text("x", encoding="utf-8")
    assert any(
        "unexpected weekly sample data file" in issue for issue in ws.check_docs(docs, manifest)
    )
    (data_dir / "notes.txt").unlink()
    extra_dir = data_dir / "empty"
    extra_dir.mkdir()
    issues = ws.check_docs(docs, manifest)
    assert any("unexpected weekly sample data directory" in issue for issue in issues)
    extra_dir.rmdir()
    assert ws.check_docs(docs, manifest) == []


def test_render_rejects_traversal_and_outside_docs_root(bundle, manifest, tmp_path):
    bad = copy.deepcopy(bundle)
    bad["sample_date"] = "../escape"
    with pytest.raises(ws.ValidationError):
        ws.render_bundle(bad, manifest, tmp_path / "docs")
    docs = tmp_path / "docs"
    with pytest.raises(ws.ValidationError):
        ws._write_text(tmp_path / "outside.md", "x", docs)


def test_cli_validation_does_not_echo_secret_keys_or_values(bundle, tmp_path, capsys):
    sentinel_key = "SECRET_KEY_SENTINEL_506"
    sentinel_value = "SECRET_VALUE_SENTINEL_506"
    bundle["skills"][0]["result"][sentinel_key] = sentinel_value
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    assert ws.main(["validate", str(path)]) == 1
    captured = capsys.readouterr()
    assert sentinel_key not in captured.out + captured.err
    assert sentinel_value not in captured.out + captured.err
    assert "result_unknown_field" in captured.err


def test_cli_validate_render_and_check_docs(bundle, tmp_path, capsys):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    assert ws.main(["validate", str(path)]) == 0
    docs = tmp_path / "docs"
    (docs / "_data/weekly-sample").mkdir(parents=True)
    (docs / "_data/weekly-sample/2026-12-25.json").write_text(json.dumps(bundle), encoding="utf-8")
    assert ws.main(["render", str(path), "--docs-root", str(docs)]) == 0
    assert docs.exists()
    assert ws.main(["check-docs", "--docs-root", str(docs)]) == 0
    assert "valid" in capsys.readouterr().out


def test_committed_weekly_sample_bundles_validate_and_match_pages(manifest):
    docs = ROOT / "docs"
    data_files = sorted((docs / "_data/weekly-sample").glob("*.json"))
    assert data_files
    for path in data_files:
        bundle = ws._load_json(path, ws.MAX_BUNDLE_BYTES)
        assert ws.validate_bundle(bundle, manifest) == []
        assert bundle["sample_date"] == path.stem
    assert ws.check_docs(docs, manifest) == []
    corrupted = json.loads(data_files[0].read_text(encoding="utf-8"))
    corrupted["skills"][0]["result"]["raw_prices"] = [1, 2]
    assert ws.validate_bundle(corrupted, manifest)


def test_excluded_personal_skills_match_synthetic_cli_inventory():
    from scripts.tests.test_smoke_sample_coverage import personal_tests

    manifest = ws.load_manifest()
    assert set(manifest["excluded_personal_skills"]) == set(personal_tests())
