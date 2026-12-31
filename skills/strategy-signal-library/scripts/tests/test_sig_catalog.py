"""Verify the executable projection stays aligned with the ideator's card contracts."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import sig_catalog as catalog
from sig_common import parse_json


@pytest.fixture
def study():
    return json.loads((SCRIPTS.parent / "assets/example/study.json").read_text(encoding="utf-8"))


def test_matches_ideator_card_versions_roles_and_scales():
    source = SCRIPTS.parents[1] / "trade-hypothesis-ideator/references/catalog.json"
    cards = {card["id"]: card for card in json.loads(source.read_bytes())["cards"]}
    assert set(catalog.CARDS) == {
        "I-RSI",
        "I-RETURN",
        "I-SMA",
        "I-VOLUME-RATIO",
        "I-DONCHIAN",
        "I-RV",
    }
    for name, item in catalog.CARDS.items():
        for key in ("allowed_roles", "version", "outputs"):
            assert item[key] == cards[name][key]


def test_parameter_identity_versioning_and_aliases(study, monkeypatch):
    def identity():
        compiled = catalog.compile_catalog(study)
        return compiled["features"]["upper"]["parameter_id"], compiled["conditions"]["breakout"][
            "rule_id"
        ]

    ids = identity()
    study["conditions"][0]["id"] = "other_name"
    study["conditions"][0]["right"] = "another_alias"
    study["blueprint"]["features"][0]["id"] = "another_alias"
    assert catalog.compile_catalog(study)["conditions"]["other_name"]["rule_id"] == ids[1]
    study["conditions"][0].update(id="breakout", right="upper")
    feature = study["blueprint"]["features"][0]
    feature["id"] = "upper"
    for key in ("lookback_bars", "lag_bars"):
        feature[key] += 1
        assert all(a != b for a, b in zip(ids, identity()))
        feature[key] -= 1
    with monkeypatch.context() as patch:
        patch.setitem(catalog.CARDS["I-DONCHIAN"], "operator_version", "1.0.1")
        assert all(a != b for a, b in zip(ids, identity()))
    with monkeypatch.context() as patch:
        patch.setattr(catalog, "VERSION", "2.0.0")
        assert identity()[1] != ids[1]
    study["conditions"][0]["operator"] = "gte"
    assert identity()[1] != ids[1]


def test_canonical_equivalent_studies_and_data_separation(study):
    original = catalog.compile_catalog(study)
    ordered = json.loads(json.dumps(study, sort_keys=True))
    ordered["conditions"][2]["right"]["value"] = 2.0
    ordered["panel"]["source_revision"] = "later"
    ordered["panel"]["observations"]["sha256"] = "0" * 64
    assert catalog.compile_catalog(ordered) == original
    ordered["conditions"][2]["right"]["value"] = 2.01
    edited = catalog.compile_catalog(ordered)
    assert (
        edited["conditions"]["volume_gt"]["rule_id"]
        != original["conditions"]["volume_gt"]["rule_id"]
    )
    assert edited["conditions"]["volume_gte"] == original["conditions"]["volume_gte"]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("schema_version", "signal-study/v0"),
        ("blueprint.schema_version", "other"),
        ("blueprint.custom_cards", [{}]),
        ("blueprint.selected_cards.0.id", "I-CUSTOM"),
        ("blueprint.selected_cards.0.version", "2"),
        ("blueprint.selected_cards.0.role", "evaluation"),
        ("blueprint.decision_clock.decision_at", "before_close"),
        ("blueprint.decision_clock.fill_delay_bars", True),
        ("blueprint.decision_clock.earliest_fill", "same_day"),
        ("blueprint.decision_clock.same_bar_fill", True),
        ("blueprint.decision_clock.signal_uses_completed_bar", 1),
        ("blueprint.data_contracts.0.status", "requires_acquisition"),
        ("blueprint.data_contracts.0.fields", ["close"]),
        ("blueprint.data_contracts.0.price_basis", "split_adjusted"),
        ("blueprint.features.0.id", "close"),
        ("blueprint.features.0.card_id", "I-EMA"),
        ("blueprint.features.0.data_ids", ["upper"]),
        ("blueprint.features.1.id", "upper"),
        ("blueprint.features.0.role", "evaluation"),
        ("blueprint.features.0.lookback_bars", 0),
        ("blueprint.features.0.lookback_bars", 1001),
        ("blueprint.features.0.lag_bars", -1),
        ("blueprint.features.0.lag_bars", 0.1),
        ("blueprint.features.0.numeric_scale", "fraction"),
        ("blueprint.features.0.output_unit", "ratio"),
        ("blueprint.features.0.output", "high"),
        ("blueprint.features.0.parameters.bar", "month"),
        ("blueprint.features.5.parameters.burn_in_bars", -1),
        ("blueprint.features.6.parameters.ddof", 0),
        ("blueprint.features.6.parameters.annualization_observations", 0),
        ("blueprint.features.6.lookback_bars", 1),
        ("conditions.0.operator", "eval"),
        ("conditions.0.operator_version", "1.0.1"),
        ("conditions.0.left", "breakout"),
        ("conditions.0.right", "below_channel"),
        ("conditions.1.id", "breakout"),
        ("conditions.1.left", "close + 1"),
        ("conditions.2.right.unit", "price"),
        ("conditions.2.right.numeric_scale", "fraction"),
        ("conditions.2.right.value", True),
        ("conditions.2.right.value", float("inf")),
        ("conditions.2.right.value", "2.0"),
        ("conditions.2.right.value", float("nan")),
        ("conditions.2.right.value", None),
    ],
)
def test_invalid_fields_are_located(study, path, value):
    keys = path.split(".")
    obj = study
    expected = ""
    for part in keys[:-1]:
        if part.isdigit():
            obj = obj[int(part)]
            expected += f"[{part}]"
        else:
            obj = obj[part]
            expected += ("." if expected else "") + part
    obj[keys[-1]] = value
    with pytest.raises(ValueError) as exc:
        catalog.compile_catalog(study)
    assert (expected + "." + keys[-1] if expected else "study." + keys[-1]) in str(exc.value)


def test_no_custom_execution_or_predicate_cycles(study):
    original = catalog.compile_catalog(study)
    study["blueprint"]["features"][0]["formula"] = "free text has no executable meaning"
    assert catalog.compile_catalog(study) == original
    extra = deepcopy(study)
    extra["conditions"][0]["code"] = "ignored?"
    with pytest.raises(ValueError, match="unsupported fields"):
        catalog.compile_catalog(extra)
    a, b = study["conditions"][:2]
    a["left"] = b["id"]
    b["left"] = a["id"]
    with pytest.raises(ValueError, match="expected a feature"):
        catalog.compile_catalog(study)


@pytest.mark.parametrize(
    "text", [b'{"x":null,"x":0}', b'{"x":1e-400}', b'{"x":NaN}', b'{"x":1e500}', b"not-json", b"[]"]
)
def test_invalid_json(text):
    with pytest.raises(ValueError):
        parse_json(text, "study")
