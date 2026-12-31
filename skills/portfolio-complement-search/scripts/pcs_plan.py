"""Build a deterministic, bounded development study for Strategy Portfolio Analyzer."""

from __future__ import annotations

import itertools
import json
import math
import re
import sys
from pathlib import Path

# Only the installed sibling is trusted. A plan cannot choose a Python import or a command.
ANALYZER = (
    Path(__file__).resolve().parents[2]
    / "strategy-portfolio-analyzer/scripts/portfolio_analyzer.py"
)
if not ANALYZER.is_file():
    raise ValueError("install strategy-portfolio-analyzer beside portfolio-complement-search")
sys.path.insert(0, str(ANALYZER.parent))
import spa_check as check
import spa_io as io
import spa_manifest
import spa_redact
import spa_scenarios

CONFIG_KEYS = {
    "schema",
    "schema_version",
    "base_manifest",
    "revision_id",
    "predeclared",
    "candidates",
    "funding",
    "amounts",
    "trial_cap",
    "screen",
}
SCREEN_KEYS = {
    "minimum_days",
    "required_comparisons",
    "min_sharpe_gain",
    "max_drawdown_increase",
    "exclude_clones",
    "order",
    "tie_break",
    "shortlist_size",
}


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_json(path):
    reason, raw = io.read_regular_fd(str(path), io.MAX_ARTIFACT_BYTES, follow_symlinks=False)
    require(not reason, f"cannot read JSON file ({reason})")
    obj = io.strict_loads_bytes(raw)
    require(isinstance(obj, dict), "expected a JSON object")
    return obj


def _ids(values, name):
    require(
        isinstance(values, list)
        and values
        and all(isinstance(v, str) and check.ID_RE.fullmatch(v) for v in values),
        f"{name} needs a nonempty list of strategy IDs",
    )
    require(len(set(values)) == len(values), f"duplicate {name}")
    return sorted(values)


def _screen(s):
    require(isinstance(s, dict) and set(s) == SCREEN_KEYS, "screen fields must match v1")
    for name, lower in (("minimum_days", 2), ("shortlist_size", 1)):
        require(type(s[name]) is int and s[name] >= lower, f"invalid screen.{name}")
    for name in ("min_sharpe_gain", "max_drawdown_increase"):
        require(check.is_number(s[name]), f"invalid screen.{name}")
    require(type(s["exclude_clones"]) is bool, "invalid screen.exclude_clones")
    required = s["required_comparisons"]
    valid = ("base", "cash_alternative", "passive_alternative")
    require(
        isinstance(required, list)
        and "base" in required
        and all(item in valid for item in required)
        and len(set(required)) == len(required),
        "invalid screen.required_comparisons",
    )
    s["required_comparisons"] = sorted(required)
    require(
        s["order"] in (["sharpe", "max_drawdown"], ["max_drawdown", "sharpe"])
        and s["tie_break"] == "scenario_id",
        "invalid screen.order or tie_break",
    )


def _normalize(config):
    require(
        set(config) == CONFIG_KEYS
        and config["schema"] == "portfolio_complement_search"
        and config["schema_version"] == "1.0",
        "expected portfolio_complement_search 1.0 fields",
    )
    require(type(config["predeclared"]) is bool, "predeclared must be boolean")
    require(
        isinstance(config["revision_id"], str)
        and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", config["revision_id"]),
        "invalid revision_id",
    )
    _screen(config["screen"])
    config["candidates"] = _ids(config["candidates"], "candidates")
    amounts = config["amounts"]
    require(
        isinstance(amounts, list)
        and amounts
        and all(check.is_number(a) and 0 < a <= 1 for a in amounts)
        and len(set(amounts)) == len(amounts),
        "amounts must be unique positive fractions",
    )
    config["amounts"] = sorted(map(float, amounts))
    rules = config["funding"]
    require(isinstance(rules, list) and rules, "missing funding")
    count = len(rules) * len(amounts) * len(config["candidates"])
    require(
        type(config["trial_cap"]) is int and count <= config["trial_cap"],
        f"trial_cap exceeded ({count} required)",
    )
    require(1 + 3 * count <= spa_scenarios.MAX_SCENARIOS, "too many scenarios including controls")
    for rule in rules:
        require(
            isinstance(rule, dict)
            and set(rule) == {"id", "donors", "split"}
            and rule["split"] in ("pro_rata", "equal"),
            "invalid funding rule",
        )
        rule["donors"] = _ids(rule["donors"], "donors")
    _ids([r["id"] for r in rules], "funding IDs")
    rules.sort(key=lambda r: r["id"])


def _baseline(manifest, config):
    scenarios = manifest.get("scenarios")
    require(
        isinstance(scenarios, list)
        and len(scenarios) == 1
        and isinstance(scenarios[0], dict)
        and scenarios[0].get("kind") == "base"
        and not any(manifest.get(k) for k in ("selection", "grids", "leave_one_out")),
        "supply only the base scenario, without selections or grids",
    )
    require(
        isinstance(manifest.get("cash"), dict)
        and isinstance(manifest.get("passive_control"), dict),
        "cash assumption and passive_control are required",
    )
    require(
        manifest.get("alignment", {"mode": "strict"}) == {"mode": "strict"},
        "strict date alignment required",
    )
    for key in ("holdings", "sector_exposures"):
        for row in manifest.get(key) or []:
            require(row["as_of"] <= manifest["window"]["end"], "post-development snapshot")
    strategies = manifest.get("strategies")
    require(
        isinstance(strategies, list)
        and 1 <= len(strategies) <= spa_scenarios.MAX_STRATEGIES
        and all(isinstance(s, dict) and isinstance(s.get("id"), str) for s in strategies),
        "expected 1 to 20 strategies",
    )
    strategies.sort(key=lambda s: s["id"])
    weights = scenarios[0].get("weights")
    require(
        isinstance(weights, dict) and all(check.is_number(w) for w in weights.values()),
        "declare numeric base weights for all sleeves",
    )
    for name in config["candidates"]:
        entry = next((s for s in strategies if s["id"] == name), {})
        require(
            entry.get("role") == "strategy" and weights.get(name) == 0,
            "candidates must be zero-weight strategy sleeves",
        )
        require(
            isinstance(entry.get("version"), str) and re.fullmatch(r"\S{1,128}", entry["version"]),
            "candidate version must be a journal-compatible identifier",
        )
        version = entry["version"]
        require(
            spa_redact.clean_identifier(version, spa_redact.Placeholders()) == version,
            "use a non-sensitive candidate version that can be verified during A10 export",
        )
    return scenarios[0]


def _moves(rule, candidate, amount, weights):
    donors = rule["donors"]
    require(all(weights.get(s, 0) > 0 for s in donors), "funding requires positive base donors")
    total = math.fsum(weights[s] for s in donors)
    moves = []
    for donor in donors:
        share = (
            amount / len(donors) if rule["split"] == "equal" else amount * weights[donor] / total
        )
        require(0 < share <= weights[donor] + 8 * math.ulp(weights[donor]), "unfunded allocation")
        moves.append({"from": donor, "to": candidate, "weight": share})
    return moves


def _fixed(base, config, manifest):
    provenance = manifest.get("provenance", {})
    require(isinstance(provenance, dict), "expected provenance object")
    keys = ["scenarios"] + [k for k in ("risk_limits", "tolerances") if manifest.get(k)]
    return (
        config["predeclared"]
        and base.get("selection") == "predeclared"
        and all(
            isinstance(provenance.get(k), dict)
            and provenance[k].get("fixed_before_outcomes") is True
            for k in keys
        )
    )


def _expand(manifest, config):
    base = _baseline(manifest, config)
    fixed = _fixed(base, config, manifest)
    strategies = {s["id"]: s for s in manifest["strategies"]}
    held = {s.get("sha256") for name, s in strategies.items() if base["weights"].get(name, 0) > 0}
    cells = []
    for candidate, rule, amount in itertools.product(
        config["candidates"], config["funding"], config["amounts"]
    ):
        sid = "pc-" + io.sha256_hex(encoded([candidate, rule, amount]))[:16]
        manifest["scenarios"].append(
            {
                "kind": "funded_candidate",
                "id": sid,
                "candidate": candidate,
                "parent": base.get("id"),
                "moves": _moves(rule, candidate, amount, base["weights"]),
                "label": f"{candidate} via {rule['id']} ({amount:.6g})",
                "selection": "predeclared" if fixed else "chosen_after_outcomes",
                "rationale": "Compare one funded addition against the unchanged portfolio and controls.",
            }
        )
        cells.append(
            {
                "scenario_id": sid,
                "candidate": candidate,
                "strategy_version": strategies[candidate].get("version"),
                "duplicate_input": strategies[candidate].get("sha256") in held,
                "funding_id": rule["id"],
                "weight": amount,
            }
        )
    return cells, fixed


def _inputs(manifest):
    entries = list(manifest["strategies"])
    if (
        isinstance(manifest.get("calendar"), dict)
        and manifest["calendar"].get("kind") == "sessions_artifact"
    ):
        entries.append(manifest["calendar"])
    if "activity" in manifest:
        entries.append(manifest["activity"])
    holdings = manifest.get("holdings") or []
    require(isinstance(holdings, list), "holdings must be a list")
    return entries + holdings


def _snapshot(manifest, base_dir, output_dir=None):
    """Verify every binding even when the analyzer cannot align the return grid."""
    budget = io.ReadBudget()
    if output_dir:
        (output_dir / "inputs").mkdir()
    for index, entry in enumerate(_inputs(manifest)):
        require(isinstance(entry, dict), "invalid input declaration")
        reason, raw = io.safe_read(str(base_dir), entry.get("path"), budget)
        require(not reason, f"input {index} rejected ({reason})")
        require(io.sha256_hex(raw) == entry.get("sha256"), f"input {index} sha256_mismatch")
        if entry is manifest.get("activity") or index < len(manifest["strategies"]):
            try:
                header, rows = io.read_csv_rows(raw)
            except io.CsvError as exc:
                raise ValueError(f"input {index} has invalid CSV structure") from exc
            require("date" in header, f"input {index} needs a date")
            date_index = header.index("date")
            require(
                all(row[date_index] <= manifest["window"]["end"] for row in rows),
                "supply development data only, without observations after window.end",
            )
        if output_dir:
            entry["path"] = f"inputs/{index:03}.csv"
            (output_dir / entry["path"]).write_bytes(raw)


def check_manifest(path):
    """Use the analyzer's validation and limits, leaving date gaps explicit in the search."""
    model, errors = spa_manifest.load(str(path))
    if errors:
        codes = sorted({e["code"] for e in errors})
        if all(
            code in ("window_mismatch", "anchor_missing", "window_too_short")
            or re.fullmatch(r"series_invalid:[a-z0-9-]+:(coverage|gaps)", code)
            for code in codes
        ):
            return None, codes
        raise ValueError("manifest rejected: " + ", ".join(codes))
    require(
        not any(s["rows_ignored_after_cutoff"] for s in model.series_info.values()),
        "post-development series",
    )
    return model, []


def prepare(config_path, output_dir):
    config = read_json(config_path)
    _normalize(config)
    rel = config["base_manifest"]
    reason, raw = io.safe_read(str(config_path.parent), rel, io.ReadBudget())
    require(not reason, f"base_manifest rejected ({reason})")
    manifest = io.strict_loads_bytes(raw)
    require(isinstance(manifest, dict), "expected a portfolio manifest")
    cells, fixed = _expand(manifest, config)
    _snapshot(manifest, (config_path.parent / rel).parent, output_dir)
    path = output_dir / "manifest.json"
    path.write_bytes(encoded(manifest))
    _, gaps = check_manifest(path)
    plan = _make_plan(manifest, config, cells, fixed, gaps)
    (output_dir / "search-plan.json").write_bytes(encoded(plan))
    return plan


def _make_plan(manifest, config, cells, fixed, gaps):
    digest = io.sha256_hex(encoded(manifest))
    # Trial IDs describe the study independently of the working directory and input order.
    settings = {
        k: config[k]
        for k in ("revision_id", "screen", "trial_cap", "funding", "amounts", "candidates")
    }
    study = io.sha256_hex(encoded([digest, settings, fixed]))
    for cell in cells:
        key = io.sha256_hex(encoded([study, cell["scenario_id"]]))[:24]
        cell.update(trial_id="pct-" + key, run_id="pcr-" + key)
    plan = {
        "schema": "portfolio_complement_plan",
        "schema_version": "1.0",
        "manifest_sha256": digest,
        **settings,
        "predeclared": fixed,
        "base_weights": manifest["scenarios"][0]["weights"],
        "window": manifest["window"],
        "cells": cells,
        "coverage_errors": gaps,
    }
    plan["plan_sha256"] = io.sha256_hex(encoded(plan))
    return plan


def load_plan(path):
    plan = read_json(path)
    digest = plan.pop("plan_sha256", None)
    require(
        plan.get("schema") == "portfolio_complement_plan"
        and plan.get("schema_version") == "1.0"
        and io.sha256_hex(encoded(plan)) == digest,
        "invalid or changed search plan",
    )
    plan["plan_sha256"] = digest
    manifest_path = path.parent / "manifest.json"
    reason, raw = io.read_regular_fd(
        str(manifest_path), io.MAX_ARTIFACT_BYTES, follow_symlinks=False
    )
    require(
        not reason and io.sha256_hex(raw) == plan["manifest_sha256"], "manifest digest mismatch"
    )
    model, gaps = check_manifest(manifest_path)
    if model is not None:
        require(model.manifest_sha256 == plan["manifest_sha256"], "changed manifest")
    # A self-reported hash alone cannot establish that every trial still matches
    # the actual funded scenario. Regenerate all IDs, moves and plan constraints.
    config = {key: plan[key] for key in CONFIG_KEYS - {"schema", "base_manifest"}}
    config.update(schema="portfolio_complement_search", base_manifest="manifest.json")
    _normalize(config)
    manifest = io.strict_loads_bytes(raw)
    if gaps:
        _snapshot(manifest, path.parent)
    manifest["scenarios"] = manifest["scenarios"][:1]
    cells, fixed = _expand(manifest, config)
    expected = _make_plan(manifest, config, cells, fixed, gaps)
    require(expected["plan_sha256"] == digest, "search plan does not match the funded scenarios")
    return plan, model
