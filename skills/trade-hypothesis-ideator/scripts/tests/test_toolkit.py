"""Exercise the public research contract without market data or an outside toolkit."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from toolkit import validate_bytes

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "blueprint.json"
READY = "ready_for_research"
PENDING = "requires_resolution"


@pytest.fixture
def design():
    return json.loads(EXAMPLE.read_bytes())


def review(design, profile="composer"):
    return validate_bytes(json.dumps(design).encode(), profile=profile)


def cli(cwd, *args, root=ROOT, code=0):
    proc = subprocess.run(
        [sys.executable, "-E", "-S", "-X", "utf8", str(root / "scripts" / "toolkit.py"), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )
    assert proc.returncode == code, (proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


def test_standalone_public_handoff(tmp_path, design):
    root = tmp_path / "skill"
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns("__pycache__", "tests"))
    path = root / "examples" / "blueprint.json"
    result = cli(tmp_path, "validate", path, "--profile", "composer", "--require-ready", root=root)
    assert result["readiness"] == READY
    assert result["provenance_status"] == "verified"
    assert result["specification_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert design["results"] is None and design["trial_control"]["trials_run"] == 0
    assert design["universe"]["instruments"][0]["symbol"] == "SYN-EQ"
    assert [ref["recipe_id"] for ref in design["composer_provenance"]["recipe_refs"]] == [
        "T02",
        "V01",
    ]
    assert design["decision_clock"]["fill_delay_bars"] == 1


def test_legacy_v1_and_exit_codes(tmp_path, design):
    del design["composer_provenance"]
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(design), encoding="utf-8")
    result = cli(tmp_path, "validate", path, "--require-ready")
    assert result["readiness"] == READY
    assert result["provenance_status"] == "absent"
    for flags, code in [((), 0), (("--require-ready",), 1)]:
        result = cli(tmp_path, "validate", path, "--profile", "composer", *flags, code=code)
        assert result["readiness"] == PENDING
    path.write_text("{", encoding="utf-8")
    result = cli(tmp_path, "validate", path, "--require-ready", code=2)
    assert result["readiness"] == "invalid"


def test_unfilled_template_cannot_be_handed_off():
    raw = (ROOT / "assets" / "blueprint-template.json").read_bytes()
    assert "composer_provenance" in json.loads(raw)
    assert validate_bytes(raw, "composer")["readiness"] != READY


def test_catalog_and_lookup(tmp_path):
    data = (ROOT / "references" / "catalog.json").read_bytes()
    assert len(json.loads(data)["sources"]) == 21
    assert cli(tmp_path, "check-catalog")["card_count"] == 66
    assert len(cli(tmp_path, "list")) == 66
    hits = cli(
        tmp_path, "search", "押し目 平均回帰 volatility", "--kind", "indicator", "--limit", "3"
    )
    assert len(hits) == 3 and all(hit["kind"] == "indicator" for hit in hits)
    ids = ["E-REVERSAL", "I-RSI", "I-RV", "R-VOL-TARGET"]
    assert [card["id"] for card in cli(tmp_path, "show", *ids)] == ids
    assert cli(tmp_path, "show", "V01", code=2)["ids"] == ["V01"]


def test_mapping_coverage_and_gaps(tmp_path):
    result = cli(tmp_path, "check-mappings")
    assert result["counts"] == {"reviewed": 5, "partial": 5, "unmapped": 106}
    assert len(result["unresolved"]) == 111 and all(result["unresolved"].values())
    data = json.loads((ROOT / "references" / "recipe-component-map.json").read_bytes())
    assert {x["recipe_id"] for x in data["mappings"] if x["components"]} == {
        "T01",
        "T02",
        "T03",
        "T11",
        "R01",
        "F12",
        "V01",
        "V09",
        "V11",
        "V14",
    }


@pytest.mark.parametrize("mutation", ["unknown", "role", "version", "duplicate", "gap", "digest"])
def test_rejects_corrupted_mappings(tmp_path, mutation):
    root = tmp_path / "skill"
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns("__pycache__", "tests"))
    path = root / "references" / "recipe-component-map.json"
    mapping = json.loads(path.read_bytes())
    rows = mapping["mappings"]
    component = rows[0]["components"][0]
    if mutation == "unknown":
        component["component_id"] = "I-NONEXISTENT"
    elif mutation == "role":
        component["role"] = "exit"
    elif mutation == "version":
        component["version"] = "0.0.0"
    elif mutation == "duplicate":
        rows.append(rows[0])
    elif mutation == "gap":
        next(row for row in rows if row["status"] == "partial")["uncovered_parts"] = []
    else:
        mapping["recipe_catalog"]["sha256"] = "0" * 64
    path.write_text(json.dumps(mapping), encoding="utf-8")
    assert cli(tmp_path, "check-mappings", root=root, code=2)["errors"]


@pytest.mark.parametrize(
    ("section", "field", "value", "state"),
    [
        ("features", "lag_bars", -1, "invalid"),
        ("features", "output_unit", "return_std_annual", "invalid"),
        ("decision_clock", "same_bar_fill", True, "invalid"),
        ("position_sizing", "target_volatility_unit", "price", "invalid"),
        ("position_sizing", "volatility_floor", 0, "invalid"),
        ("position_sizing", "max_gross_security_weight", 2, "invalid"),
        ("position_sizing", "method", "voltarget", "invalid"),
        ("trial_control", "planned_trials", 11, "invalid"),
        ("data_contracts", "status", "requires_acquisition", PENDING),
        ("data_contracts", "status", "proxy", PENDING),
    ],
)
def test_declared_constraints_and_data_readiness(design, section, field, value, state):
    section = design[section]
    obj = section[0] if isinstance(section, list) else section
    obj[field] = value
    result = review(design)
    assert result["readiness"] == state, result


def test_embedded_leverage_needs_permission_and_a_model(design):
    design["universe"]["instruments"][0]["embedded_leverage"] = 2
    assert review(design)["readiness"] == "invalid"
    design["constraints"]["leveraged_products_allowed"] = True
    assert review(design)["readiness"] == PENDING


@pytest.mark.parametrize("profile", ["generic", "composer"])
@pytest.mark.parametrize("has_provenance", [False, True])
def test_missing_indicator_definition_blocks_handoff_only(design, profile, has_provenance):
    design["features"].pop(0)  # I-SMA remains selected for the monthly gate.
    if not has_provenance:
        del design["composer_provenance"]
    result = review(design, profile)
    if profile == "generic" and not has_provenance:
        assert result["readiness"] == READY
    else:
        assert result["readiness"] == PENDING
        assert any(w["blocking"] and "I-SMA" in w["message"] for w in result["warnings"])


def test_measured_stage_needs_provenance(design):
    design["research_status"] = "backtested"
    design["results"] = {"metrics": {"trades": 1}}
    assert review(design)["readiness"] == "invalid"


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e400", "1e-999", "9" * 400])
def test_unsafe_numbers_even_in_freeform_fields(design, token):
    design["extra"] = "VALUE"
    raw = json.dumps(design).replace('"VALUE"', token).encode()
    assert validate_bytes(raw)["readiness"] == "invalid"


@pytest.mark.parametrize("profile", ["generic", "composer"])
@pytest.mark.parametrize("ids", [["B117"], ["B117", "B116", "B001"], ["B116", "B117", "B117"]])
def test_catalog_sources_must_match_without_duplicates(design, profile, ids):
    design["composer_provenance"]["recipe_refs"][1]["source_ids"] = ids
    assert review(design, profile)["readiness"] == "invalid"


def test_source_order_is_not_significant(design):
    design["composer_provenance"]["recipe_refs"][1]["source_ids"].reverse()
    assert review(design)["readiness"] == READY


@pytest.mark.parametrize(
    ("key", "value"),
    [("schema_version", "v0"), ("origin", "unknown"), ("recipe_refs", {})],
)
def test_generic_checks_present_extensions(design, key, value):
    design["composer_provenance"][key] = value
    assert review(design, "generic")["readiness"] == "invalid"


def test_missing_snapshot_does_not_reinterpret_old_recipe(design):
    ext = design["composer_provenance"]
    ext["recipe_refs"][0]["recipe_id"] = "T99"
    assert review(design)["readiness"] == "invalid"
    del ext["recipe_catalog"]["sha256"]
    assert review(design)["readiness"] == PENDING
    ext["recipe_catalog"]["namespace"] = "strategy-design-toolkit"
    assert review(design)["readiness"] == "invalid"


def test_unavailable_component_checked_only_against_local_contracts(design):
    ext = design["composer_provenance"]
    ext["component_catalog"]["sha256"] = "0" * 64
    design["features"][0]["card_id"] = "I-RETIRED"
    design["selected_cards"][1]["id"] = "I-RETIRED"
    ext["recipe_refs"][0]["component_bindings"][1]["component_id"] = "I-RETIRED"
    assert review(design)["readiness"] == PENDING
    design["features"][0]["lag_bars"] = -1
    assert review(design)["readiness"] == "invalid"


@pytest.fixture
def custom_edge():
    return {
        "id": "C-FIXTURE",
        "version": "1.0.0",
        "kind": "edge",
        "name": "Synthetic price cycle",
        "definition": "The fixture price rises during half of each deterministic cycle.",
        "allowed_roles": ["edge"],
        "outputs": [],
        "evidence": {"source_ids": [], "limits": "Synthetic only."},
    }


def test_binding_requires_selection_even_for_custom_components(design, custom_edge):
    design["custom_cards"].append(custom_edge)
    binding = design["composer_provenance"]["recipe_refs"][0]["component_bindings"][0]
    binding["component_id"] = custom_edge["id"]
    assert review(design, "generic")["readiness"] == "invalid"
    design["selected_cards"][0]["id"] = custom_edge["id"]
    assert review(design)["readiness"] == READY


def test_custom_design_needs_no_recipe_or_invented_source(design, custom_edge):
    ext = design["composer_provenance"]
    ext.update(origin="custom_design", recipe_refs=[])
    assert review(design)["readiness"] != READY
    ext["custom_origin"] = {
        "description": custom_edge["definition"],
        "why_no_recipe": "The mechanism is specific to the fixture.",
        "source_refs": [],
    }
    design["custom_cards"].append(custom_edge)
    design["selected_cards"][0]["id"] = custom_edge["id"]
    assert review(design)["readiness"] == READY
    ext["custom_origin"]["source_refs"] = ["B999"]
    assert review(design)["readiness"] == "invalid"
