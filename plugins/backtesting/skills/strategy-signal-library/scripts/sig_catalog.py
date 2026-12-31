"""Map the daily subset of strategy-blueprint/v1 to versioned, typed comparisons."""

from __future__ import annotations

import math
import re

from sig_common import canonical_hash, require

VERSION = "1.0.0"
OPERATORS = ("gt", "gte", "lt", "lte", "eq", "ne", "cross_above", "cross_below")
MAX_WINDOW = 1000
MAX_FEATURES = 64
MAX_CONDITIONS = 128


def _card(roles, inputs, *outputs):
    return {
        "version": "1.0.0",
        "operator_version": VERSION,
        "allowed_roles": roles.split(),
        "inputs": inputs.split(),
        "outputs": [
            {"name": name, "unit": unit, "numeric_scale": scale} for name, unit, scale in outputs
        ],
    }


# A standalone package has no dependency on the ideator. A contract test compares
# this projection with the source catalog whenever both are in the checkout.
CARDS = {
    "I-RETURN": _card(
        "context selection entry exit evaluation",
        "close",
        ("holding_period_return", "fraction", "fraction"),
    ),
    "I-SMA": _card("context entry exit", "close", ("sma", "price", "raw")),
    "I-DONCHIAN": _card(
        "context entry exit",
        "high low",
        ("prior_high", "price", "raw"),
        ("prior_low", "price", "raw"),
    ),
    "I-RSI": _card("context entry exit", "close", ("rsi", "score_0_100", "0_to_100")),
    "I-RV": _card(
        "context sizing evaluation",
        "close",
        ("return_std_per_bar", "return_std_per_bar", "fraction"),
        ("realized_vol_annual", "return_std_annual", "fraction"),
    ),
    "I-VOLUME-RATIO": _card("context entry execution", "volume", ("volume_ratio", "ratio", "raw")),
}


def inventory():
    return {
        "schema_version": "signal-operators/v1",
        "cards": CARDS,
        "comparison_version": VERSION,
        "comparisons": list(OPERATORS),
        "raw_operand": "close",
        "max_window": MAX_WINDOW,
    }


def _identifier(value, path):
    require(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value),
        path + ": expected an identifier",
    )
    return value


def _keys(obj, keys, path, optional=""):
    require(isinstance(obj, dict), path + ": expected an object")
    for name in keys.split():
        require(name in obj, f"{path}.{name}: missing")
    require(not set(obj).difference(keys.split(), optional.split()), path + ": unsupported fields")


def _integer(value, path, minimum=0, maximum=MAX_WINDOW):
    require(
        type(value) is int and minimum <= value <= maximum,
        f"{path}: expected integer in [{minimum}, {maximum}]",
    )
    return value


def _clock(blueprint):
    path = "blueprint.decision_clock"
    clock = blueprint.get("decision_clock")
    require(isinstance(clock, dict), path + ": missing")
    for key in ("calendar", "timezone"):
        require(
            isinstance(clock.get(key), str) and 0 < len(clock[key]) <= 96, f"{path}.{key}: required"
        )
    pinned = {
        "decision_at": "session_grid",
        "signal_uses_completed_bar": True,
        "same_bar_fill": False,
        "earliest_fill": "next_session_open",
        "fill_delay_bars": 1,
    }
    for key, expected in pinned.items():
        value = clock.get(key)
        require(
            type(value) is type(expected) and value == expected,
            f"{path}.{key}: expected {expected}",
        )
    return {"calendar": clock["calendar"], "timezone": clock["timezone"], **pinned}


def _source(blueprint, panel, clock):
    contracts = blueprint.get("data_contracts")
    path = "blueprint.data_contracts[0]"
    require(
        isinstance(contracts, list) and len(contracts) == 1 and isinstance(contracts[0], dict),
        "blueprint.data_contracts: expected one daily OHLCV source",
    )
    source = contracts[0]
    for key, value in (
        ("calendar", clock["calendar"]),
        ("timezone", clock["timezone"]),
        ("price_basis", panel.get("price_basis")),
        ("status", "available"),
    ):
        require(source.get(key) == value, f"{path}.{key}: incompatible with panel")
    fields = source.get("fields")
    require(
        isinstance(fields, list)
        and all(k in fields for k in ("open", "high", "low", "close", "volume")),
        path + ".fields: expected OHLCV",
    )
    return _identifier(source.get("id"), path + ".id")


def _selected(blueprint):
    require(blueprint.get("custom_cards", []) == [], "blueprint.custom_cards: unsupported")
    cards = blueprint.get("selected_cards")
    require(
        isinstance(cards, list) and 1 <= len(cards) <= MAX_FEATURES,
        "blueprint.selected_cards: expected selected daily indicators",
    )
    selected = set()
    for index, item in enumerate(cards):
        path = f"blueprint.selected_cards[{index}]"
        _keys(item, "id version role", path, "reason")
        name = _identifier(item["id"], path + ".id")
        require(name in CARDS, path + ".id: unsupported indicator")
        card = CARDS[name]
        require(item["version"] == card["version"], path + ".version: unsupported card version")
        require(item["role"] in card["allowed_roles"], path + ".role: not allowed by card")
        key = name, item["role"]
        require(key not in selected, path + ": duplicate card and role")
        selected.add(key)
    return selected


def _parameters(feature, path):
    card = feature["card_id"]
    params = feature["parameters"]
    path += ".parameters"
    extra = {"I-RSI": " burn_in_bars", "I-RV": " ddof annualization_observations"}.get(card, "")
    _keys(params, "bar" + extra, path)
    require(params["bar"] == "session", path + ".bar: only daily sessions are supported")
    if card == "I-RSI":
        _integer(params["burn_in_bars"], path + ".burn_in_bars")
    if card == "I-RV":
        _integer(params["ddof"], path + ".ddof", 1, 1)
        _integer(params["annualization_observations"], path + ".annualization_observations", 1, 366)
    return params


def _output(feature, card, path):
    options = [o for o in card["outputs"] if o["unit"] == feature["output_unit"]]
    require(options, path + ".output_unit: incompatible with card")
    output = feature.get("output", options[0]["name"] if len(options) == 1 else None)
    options = [o for o in options if o["name"] == output]
    require(options, path + ".output: specify a compatible catalog output name")
    require(
        feature["numeric_scale"] == options[0]["numeric_scale"],
        path + ".numeric_scale: incompatible with catalog output",
    )
    return output


def _feature(item, path, selected, source):
    _keys(
        item,
        "id card_id role lookback_bars lag_bars data_ids parameters output_unit numeric_scale",
        path,
        "output formula available_at missing_policy",
    )
    card_id = _identifier(item["card_id"], path + ".card_id")
    require(card_id in CARDS, path + ".card_id: unsupported indicator")
    card = CARDS[card_id]
    require(
        item["role"] in card["allowed_roles"] and (card_id, item["role"]) in selected,
        path + ".role: card and role must be selected together",
    )
    require(item["data_ids"] == [source], path + ".data_ids: require the declared OHLCV source")
    _integer(item["lookback_bars"], path + ".lookback_bars", 2 if card_id == "I-RV" else 1)
    _integer(item["lag_bars"], path + ".lag_bars")
    return {
        "id": _identifier(item["id"], path + ".id"),
        "card_id": card_id,
        "card_version": card["version"],
        "operator_version": card["operator_version"],
        "role": item["role"],
        "data_ids": item["data_ids"],
        "inputs": card["inputs"],
        "parameters": _parameters(item, path),
        "output": _output(item, card, path),
        "output_unit": item["output_unit"],
        "numeric_scale": item["numeric_scale"],
        "lookback_bars": item["lookback_bars"],
        "lag_bars": item["lag_bars"],
    }


def _features(blueprint, source):
    selected = _selected(blueprint)
    raw = blueprint.get("features")
    require(
        isinstance(raw, list) and 1 <= len(raw) <= MAX_FEATURES,
        f"blueprint.features: expected 1 to {MAX_FEATURES} features",
    )
    features = {
        "close": {
            "id": "close",
            "card_id": "CLOSE",
            "operator_version": VERSION,
            "data_ids": [source],
            "inputs": ["close"],
            "output": "close",
            "output_unit": "price",
            "numeric_scale": "raw",
            "lookback_bars": 1,
            "lag_bars": 0,
            "parameters": {"bar": "session"},
        }
    }
    for index, item in enumerate(raw):
        path = f"blueprint.features[{index}]"
        feature = _feature(item, path, selected, source)
        name = feature["id"]
        require(name not in features and name != source, path + ".id: reserved or duplicate name")
        features[name] = feature
    for feature in features.values():
        # A local alias is not part of the calculation.
        feature["parameter_id"] = canonical_hash({k: v for k, v in feature.items() if k != "id"})
    return features


def _operand(right, path, features):
    if isinstance(right, str):
        require(right in features, path + ": expected a feature, never another predicate")
        feature = features[right]
        return feature["output_unit"], feature["numeric_scale"], feature["parameter_id"]
    _keys(right, "value unit numeric_scale", path)
    x = right["value"]
    require(
        type(x) in (float, int) and -1e100 <= x <= 1e100 and math.isfinite(x),
        path + ".value: expected a finite threshold",
    )
    right = {**right, "value": float(x) if x else 0.0}
    return right["unit"], right["numeric_scale"], right


def _condition(item, path, features, context):
    _keys(item, "id left operator right", path, "operator_version")
    name = _identifier(item["id"], path + ".id")
    require(name not in features, path + ".id: shadows a feature")
    op = item["operator"]
    require(op in OPERATORS, path + ".operator: unsupported comparison")
    require(
        item.get("operator_version", VERSION) == VERSION, path + ".operator_version: unsupported"
    )
    left, right = item["left"], item["right"]
    # Strict layering (source -> feature -> comparison) makes every cycle
    # invalid, including self-references and forward predicate references.
    require(isinstance(left, str) and left in features, path + ".left: expected a feature")
    unit, scale, rhs = _operand(right, path + ".right", features)
    require(features[left]["output_unit"] == unit, path + ".right.unit: incompatible units")
    require(
        features[left]["numeric_scale"] == scale, path + ".right.numeric_scale: incompatible scales"
    )
    rule = {
        **context,
        "left": features[left]["parameter_id"],
        "operator": op,
        "operator_version": VERSION,
        "right": rhs,
    }
    return {
        "id": name,
        "left": left,
        "operator": op,
        "operator_version": VERSION,
        "right": right if isinstance(right, str) else rhs,
        "rule_id": canonical_hash(rule),
    }


def compile_catalog(study):
    _keys(study, "schema_version blueprint panel conditions", "study")
    require(
        study["schema_version"] == "signal-study/v1",
        "study.schema_version: expected signal-study/v1",
    )
    blueprint = study["blueprint"]
    require(
        isinstance(blueprint, dict) and blueprint.get("schema_version") == "strategy-blueprint/v1",
        "blueprint.schema_version: expected strategy-blueprint/v1",
    )
    require(isinstance(study["panel"], dict), "panel: expected object")
    clock = _clock(blueprint)
    source = _source(blueprint, study["panel"], clock)
    require(source != "close", "blueprint.data_contracts[0].id: reserved name")
    features = _features(blueprint, source)
    context = {"decision_clock": clock, "price_basis": study["panel"].get("price_basis")}
    raw = study["conditions"]
    require(
        isinstance(raw, list) and 1 <= len(raw) <= MAX_CONDITIONS,
        f"conditions: expected 1 to {MAX_CONDITIONS} comparisons",
    )
    conditions = {}
    for i, item in enumerate(raw):
        path = f"conditions[{i}]"
        result = _condition(item, path, features, context)
        require(
            result["id"] not in conditions and result["id"] != source,
            path + ".id: duplicate or reserved",
        )
        conditions[result["id"]] = result
    return {
        "schema_version": "signal-catalog/v1",
        "panel_schema": "signal-panel/v1",
        **context,
        "features": features,
        "conditions": conditions,
    }
