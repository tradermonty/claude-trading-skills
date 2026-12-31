"""Report assembly: simulate every scenario, evaluate, compare and write the report and CSV files.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum``.
"""

from __future__ import annotations

import itertools
import json
import math
from functools import partial

import spa_csv as CSV
import spa_engine as E
import spa_holdings as H
import spa_metrics as MT
import spa_redact as RD
import spa_redundancy as X
import spa_render as RN
import spa_risk as K
import spa_series as S
import spa_summary as SM
import spa_timing as T

SCHEMA = "strategy_portfolio_analysis_report"
SCHEMA_VERSION = "1.0"
COMPARED = (
    "total_return",
    "cagr",
    "annualized_return",
    "volatility",
    "sharpe",
    "max_drawdown",
    "total_costs",
    "turnover_annualized",
)


class Analysis:
    """The finished analysis: a report dict, output files (bytes) and the raw simulations."""

    def __init__(self, model):
        self.model = model
        self.report = {}
        self.files = {}
        self.sims = {}
        self.selected = {}


def round_floats(obj, digits=10):
    if isinstance(obj, float):
        if not math.isfinite(obj):
            return None
        return round(obj, digits) + 0.0
    if isinstance(obj, dict):
        return {k: round_floats(v, digits) for k, v in obj.items()}
    if isinstance(obj, list):
        return [round_floats(v, digits) for v in obj]
    return obj


def dumps(report):
    return json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def _clean(text):
    return RD.redact_user_text(text) if isinstance(text, str) else text


def _vector(weights, sleeve_ids):
    return [weights[s] for s in sleeve_ids]


def _simulate_all(model, trail, include_timing):
    ids = model.sleeve_ids
    rets = [model.returns[s] for s in ids]
    nav_paths = {i: model.nav_paths[s] for i, s in enumerate(ids) if s in model.nav_paths}
    fees = _fee_vector(model)
    schedule = E.rebalance_schedule(
        model.rebalance, model.dates, model.calendar, set(model.explained)
    )
    by_id = {s["id"]: s for s in model.scenarios}
    fixed_id = None
    if include_timing and model.allocation_timing:
        fixed_id = model.allocation_timing["fixed_scenario_id"]
    run = partial(
        E.run_scenario,
        returns=rets,
        fees=fees,
        schedule=schedule,
        capital=model.capital,
        funding=model.costs["initial_funding"],
        rel_tol=model.tolerances["reconciliation_rel"],
        nav_paths=nav_paths,
    )
    sims = {}
    for sc in model.scenarios:
        parent = by_id[sc["parent"]]["weights"] if sc["parent"] else None
        sims[sc["id"]] = run(
            _vector(sc["weights"], ids),
            _vector(parent, ids) if parent else None,
            record=trail or sc["id"] == fixed_id,
        )
    timing, files = None, {}
    if fixed_id is not None:
        # All three paths start from the same holdings. A base comparator
        # already holds its target, so its own opening trade is zero.
        source = by_id[fixed_id]["parent"] or fixed_id
        funding_weights = _vector(by_id[source]["weights"], ids)
        timing, files = T.analyze(model, sims[fixed_id], funding_weights, run, fees)
    return sims, sorted(schedule), timing, files


def _fee_vector(model):
    fees = []
    for sid in model.sleeve_ids:
        if sid in model.costs["by_strategy"]:
            bps = model.costs["by_strategy"][sid]
        elif sid == model.cash_id:
            bps = 0.0
        else:
            bps = model.costs["default_bps"]
        fees.append(bps / 1e4)
    return fees


def _annualized(returns, periods):
    n = len(returns)
    return S._finite_or_none(lambda: S.product([1.0 + r for r in returns]) ** (periods / n) - 1.0)


def _scenario_metrics(model, sc, sim):
    periods = model.calendar.periods_per_year
    m = MT.scenario_metrics(model.dates, sim["nav"], periods)
    m["total_costs"] = math.fsum(sim["costs"])
    m["costs_fraction_of_capital"] = m["total_costs"] / model.capital
    m["turnover_cumulative"] = math.fsum(sim["turnover"])
    horizon = len(sim["nav"]) - 1
    m["turnover_annualized"] = m["turnover_cumulative"] * periods / horizon
    m["excess_vs_cash"] = None
    if model.cash_id is not None and m["annualized_return"] is not None:
        cash_nav = model.nav_paths.get(model.cash_id)
        cash_ann = (
            MT.annualized_nav_return(cash_nav, periods)
            if cash_nav is not None
            else _annualized(model.returns[model.cash_id], periods)
        )
        m["excess_vs_cash"] = None if cash_ann is None else m["annualized_return"] - cash_ann
    m["realized_weights"] = {
        sid: {
            "mean": sim["realized"]["mean"][i],
            "min": sim["realized"]["min"][i],
            "max": sim["realized"]["max"][i],
        }
        for i, sid in enumerate(model.sleeve_ids)
    }
    return m


def _risk_block(model, cov, means, sc, sim):
    ids = model.sleeve_ids
    gap = model.tolerances["risk_capital_gap"]
    sleeve_returns = [model.returns[s] for s in ids]
    out = {}
    for name, weights in (
        ("target", _vector(sc["weights"], ids)),
        ("realized_mean", sim["realized"]["mean"]),
    ):
        rc = K.risk_contributions(weights, cov, means, sleeve_returns)
        out[name] = {
            "weights": dict(zip(ids, weights)),
            "portfolio_variance_per_period": rc["variance"],
            "rc_pct": None if rc["rc_pct"] is None else dict(zip(ids, rc["rc_pct"])),
            "undefined_reason": rc["undefined_reason"],
            "hedge_sleeves": [s for s, h in zip(ids, rc["hedge"]) if h],
        }
    target_pct = out["target"]["rc_pct"]
    out["flag"] = K.concentration_flag(
        _vector(sc["weights"], ids), None if target_pct is None else _vector(target_pct, ids), gap
    )
    if out["flag"]["sleeve_index"] is not None:
        out["flag"]["sleeve"] = ids[out["flag"]["sleeve_index"]]
        out["flag"]["name"] = "capital_balanced_risk_concentrated"
    return out


def _limit_values(model, sc, metrics, risk):
    non_cash = [w for sid, w in sc["weights"].items() if sid != model.cash_id]
    pct = risk["target"]["rc_pct"]
    return {
        "max_drawdown": metrics["max_drawdown"],
        "max_volatility": metrics["volatility"],
        "max_single_weight": max(non_cash) if non_cash else None,
        "max_risk_share": max(pct.values()) if pct else None,
    }


def _limit_reasons(risk):
    """Why a limit value can be missing, keyed by limit name."""
    return {
        "max_drawdown": "metric_undefined",
        "max_volatility": "metric_undefined",
        "max_single_weight": "no_non_cash_weight",
        "max_risk_share": risk["target"]["undefined_reason"] or "risk_share_undefined",
    }


def _pair_table(model, ids):
    periods = model.calendar.periods_per_year
    window = int(model.tolerances["rolling_window"])
    pairs, classes, rolling = [], {}, []
    n = len(model.dates) - 1
    for a, b in itertools.combinations(ids, 2):
        ra, rb = model.returns[a], model.returns[b]
        corr, why = X.pearson(ra, rb)
        cls = X.classify_pair(ra, rb, model.tolerances, periods)
        classes[(a, b)] = classes[(b, a)] = cls
        roll = X.rolling_correlation(ra, rb, window)
        rolling.append((a, b, roll))
        pairs.append(
            {
                "a": a,
                "b": b,
                "correlation": {"value": corr, "n": n, "undefined_reason": why},
                "class": cls or "none",
                "rolling": X.rolling_summary(roll, window, n),
                "joint_losses": X.joint_losses(ra, rb),
                "joint_drawdown": X.joint_drawdown(
                    ra, rb, nav_a=model.nav_paths.get(a), nav_b=model.nav_paths.get(b)
                ),
            }
        )
    return pairs, classes, rolling


def _diversification(model, sc, parent, classes):
    cand = sc.get("candidate")
    if cand is None or parent is None:
        return None
    dup = [
        s
        for s in model.sleeve_ids
        if s != cand
        and parent["weights"][s] > 0.0
        and classes.get((cand, s)) in ("identical", "near_identical")
    ]
    if dup:
        return "none: candidate duplicates " + ", ".join(dup)
    return "no duplicate of a parent sleeve found at the stated tolerances"


def _comparison_targets(model, sc):
    out = {}
    base = [s for s in model.scenarios if s["kind"] == "base"][0]
    if sc["id"] != base["id"]:
        out["base"] = base["id"]
    if sc["parent"] and sc["parent"] != base["id"]:
        out["parent"] = sc["parent"]
    for other in model.scenarios:
        if other["derived_for"] == sc["id"]:
            key = (
                "cash_alternative" if other["kind"] == "cash_alternative" else "passive_alternative"
            )
            out[key] = other["id"]
    if sc["kind"] in ("funded_candidate", "grid_cell") and sc["parent"] != base["id"]:
        # The no-trade control holds the parent weights with no entry cost. For a child of the
        # base the "base" comparison already is that control; any other parent has paid its own
        # entry cost, so a separate no-trade control exists.
        hold = next(
            s
            for s in model.scenarios
            if s["kind"] == "no_trade_control" and s["parent"] == sc["parent"]
        )
        out["no_trade"] = hold["id"]
    return out


def _compare(model, sc, other_id, sims, metrics):
    mine, theirs = metrics[sc["id"]], metrics[other_id]
    diffs = MT.difference_set(
        {k: theirs.get(k) for k in COMPARED},
        {k: mine.get(k) for k in COMPARED},
        model.tolerances["tie_abs"],
    )
    stress = X.stress_split(
        sims[sc["id"]]["net_returns"],
        sims[other_id]["net_returns"],
        model.dates[1:],
        model.stress_windows,
        model.calendar.periods_per_year,
        model.tolerances["single_window_share_max"],
        tie_abs=model.tolerances["tie_abs"],
        scenario_nav=sims[sc["id"]]["nav"],
        other_nav=sims[other_id]["nav"],
    )
    return {"scenario_id": other_id, "differences": diffs, "stress": stress}


def _holdings_section(model):
    ids = [s for s in model.strategy_sleeves if s != model.cash_id]
    anchor = model.dates[0]
    tol = model.tolerances
    selected = H.select_snapshots(
        model.holdings_entries, ids, anchor, tol["max_snapshot_age_days"], tol["coverage_min"]
    )
    sectors = _sector_fallback(model, ids, anchor)
    summary = {}
    for sid, row in selected.items():
        summary[sid] = {k: v for k, v in row.items() if k not in ("weights", "sectors")}
    return (
        {
            "status": "snapshots_supplied" if model.holdings_entries else "no_holdings_supplied",
            "decision_time": anchor.isoformat(),
            "snapshots": summary,
            "overlap_matrix": H.overlap_matrix(selected, ids),
            "overlap_ids": ids,
        },
        selected,
        sectors,
    )


def _sector_fallback(model, ids, anchor):
    out = {}
    for sid in ids:
        mine = [
            e
            for e in model.sector_exposures_raw
            if e["strategy_id"] == sid and e["as_of"] <= anchor
        ]
        if mine:
            out[sid] = sorted(mine, key=lambda e: e["as_of"])[-1]["exposures"]
    return out


def _concentration_block(conc, placeholders):
    """Sector names are user text and dictionary keys: mask them, keeping the keys distinct."""
    out = dict(conc)
    out["sectors"] = {RD.clean_key(k, placeholders): v for k, v in conc["sectors"].items()}
    return out


def _alignment_block(model):
    out = dict(model.alignment)
    out["reason"] = _clean(out.get("reason"))
    out["evaluation_cutoff"] = model.window[1].isoformat()
    out["anchor"] = model.dates[0].isoformat()
    out["calendar_kind"] = model.calendar.kind
    out["periods_per_year"] = model.calendar.periods_per_year
    out["explained_gaps"] = [
        {"date": d.isoformat(), "reason": _clean(r)} for d, r in sorted(model.explained.items())
    ]
    return out


def _strategies_block(model):
    out = []
    for s in model.strategy_entries:
        out.append(
            {
                "id": s["id"],
                "name": _clean(s["name"]),
                "version": RD.clean_identifier(s["version"], model.placeholders),
                "role": s["role"],
                "run_id": RD.clean_identifier(s["run_id"], model.placeholders),
                "value_column": s["value_column"],
                "flow_treatment": s["flow_treatment"],
                "total_return": s["total_return"],
                "producer": _clean(s["provenance"].get("producer")),
                "exposure": s["exposure"],
                "series": model.series_info.get(s["id"]),
            }
        )
    if model.cash_mode == "declared_zero":
        out.append(
            {
                "id": "cash",
                "name": "Cash (declared zero yield)",
                "role": "cash",
                "note": _clean(model.manifest["cash"].get("note")),
                "declared_zero_yield": True,
            }
        )
    return out


def _scenario_rows(model, sims, trail):
    metrics = {sc["id"]: _scenario_metrics(model, sc, sims[sc["id"]]) for sc in model.scenarios}
    means = [math.fsum(model.returns[s]) / (len(model.dates) - 1) for s in model.sleeve_ids]
    cov = K.covariance([model.returns[s] for s in model.sleeve_ids])
    return metrics, cov, means


def build_analysis(model, audit_trail="always", generated_at=None, *, include_timing=True):
    """Simulate and evaluate every scenario. ``audit_trail``: always, never or skipped."""
    an = Analysis(model)
    model.placeholders = RD.Placeholders()  # one numbering per report
    sims, schedule, timing, timing_files = _simulate_all(
        model, audit_trail == "always", include_timing
    )
    an.sims = sims
    metrics, cov, means = _scenario_rows(model, sims, audit_trail == "always")
    ids = model.sleeve_ids
    pairs, classes, rolling = _pair_table(model, ids)
    holdings, selected, sectors = _holdings_section(model)
    by_id = {s["id"]: s for s in model.scenarios}
    cash_ids = {model.cash_id} if model.cash_id else set()
    rows = []
    for sc in model.scenarios:
        risk = _risk_block(model, cov, means, sc, sims[sc["id"]])
        parent = by_id.get(sc["parent"]) if sc["parent"] else None
        comps = {
            key: _compare(model, sc, oid, sims, metrics)
            for key, oid in _comparison_targets(model, sc).items()
        }
        limit_vals = _limit_values(model, sc, metrics[sc["id"]], risk)
        pre = {
            k: bool((model.provenance.get("risk_limits") or {}).get("fixed_before_outcomes"))
            for k in K.LIMIT_NAMES
        }
        rows.append(
            {
                "id": sc["id"],
                "label": _clean(sc["label"]),
                "kind": sc["kind"],
                "class": sc["class"],
                "source": sc["source"],
                "selection_status": sc["selection_status"],
                "declared_selection": sc["declared_selection"],
                "selection_inherited_from": sc["selection_inherited_from"],
                "diagnostic": sc["diagnostic"],
                "no_trade": sc["no_trade"],
                "parent": sc["parent"],
                "candidate": sc["candidate"],
                "derived_for": sc["derived_for"],
                "removed": sc["removed"],
                "funding_rule": sc["funding_rule"],
                "grid_id": sc["grid_id"],
                "rationale": _clean(sc["rationale"]),
                "moves": sc["moves"],
                "weights": sc["weights"],
                "metrics": metrics[sc["id"]],
                "comparisons": comps,
                "diversification": _diversification(model, sc, parent, classes),
                "risk": risk,
                "limit_checks": K.check_limits(
                    model.risk_limits, limit_vals, pre, _limit_reasons(risk)
                ),
                "holdings_concentration": _concentration_block(
                    H.concentration(sc["weights"], selected, sectors, cash_ids),
                    model.placeholders,
                ),
            }
        )
    an.selected = selected
    an.report = _assemble(model, rows, pairs, holdings, schedule, audit_trail, generated_at)
    if timing is not None:
        an.report["allocation_timing"] = timing
    an.files = _files(model, an, pairs, rolling, holdings, audit_trail)
    an.files.update(timing_files)
    return an


def _activity_block(model, pairs):
    data = model.activity
    minimum = data["minimum_observations"]
    return {
        "definition": data["definition"],
        "interval": data["interval"],
        "fixed_before_outcomes": data["fixed_before_outcomes"],
        "minimum_observations": minimum,
        "sha256": data["sha256"],
        "rows_in_file": data["rows_in_file"],
        "rows_ignored": data["rows_ignored"],
        "cash_treatment": "retain_net_returns_exclude_cash_pairs",
        "pairs": [
            X.activity_pair(p, model.returns, data["flags"], minimum)
            for p in pairs
            if model.cash_id not in (p["a"], p["b"])
        ],
    }


def _assemble(model, rows, pairs, holdings, schedule, audit_trail, generated_at):
    report = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "analysis_id": RD.clean_identifier(model.analysis_id, model.placeholders),
        "manifest_sha256": model.manifest_sha256,
        "as_of": model.as_of.isoformat(),
        "currency": model.currency,
        "initial_capital": model.capital,
        "window": {"start": model.window[0].isoformat(), "end": model.window[1].isoformat()},
        "alignment": _alignment_block(model),
        "strategies": _strategies_block(model),
        "assumptions": {
            "rebalance": model.rebalance,
            "rebalance_return_indices": schedule,
            "costs": {
                "turnover_convention": "sum_abs_traded_notional",
                "incremental_turnover_bps": model.costs["digest_source"],
                "initial_funding": model.costs["initial_funding"],
                "internal_strategy_costs": "included_in_net_returns",
            },
            "cash": _cash_block(model),
            "passive_control": model.passive_id,
            "sharpe_risk_free_rate": 0.0,
            "tolerances": model.tolerances,
            "reconciliation": {
                "relative_tolerance": model.tolerances["reconciliation_rel"],
                "weight_total_tolerance": E.WEIGHT_TOL,
                "note": (
                    "the simulation checks every date: sleeve values against the NAV and the "
                    "pre-trade return identity within the relative tolerance, and weights "
                    "against a total of 1 within the fixed weight tolerance"
                ),
            },
            "weight_renormalization": _renormalization_block(model),
            "risk_limits": model.risk_limits,
            "stress_windows": [
                {
                    "id": w["id"],
                    "label": _clean(w["label"]),
                    "start": w["start"].isoformat(),
                    "end": w["end"].isoformat(),
                }
                for w in model.stress_windows
            ],
            "provenance": {
                k: {"fixed_before_outcomes": v["fixed_before_outcomes"], "note": _clean(v["note"])}
                for k, v in model.provenance.items()
            },
        },
        "scenarios": rows,
        "redundancy": {"returns": {"pairs": pairs}, "holdings": holdings},
        "audit_trail": {
            "status": {"always": "written", "never": "disabled"}.get(
                audit_trail, "skipped_above_threshold"
            )
        },
        "selection": _selection_block(model),
        "notes": [{"code": n["code"], "detail": _clean(n["detail"])} for n in model.notes],
    }
    if model.activity is not None:
        report["redundancy"]["activity"] = _activity_block(model, pairs)
    if generated_at is not None:
        report["generated_at"] = generated_at
    SM.add_findings_and_summary(report, model)
    return round_report(report)


def _renormalization_block(model):
    """Declared weight totals that differ from 1 within the tolerance and were rescaled to 1."""
    rows = [
        {"scenario_id": sc["id"], "declared_total": sc["declared_weight_total"]}
        for sc in model.scenarios
        if sc["declared_weight_total"] is not None
    ]
    return {
        "tolerance": model.tolerances["weight_sum_tolerance"],
        "rescaled": rows,
        "note": (
            "declared weights are divided by their total within tolerance. The normalized base "
            "sets the initial allocation. Child weights check the allocation derived from moves."
        ),
    }


def round_report(report):
    """Round computed floats for display. Configured tolerances and limits stay exact."""
    exact = {
        k: report["assumptions"][k]
        for k in ("tolerances", "reconciliation", "weight_renormalization", "risk_limits", "costs")
    }
    out = round_floats(report)
    out["assumptions"].update(exact)
    # A positive allocation or transfer must remain distinguishable from an absent one.
    for row, shown in zip(report["scenarios"], out["scenarios"]):
        for sid, weight in row["weights"].items():
            if weight and not shown["weights"][sid]:
                shown["weights"][sid] = weight
        for move, displayed in zip(row["moves"], shown["moves"]):
            if not displayed["weight"]:
                displayed["weight"] = move["weight"]
    return out


def _cash_block(model):
    if model.cash_mode == "declared_zero":
        return {
            "mode": "declared_zero",
            "note": _clean(model.manifest["cash"].get("note")),
            "label": "declared zero yield",
        }
    if model.cash_mode == "series":
        return {"mode": "series", "strategy_id": model.cash_id}
    return None


def _selection_block(model):
    sel = model.selection
    if not sel:
        return None
    return {
        "selected_scenario_id": sel["selected_scenario_id"],
        "selection_rule": _clean(sel["selection_rule"]),
        "rationale": _clean(sel.get("rationale")),
        "note": "recorded from the manifest; the analyzer never selects",
    }


def _files(model, an, pairs, rolling, holdings, audit_trail):
    files = {}
    ids = model.sleeve_ids
    for sc in model.scenarios:
        sim = an.sims[sc["id"]]
        files["scenarios/{}_nav.csv".format(sc["id"])] = CSV.nav_csv(model.dates, sim).encode(
            "utf-8"
        )
        if audit_trail == "always":
            files["audit_trail/{}_weights.csv".format(sc["id"])] = CSV.trail_csv(
                model.dates, ids, sim["rows"]
            ).encode("utf-8")
    corr = {a: {b: (1.0 if a == b else None) for b in ids} for a in ids}
    for p in pairs:
        corr[p["a"]][p["b"]] = corr[p["b"]][p["a"]] = p["correlation"]["value"]
    files["returns_correlation.csv"] = CSV.matrix_csv(ids, corr).encode("utf-8")
    window = int(model.tolerances["rolling_window"])
    files["rolling_correlation.csv"] = CSV.rolling_csv(model.dates, window, rolling).encode("utf-8")
    files["overlap_matrix.csv"] = CSV.matrix_csv(
        holdings["overlap_ids"], holdings["overlap_matrix"]
    ).encode("utf-8")
    files["analysis.md"] = RN.render_markdown(an.report).encode("utf-8")
    files["analysis.json"] = dumps(an.report).encode("utf-8")
    return files
