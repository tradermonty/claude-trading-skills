"""Check component contracts and the explicit constraints of strategy-blueprint/v1."""

import re

from ideator_review import KINDS, ROLES, STATUSES, Review, array, integer, number, text

# Reserve recipe and source identifiers even when an old snapshot is unavailable.
RESERVED = re.compile(r"[TRFESMVH][0-9]{2}|B[0-9]{3}|S-.+")


def _card_contract(card, p, r):
    if card.get("kind") not in KINDS:
        r.error(p + ".kind", "Unknown component kind")
    roles = array(card, "allowed_roles")
    if not roles or any(role not in ROLES for role in roles):
        r.error(p + ".allowed_roles", "Expected one or more recognized component roles")
    outputs = array(card, "outputs")
    if card.get("kind") == "indicator" and not outputs:
        r.error(p + ".outputs", "Indicator outputs must declare units and numeric scales")
    for i, output in enumerate(outputs):
        r.fields(output, f"{p}.outputs[{i}]", strings=("unit", "numeric_scale"))


def check_catalog(cat):
    r = Review()
    cat = r.fields(
        cat, "$", strings=("schema_version", "version", "reviewed_at"), arrays=("cards", "sources")
    )

    if cat.get("schema_version") != "strategy-toolkit-catalog/v1":
        r.error("$.schema_version", "Unsupported catalog version")
    if not array(cat, "cards"):
        r.error("$.cards", "Empty catalog")
    source_ids = set()
    for i, item in enumerate(array(cat, "sources")):
        p = f"$.sources[{i}]"
        item = r.fields(item, p, strings=("id", "title", "url"))
        sid = item.get("id")
        if isinstance(sid, str):
            if sid in source_ids:
                r.error(p, "Duplicate source id")
            source_ids.add(sid)

    _catalog_cards(cat, source_ids, r)
    return r.result()


def _catalog_cards(cat, source_ids, r):
    ids = set()
    for i, card in enumerate(array(cat, "cards")):
        p = f"$.cards[{i}]"
        card = r.fields(
            card,
            p,
            strings=("id", "version", "kind", "name", "definition"),
            arrays=("tags", "allowed_roles", "inputs", "outputs", "failure_modes"),
            objects=("evidence",),
        )
        cid = card.get("id")
        if isinstance(cid, str):
            if cid in ids:
                r.error(p, "Duplicate card id")
            ids.add(cid)

        _card_contract(card, p, r)
        evidence = r.fields(card.get("evidence"), p + ".evidence", arrays=("source_ids",))
        for sid in array(evidence, "source_ids"):
            if not isinstance(sid, str) or sid not in source_ids:
                r.error(p + ".evidence.source_ids", "Unknown component source ID")


def check_design(doc, cat, r, *, handoff=False):
    """When cat is None, skip only assertions that depend on a missing snapshot."""
    r.fields(
        doc,
        "$",
        strings=("schema_version", "strategy_id", "title", "research_status", "user_intent"),
        arrays=(
            "assumptions",
            "selected_cards",
            "rejected_cards",
            "custom_cards",
            "data_contracts",
            "features",
            "integrations",
        ),
        objects=(
            "constraints",
            "hypothesis",
            "universe",
            "decision_clock",
            "rules",
            "position_sizing",
            "cash_policy",
            "execution",
            "validation",
            "trial_control",
        ),
    )
    if doc.get("schema_version") != "strategy-blueprint/v1":
        r.error("$.schema_version", "Unsupported blueprint version")
    if doc.get("research_status") not in STATUSES:
        r.error("$.research_status", "Unknown evidence stage")
    r.scan({k: v for k, v in doc.items() if k != "composer_provenance"})

    constraints = _constraints(doc, r)
    known = _components(doc, cat, r)
    selected = _selections(doc, known, cat is not None, r)
    sources = _data_contracts(doc, r)
    leveraged = _universe(doc, constraints, sources, r)
    features = _features(doc, known, selected, sources, r)
    if handoff:
        _indicator_coverage(known, selected, features, r)
    _clock_and_rules(doc, r)
    _sizing(doc, constraints, leveraged, features, r)
    _validation(doc, r)
    _trial_limits(doc, r)
    _results(doc, r)


def _described(item):
    """Research controls can be supplied as prose or structured records."""
    return text(item) or (isinstance(item, dict) and bool(item))


def _constraints(doc, r):
    c = r.fields(
        doc.get("constraints"),
        "$.constraints",
        strings=(
            "direction",
            "account_currency",
            "decision_frequency",
            "holding_horizon",
            "objective",
            "cashflow_policy",
        ),
        arrays=("asset_classes", "risk_limits"),
    )
    r.boolean(
        c, "$.constraints", ("borrow_allowed", "derivatives_allowed", "leveraged_products_allowed")
    )
    r.finite(c, "$.constraints", ("max_gross_security_weight", "max_lookthrough_exposure"))
    if c.get("direction") not in ("long_only", "short_only", "long_short"):
        r.error("$.constraints.direction", "Unknown permitted direction")

    h = r.fields(
        doc.get("hypothesis"),
        "$.hypothesis",
        strings=(
            "mechanism",
            "economic_source",
            "counterparty_or_benefit",
            "why_persist",
            "expected_effect",
            "evidence_status",
        ),
        arrays=("accepted_risks", "alternative_explanations", "falsifiers", "evidence"),
    )
    for key in ("accepted_risks", "alternative_explanations", "falsifiers"):
        if not any(_described(x) for x in array(h, key)):
            r.error("$.hypothesis." + key, "At least one explicit item is required")
    if not h.get("evidence"):
        r.warn(
            "$.hypothesis.evidence", "No supplied evidence. Preserve hypothesis-only interpretation"
        )

    return c


def _components(doc, cat, r):
    cards = {card["id"]: card for card in cat["cards"]} if cat is not None else {}
    for i, card in enumerate(array(doc, "custom_cards")):
        p = f"$.custom_cards[{i}]"
        card = r.fields(
            card,
            p,
            strings=("id", "version", "kind", "name", "definition"),
            arrays=("allowed_roles", "outputs"),
            objects=("evidence",),
        )
        cid = card.get("id")
        if isinstance(cid, str):
            if RESERVED.fullmatch(cid):
                r.error(p + ".id", "Recipe and source IDs cannot name components")
            if cid in cards:
                r.error(p + ".id", "Custom card must not override catalog id")
            else:
                cards[cid] = card

            _card_contract(card, p, r)
            r.warn(p, "Custom component requires manual unit, timing and evidence review")

    return cards


def _selections(doc, cards, resolved, r):
    selected = set()
    edge_found = False
    for i, pick in enumerate(array(doc, "selected_cards")):
        p = f"$.selected_cards[{i}]"
        pick = r.fields(pick, p, strings=("id", "version", "role", "reason"))
        cid = pick.get("id")
        role = pick.get("role")
        if role not in ROLES:
            r.error(p + ".role", "Unknown component role")
            continue
        if not isinstance(cid, str):
            continue
        if RESERVED.fullmatch(cid):
            r.error(p + ".id", "Recipe and source IDs cannot name components")
        key = (cid, role)
        if key in selected:
            r.error(p, "Duplicate card/role")
        selected.add(key)
        if cid not in cards:
            if resolved:
                r.error(p + ".id", "Unknown card")
            # Missing snapshots already block readiness. Only the declared role is known.
            edge_found |= role == "edge"
            continue
        card = cards[cid]
        if pick.get("version") != card.get("version"):
            r.error(p + ".version", "Card version mismatch. Do not silently update old designs")
        if pick.get("role") not in array(card, "allowed_roles"):
            r.error(p + ".role", "Role is not allowed for this component")
        edge_found |= card.get("kind") == "edge" and pick.get("role") == "edge"
    if not edge_found:
        r.error(
            "$.selected_cards",
            "At least one explicit edge hypothesis is required. An indicator or sizing rule alone is insufficient",
        )
    if not array(doc, "rejected_cards"):
        r.warn("$.rejected_cards", "Record at least one unnecessary or incompatible alternative")

    return selected


def _data_contracts(doc, r):
    data_ids = set()
    if not array(doc, "data_contracts"):
        r.error("$.data_contracts", "At least one data contract is required")
    for i, data in enumerate(array(doc, "data_contracts")):
        p = f"$.data_contracts[{i}]"
        data = r.fields(
            data,
            p,
            strings=(
                "id",
                "source",
                "status",
                "start",
                "end",
                "price_basis",
                "available_at_rule",
                "event_time_rule",
                "timezone",
                "calendar",
                "revision_policy",
                "missing_policy",
            ),
            arrays=("fields",),
        )
        did = data.get("id")
        if isinstance(did, str):
            if did in data_ids:
                r.error(p + ".id", "Duplicate data id")
            data_ids.add(did)

        if not array(data, "fields") or not all(text(x) for x in array(data, "fields")):
            r.error(p + ".fields", "Name the required input fields")
        state = data.get("status")
        if state not in ("available", "requires_acquisition", "unavailable", "proxy"):
            r.error(p + ".status", "Unknown data readiness")
        elif state in ("requires_acquisition", "unavailable"):
            r.warn(p + ".status", "Data dependency is not ready", True)
        elif state == "proxy":
            if (
                not text(data.get("proxy_for"))
                or not text(data.get("proxy_validation"))
                or data.get("separate_proxy_reporting") is not True
            ):
                r.warn(p, "Proxy needs identity, validation plan and separate reporting", True)
            else:
                r.warn(p, "Proxy evidence must remain distinct from real history")

    return data_ids


def _universe(doc, c, data_ids, r):
    u = r.fields(
        doc.get("universe"),
        "$.universe",
        strings=(
            "definition",
            "membership_rule",
            "eligibility",
            "ranking_and_ties",
            "delisting_policy",
        ),
        arrays=("data_ids", "instruments"),
    )
    for did in array(u, "data_ids"):
        if not isinstance(did, str) or did not in data_ids:
            r.error("$.universe.data_ids", "Unknown data contract")
    leveraged = False
    for i, ins in enumerate(array(u, "instruments")):
        p = f"$.universe.instruments[{i}]"
        ins = r.fields(ins, p, strings=("symbol", "asset_class"))
        if (
            isinstance(c.get("asset_classes"), list)
            and ins.get("asset_class") not in c["asset_classes"]
        ):
            r.error(p + ".asset_class", "Instrument is outside the permitted asset classes")
        r.finite(ins, p, ("embedded_leverage",))
        r.boolean(ins, p, ("is_derivative",))
        lev = ins.get("embedded_leverage")
        if number(lev) and lev > 1:
            leveraged = True
            if c.get("leveraged_products_allowed") is False:
                r.error(p, "Embedded leverage violates the declared instrument constraint")
        if ins.get("is_derivative") is True and c.get("derivatives_allowed") is False:
            r.error(p, "Derivative violates the declared instrument constraint")

    return leveraged


def _features(doc, cards, selected, data_ids, r):
    features = {}
    for i, feature in enumerate(array(doc, "features")):
        p = f"$.features[{i}]"
        feature = r.fields(
            feature,
            p,
            strings=(
                "id",
                "card_id",
                "role",
                "formula",
                "output_unit",
                "numeric_scale",
                "available_at",
                "missing_policy",
            ),
            arrays=("data_ids",),
            objects=("parameters",),
        )
        fid, cid = feature.get("id"), feature.get("card_id")
        if isinstance(fid, str):
            if fid in features:
                r.error(p + ".id", "Duplicate feature id")
            features[fid] = feature
        for name in ("lookback_bars", "lag_bars"):
            if not integer(feature.get(name)) or feature[name] < 0:
                r.error(
                    p + "." + name,
                    "Expected nonnegative integer. Negative lag introduces future information",
                )

        if text(cid) and text(feature.get("role")):
            if (cid, feature["role"]) not in selected:
                r.error(p, "Feature role must be explicitly selected for its card")
            _feature_units(feature, cards.get(cid), p, r)
        if not array(feature, "data_ids"):
            r.error(p + ".data_ids", "Feature needs an identified data contract")
        for did in array(feature, "data_ids"):
            if not isinstance(did, str) or did not in data_ids:
                r.error(p + ".data_ids", "Unknown data contract")

    return features


def _indicator_coverage(cards, selected, features, r):
    defined = {
        (feature["card_id"], feature["role"])
        for feature in features.values()
        if text(feature.get("card_id")) and text(feature.get("role"))
    }
    for cid, role in sorted(selected - defined):
        if cards.get(cid, {}).get("kind") == "indicator":
            r.warn("$.features", f"Define a feature for selected indicator {cid} ({role})", True)


def _feature_units(feature, card, p, r):
    pairs = None
    if card is not None:
        if card.get("kind") != "indicator":
            r.error(p + ".card_id", "Feature must use an indicator card")
        pairs = [
            (o.get("unit"), o.get("numeric_scale"))
            for o in array(card, "outputs")
            if isinstance(o, dict)
        ]
    unit = feature.get("output_unit")
    if feature["card_id"] in ("I-ATR", "I-NATR") and unit in (
        "return_std_annual",
        "return_std_per_bar",
    ):
        r.error(
            p,
            "ATR is a range measure. Use an independently validated estimator for return standard deviation.",
        )
    conv = feature.get("conversion")
    if conv is None:
        if pairs is not None and (unit, feature.get("numeric_scale")) not in pairs:
            r.error(
                p + ".output_unit",
                "Output unit/scale differs from card. Declare an explicit conversion.",
            )
        return
    cp = p + ".conversion"
    conv = r.fields(conv, cp, strings=("from_unit", "to_unit", "formula", "kind", "justification"))
    if conv.get("to_unit") != unit or (
        pairs is not None and conv.get("from_unit") not in [u for u, _ in pairs]
    ):
        r.error(cp, "Conversion endpoints do not match card and feature")
    if conv.get("kind") not in ("unit_conversion", "model_estimate"):
        r.error(cp + ".kind", "Unknown conversion type")
    if conv.get("kind") == "model_estimate":
        r.warn(cp, "A model conversion needs independent calibration/validation", True)


def _clock_and_rules(doc, r):
    clock = r.fields(
        doc.get("decision_clock"),
        "$.decision_clock",
        strings=(
            "timezone",
            "calendar",
            "signal_available_at",
            "decision_at",
            "order_submission_at",
            "earliest_fill",
        ),
    )
    r.boolean(clock, "$.decision_clock", ("signal_uses_completed_bar", "same_bar_fill"))
    delay = clock.get("fill_delay_bars")
    if not integer(delay) or delay < 0:
        r.error("$.decision_clock.fill_delay_bars", "Expected nonnegative integer")
    if clock.get("same_bar_fill") is True:
        if delay != 0:
            r.error("$.decision_clock", "Same-bar fill conflicts with a nonzero bar delay")
        if clock.get("signal_uses_completed_bar") is True:
            r.error(
                "$.decision_clock", "Cannot use a completed bar to claim a fill in that same bar"
            )
        if not text(clock.get("same_bar_justification")):
            r.warn(
                "$.decision_clock",
                "Same-bar execution needs explicit pre-cutoff/intrabar chronology",
                True,
            )
    elif delay == 0:
        r.warn(
            "$.decision_clock",
            "Zero-bar delay requires a precise within-session clock review",
            True,
        )
    rules = r.fields(
        doc.get("rules"),
        "$.rules",
        strings=("context", "selection", "entry", "exit", "rebalance", "conflict_priority"),
        arrays=("pseudocode",),
    )
    if not rules.get("pseudocode"):
        r.warn("$.rules.pseudocode", "Provide pseudocode in execution order", True)
    elif any(not text(step) for step in array(rules, "pseudocode")):
        r.error("$.rules.pseudocode", "Expected a sequence of nonempty instructions")


def _sizing(doc, c, leveraged, features, r):
    size = r.fields(
        doc.get("position_sizing"),
        "$.position_sizing",
        strings=(
            "method",
            "formula",
            "weight_sum_policy",
            "invalid_estimate_policy",
            "embedded_leverage_model",
        ),
        arrays=("allowed_weight_range",),
    )
    if size.get("method") not in (
        "fixed_weight",
        "equal_weight",
        "stop_risk",
        "vol_target",
        "inverse_vol",
        "risk_budget",
        "custom",
    ):
        r.error(
            "$.position_sizing.method",
            "Unknown sizing method. Use a documented canonical method or explicit custom model",
        )
    elif size.get("method") == "custom" and not text(size.get("custom_validation")):
        r.warn(
            "$.position_sizing",
            "Custom sizing needs a declared validation and constraint-check plan",
            True,
        )
    r.finite(
        size,
        "$.position_sizing",
        ("max_security_weight", "max_gross_security_weight", "max_lookthrough_exposure"),
    )

    _caps(c, size, r)
    if leveraged and str(size.get("embedded_leverage_model")).strip().lower() in (
        "none",
        "n/a",
        "",
    ):
        r.warn(
            "$.position_sizing.embedded_leverage_model",
            "Model embedded leverage, daily reset and look-through exposure",
            True,
        )
    if size.get("method") == "vol_target":
        _volatility(size, features, r)


def _caps(c, size, r):
    for name in ("max_gross_security_weight", "max_lookthrough_exposure"):
        if number(size.get(name)) and number(c.get(name)) and size[name] > c[name]:
            r.error("$.position_sizing." + name, "Sizing exceeds user constraint")
    if (
        number(size.get("max_security_weight"))
        and number(size.get("max_gross_security_weight"))
        and size["max_security_weight"] > size["max_gross_security_weight"]
    ):
        r.error("$.position_sizing", "Single-security cap exceeds gross cap")
    bounds = size.get("allowed_weight_range", [])
    if (
        not isinstance(bounds, list)
        or len(bounds) != 2
        or not all(number(x) for x in bounds)
        or bounds[0] > bounds[1]
    ):
        r.error(
            "$.position_sizing.allowed_weight_range", "Expected ordered finite [minimum, maximum]"
        )
    elif c.get("direction") == "long_only" and bounds[0] < 0:
        r.error("$.position_sizing.allowed_weight_range", "Negative weights violate long-only")
    elif c.get("direction") == "short_only" and bounds[1] > 0:
        r.error(
            "$.position_sizing.allowed_weight_range",
            "Positive risky-security weights violate short-only",
        )
    elif (
        number(size.get("max_security_weight"))
        and max(abs(bounds[0]), abs(bounds[1])) > size["max_security_weight"]
    ):
        r.error(
            "$.position_sizing.allowed_weight_range",
            "Allowed final risky-security weights exceed the single-security cap",
        )
    if (
        c.get("borrow_allowed") is False
        and c.get("direction") == "long_only"
        and number(size.get("max_gross_security_weight"))
        and size["max_gross_security_weight"] > 1
    ):
        r.error(
            "$.position_sizing.max_gross_security_weight",
            "Unborrowed long-only security allocation exceeds cash",
        )


def _volatility(size, features, r):
    fid = size.get("risk_measure_feature")
    feature = features.get(fid) if isinstance(fid, str) else None
    if feature is None:
        r.error(
            "$.position_sizing.risk_measure_feature",
            "Vol targeting requires a declared volatility feature",
        )
    else:
        if feature.get("role") != "sizing":
            r.error("$.position_sizing.risk_measure_feature", "Estimator requires a sizing role")
        unit = size.get("target_volatility_unit")
        if (
            unit not in ("return_std_annual", "return_std_per_bar")
            or feature.get("output_unit") != unit
        ):
            r.error(
                "$.position_sizing.target_volatility_unit",
                "Target and estimator must use matching return standard-deviation units",
            )
        if feature.get("numeric_scale") != "fraction":
            r.error("$.position_sizing", "Vol-target estimator and target use decimal fractions")
    for name in ("target_volatility", "volatility_floor"):
        if not number(size.get(name)) or size[name] <= 0:
            r.error("$.position_sizing." + name, "Expected finite positive decimal")


def _validation(doc, r):
    r.fields(
        doc.get("cash_policy"),
        "$.cash_policy",
        strings=("instrument", "yield_model", "funding_model", "distribution_accounting"),
    )

    ex = r.fields(
        doc.get("execution"),
        "$.execution",
        strings=(
            "order_type",
            "fill_model",
            "cost_assumptions",
            "gap_policy",
            "partial_fill_policy",
            "capacity_rule",
            "market_halt_policy",
        ),
    )
    r.finite(ex, "$.execution", ("commission_bps_per_side", "slippage_bps_per_side"))
    if ex.get("commission_bps_per_side") == 0 and ex.get("slippage_bps_per_side") == 0:
        r.warn("$.execution", "Both modeled costs are zero. Justify and stress nonzero costs")
    val = r.fields(
        doc.get("validation"),
        "$.validation",
        strings=(
            "exposure_risk_controls",
            "split_method",
            "development_period",
            "validation_period",
            "untouched_period",
            "overlap_leakage_policy",
            "parameter_neighborhoods",
            "primary_metric",
        ),
        arrays=(
            "benchmarks",
            "ablations",
            "previously_seen_periods",
            "stress_tests",
            "secondary_metrics",
            "acceptance_criteria",
            "rejection_criteria",
        ),
    )
    for name in (
        "benchmarks",
        "ablations",
        "stress_tests",
        "acceptance_criteria",
        "rejection_criteria",
    ):
        if not any(_described(x) for x in array(val, name)):
            r.warn(
                "$.validation." + name,
                "Provide a concrete research control or decision criterion",
                True,
            )
    if val.get("split_method") not in ("chronological", "walk_forward", "custom_time_aware"):
        r.warn(
            "$.validation.split_method",
            "Resolve financial time dependence and seen-data leakage",
            True,
        )


def _trial_limits(doc, r):
    trial = r.fields(
        doc.get("trial_control"), "$.trial_control", arrays=("tunable_parameters", "ledger")
    )
    for name in (
        "max_candidates",
        "candidate_count",
        "max_tunable_parameters",
        "total_trial_budget",
        "planned_trials",
        "trials_run",
    ):
        if not integer(trial.get(name)) or trial[name] < 0:
            r.error("$.trial_control." + name, "Expected nonnegative integer")
    for used, limit in (
        ("candidate_count", "max_candidates"),
        ("planned_trials", "total_trial_budget"),
        ("trials_run", "total_trial_budget"),
    ):
        if integer(trial.get(used)) and integer(trial.get(limit)) and trial[used] > trial[limit]:
            r.error("$.trial_control." + used, "Declared budget exceeded")
    if (
        isinstance(trial.get("tunable_parameters"), list)
        and integer(trial.get("max_tunable_parameters"))
        and len(trial["tunable_parameters"]) > trial["max_tunable_parameters"]
    ):
        r.error("$.trial_control.tunable_parameters", "Parameter budget exceeded")
    if (
        integer(trial.get("trials_run"))
        and isinstance(trial.get("ledger"), list)
        and sum(_described(x) for x in trial["ledger"]) < trial["trials_run"]
    ):
        r.warn("$.trial_control.ledger", "Record every measured trial, including failures", True)


def _results(doc, r):
    for i, target in enumerate(array(doc, "integrations")):
        p = f"$.integrations[{i}]"
        target = r.fields(target, p, strings=("target", "status", "reason"))
        if target.get("status") not in (
            "compatible",
            "adapter_required",
            "unsupported",
            "not_checked",
        ):
            r.error(p + ".status", "Unknown integration status")
    if "results" not in doc:
        r.error("$.results", "Use explicit null until measurements exist")
    elif doc["results"] is not None:
        if doc.get("research_status") in ("hypothesis", "design_complete"):
            r.error("$.results", "Measured results conflict with design-only evidence stage")
        r.fields(
            doc["results"],
            "$.results",
            strings=("run_id", "data_snapshot_id", "code_revision", "measured_at"),
            arrays=("artifacts",),
            objects=("metrics",),
        )
        if isinstance(doc["results"], dict):
            measured = doc["results"]
            metrics = measured.get("metrics")
            if not isinstance(metrics, dict) or not any(
                number(x) or _described(x) for x in metrics.values()
            ):
                r.error("$.results.metrics", "Measured stage requires non-empty measured metrics")
            if not any(_described(x) for x in array(measured, "artifacts")):
                r.error(
                    "$.results.artifacts",
                    "Measured stage requires at least one result artifact reference",
                )
    elif doc.get("research_status") in ("backtested", "paper_observed", "live_observed"):
        r.error("$.research_status", "Measured stage requires actual result provenance")
