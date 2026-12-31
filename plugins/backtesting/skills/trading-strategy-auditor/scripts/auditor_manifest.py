"""Manifest schema v1 validation.

Validation never raises on untrusted values. Problems are collected as errors and
become ``manifest_invalid`` blockers; only a wrong schema or schema_version is fatal.
"""

from __future__ import annotations

import math
import re

from auditor_io import HEX64_RE, ManifestError
from auditor_series import parse_date

MANIFEST_SCHEMA = "trading_strategy_audit_manifest"
MANIFEST_VERSION = "1.0"
MODES = ("quick_review", "standard_audit", "full_audit")
GOALS = ("return", "income", "hedge", "rebound", "risk_control", "diversifier")
SCOPES = ("standalone", "portfolio")
METRICS = (
    "cagr",
    "total_return",
    "annualized_return",
    "max_drawdown",
    "sharpe",
    "mean_excess_return",
)
DIRECTIONS = ("higher_is_better", "lower_is_better")
UNIVERSE_KINDS = ("single_instrument", "fixed_list", "point_in_time_panel")
EXECUTIONS = ("next_session_open", "next_session_close", "same_session_close", "other")
ARTIFACT_ROLES = (
    "series_csv",
    "calendar_csv",
    "fills_csv",
    "episodes_csv",
    "distributions_csv",
    "trial_ledger",
    "upstream_report",
    "replay_evidence",
    "perturbation_evidence",
    "sensitivity_evidence",
    "frozen_rules",
    "code_snapshot",
    "environment_record",
    "report_document",
    "screenshot",
    "research_plan",
    "strategy_draft",
    "panel_file",
    "other",
)
SERIES_ROLES = (
    "strategy",
    "benchmark",
    "control",
    "exposure_matched_control",
    "base_portfolio",
    "portfolio_with_candidate",
    "replayed_strategy",
)
COMPARATOR_ROLES = ("benchmark", "control", "exposure_matched_control")
VALUE_COLUMNS = ("nav", "net_return")
FLOW_TREATMENTS = ("none", "returns_are_flow_adjusted")
CALENDAR_KINDS = ("sessions_artifact", "weekdays", "all_days")
UPSTREAM_KINDS = (
    "backtest_expert_assessment",
    "manifoldbt_run",
    "research_panel_check",
    "residual_edge_report",
    "edge_strategy_review",
    "quant_research_plan",
)
STOP_RULE_KINDS = ("risk_limit_breached", "improvement_ruled_out")
REPORTED_METRICS = (
    "cagr",
    "total_return",
    "annualized_return",
    "max_drawdown",
    "sharpe",
    "trade_count",
    "total_costs",
)
CHECK_IDS = tuple(f"A{i}" for i in range(1, 11))
SCOPE_KEYS = (
    "run_id",
    "strategy_version",
    "ticket_id",
    "period",
    "universe",
    "units",
    "cost_basis",
    "benchmark",
)
LEAVE_ONE_OUT = ("calendar_year", "stress_window", "top_episodes")
MAX_TOP_EPISODES = 50
TOP_LEVEL = {
    "schema",
    "schema_version",
    "run_id",
    "requested_mode",
    "as_of",
    "claim",
    "calendar",
    "artifacts",
    "series",
    "stress_windows",
    "leave_one_out",
    "top_episode_k",
    "trial_history",
    "fills",
    "episodes",
    "distributions",
    "upstream_evidence",
    "full_audit_evidence",
    "objective_comparison",
}
TOLERANCE_DEFAULTS = {
    "metric_abs": 0.0005,
    "ratio_abs": 0.005,
    "material_abs_pct": 0.01,
    "material_abs_ratio": 0.10,
    "material_count_rel": 0.02,
    "costs_rel": 0.005,
    "material_costs_rel": 0.05,
    "cost_stress_min_bps": 10.0,
    "fragility_share_min": 0.8,
    "concentration_max": 0.5,
    "single_window_share_max": 0.5,
}
PROVENANCE_FIELDS = frozenset(
    {
        "strategy",
        "ticket_id",
        "goal",
        "claim_scope",
        "primary_metric",
        "comparator_series_id",
        "benchmark",
        "units",
        "period",
        "universe",
        "trading_clock",
        "costs",
        "risk_limits",
        "decision_inputs",
        "has_ml_component",
        "selection_adjusted",
        "rule_frozen",
        "tolerances",
        "decision_criteria",
        "required_checks",
        "reported_metrics",
        "min_worthwhile_improvement",
        "stop_rules",
        "stress_windows",
        "accepted_gate_flags",
        "sensitivity_grid",
    }
)
COMMIT_RE = re.compile(r"[0-9A-Za-z]{7,64}")
REPO_RE = re.compile(r"[A-Za-z0-9._/:@+-]{1,200}")
RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
TICKET_RE = re.compile(r"[A-Za-z0-9._:-]{1,128}")
ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
CURRENCY_RE = re.compile(r"[A-Z]{3}")
MAX_ERRORS = 60


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


class Collector:
    """Accumulates validation errors with a field path."""

    def __init__(self):
        self.errors = []

    def err(self, path, msg):
        if len(self.errors) < MAX_ERRORS:
            self.errors.append({"path": path, "message": msg})

    def obj(self, parent, key, path, required=True):
        v = parent.get(key) if isinstance(parent, dict) else None
        if isinstance(v, dict):
            return v
        if v is None and not required:
            return None
        self.err(f"{path}.{key}", "must be an object")
        return None

    def enum(self, parent, key, allowed, path, required=True):
        v = parent.get(key)
        if v is None and not required:
            return None
        if isinstance(v, str) and v in allowed:
            return v
        self.err(f"{path}.{key}", "must be one of the allowed values")
        return None

    def string(self, parent, key, path, required=True, regex=None, maxlen=500):
        v = parent.get(key)
        if v is None and not required:
            return None
        if isinstance(v, str) and v.strip() and len(v) <= maxlen:
            if regex is None or regex.fullmatch(v):
                return v.strip() if regex is None else v
        self.err(f"{path}.{key}", "must be a valid string")
        return None

    def boolean(self, parent, key, path, default=None):
        v = parent.get(key, default)
        if isinstance(v, bool):
            return v
        self.err(f"{path}.{key}", "must be true or false")
        return default

    def number(self, parent, key, path, required=True, lo=None, hi=None, integer=False):
        v = parent.get(key)
        if v is None and not required:
            return None
        ok = is_num(v) and (not integer or (isinstance(v, int)))
        if ok and lo is not None and v < lo:
            ok = False
        if ok and hi is not None and v > hi:
            ok = False
        if ok:
            return v
        self.err(f"{path}.{key}", "must be a finite number in range")
        return None

    def date(self, parent, key, path, required=True):
        v = parent.get(key)
        if v is None and not required:
            return None
        d = parse_date(v)
        if d is None:
            self.err(f"{path}.{key}", "must be a YYYY-MM-DD date")
            return None
        return d


def _strategy(c, claim):
    s = c.obj(claim, "strategy", "claim")
    if s is None:
        return None
    return {
        "name": c.string(s, "name", "claim.strategy"),
        "version": c.string(s, "version", "claim.strategy"),
    }


def _units(c, claim):
    u = c.obj(claim, "units", "claim")
    if u is None:
        return None
    unit = c.enum(u, "return_unit", ("decimal",), "claim.units")
    cur = c.string(u, "currency", "claim.units", regex=CURRENCY_RE)
    return {"return_unit": unit, "currency": cur}


def _period(c, claim):
    p = c.obj(claim, "period", "claim")
    if p is None:
        return None
    start, end = c.date(p, "start", "claim.period"), c.date(p, "end", "claim.period")
    if start and end and start >= end:
        c.err("claim.period", "start must be before end")
        return None
    return {"start": start, "end": end} if start and end else None


def _universe(c, claim):
    u = c.obj(claim, "universe", "claim")
    if u is None:
        return None
    j = u.get("justification")
    if j is not None and not (isinstance(j, str) and len(j) <= 1000):
        c.err("claim.universe.justification", "must be a string or null")
        j = None
    return {
        "kind": c.enum(u, "kind", UNIVERSE_KINDS, "claim.universe"),
        "name": c.string(u, "name", "claim.universe"),
        "justification": j.strip() if isinstance(j, str) and j.strip() else None,
    }


def _clock(c, claim):
    t = c.obj(claim, "trading_clock", "claim")
    if t is None:
        return None
    return {
        "timezone": c.string(t, "timezone", "claim.trading_clock"),
        "observation_time": c.string(t, "observation_time", "claim.trading_clock"),
        "decision_time": c.string(t, "decision_time", "claim.trading_clock"),
        "execution": c.enum(t, "execution", EXECUTIONS, "claim.trading_clock"),
        "execution_lag_sessions": c.number(
            t, "execution_lag_sessions", "claim.trading_clock", lo=0, integer=True
        ),
    }


def _costs(c, claim):
    t = c.obj(claim, "costs", "claim")
    if t is None:
        return None
    return {
        "basis": c.enum(t, "basis", ("net",), "claim.costs"),
        "description": c.string(t, "description", "claim.costs", required=False, maxlen=1000),
        "commission_bps": c.number(t, "commission_bps", "claim.costs", required=False, lo=0),
        "slippage_bps": c.number(t, "slippage_bps", "claim.costs", required=False, lo=0),
    }


def _primary(c, claim):
    p = c.obj(claim, "primary_metric", "claim")
    if p is None:
        return None
    return {
        "name": c.enum(p, "name", METRICS, "claim.primary_metric"),
        "direction": c.enum(p, "direction", DIRECTIONS, "claim.primary_metric"),
    }


def _risk_limits(c, claim):
    r = c.obj(claim, "risk_limits", "claim", required=False)
    if r is None:
        return {"max_drawdown": None}
    v = r.get("max_drawdown")
    if v is not None and not (is_num(v) and 0 < v < 1):
        c.err("claim.risk_limits.max_drawdown", "must be a decimal in (0,1) or null")
        v = None
    return {"max_drawdown": v}


def _tolerances(c, claim):
    t = claim.get("tolerances")
    out = dict(TOLERANCE_DEFAULTS)
    if t is None:
        return out
    if not isinstance(t, dict):
        c.err("claim.tolerances", "must be an object")
        return out
    for key, value in t.items():
        if key not in TOLERANCE_DEFAULTS:
            continue
        if is_num(value) and value >= 0:
            out[key] = float(value)
        else:
            c.err(f"claim.tolerances.{key}", "must be a non-negative number")
    return out


def loosened_tolerances(tol):
    """Names of tolerance keys set looser (larger) than the documented default."""
    return sorted(
        k for k, v in tol.items() if k in TOLERANCE_DEFAULTS and v > TOLERANCE_DEFAULTS[k]
    )


def _stop_rules(c, dc):
    rules = dc.get("stop_rules", [])
    out = []
    if not isinstance(rules, list):
        c.err("claim.decision_criteria.stop_rules", "must be a list")
        return out
    for i, rule in enumerate(rules):
        kind = rule.get("kind") if isinstance(rule, dict) else None
        if isinstance(kind, str) and kind in STOP_RULE_KINDS:
            out.append({"kind": kind})
        else:
            c.err(f"claim.decision_criteria.stop_rules[{i}]", "unsupported stop rule kind")
    return out


def _criteria(c, claim):
    dc = c.obj(claim, "decision_criteria", "claim")
    if dc is None:
        return None
    path = "claim.decision_criteria"
    conf = dc.get("confidence_level", 0.95)
    if not (is_num(conf) and conf in (0.90, 0.95)):
        c.err(f"{path}.confidence_level", "must be 0.90 or 0.95")
        conf = None
    seed = dc.get("seed", 20261066)
    if not (isinstance(seed, int) and not isinstance(seed, bool)):
        c.err(f"{path}.seed", "must be an integer")
        seed = None
    res = dc.get("resamples", 2000)
    if not (isinstance(res, int) and not isinstance(res, bool) and 500 <= res <= 10000):
        c.err(f"{path}.resamples", "must be an integer in 500..10000")
        res = None
    mdsr = dc.get("min_dsr")
    if mdsr is not None and not is_num(mdsr):
        c.err(f"{path}.min_dsr", "must be a number or null")
        mdsr = None
    return {
        "min_worthwhile_improvement": c.number(dc, "min_worthwhile_improvement", path, lo=0),
        "confidence_level": conf,
        "resamples": res,
        "seed": seed,
        "stop_rules": _stop_rules(c, dc),
        "min_dsr": mdsr,
    }


def _str_list(c, claim, key, allowed=None, maxlen=200):
    v = claim.get(key, [])
    if not isinstance(v, list):
        c.err(f"claim.{key}", "must be a list of strings")
        return []
    out = []
    for i, item in enumerate(v):
        ok = isinstance(item, str) and item.strip() and len(item) <= maxlen
        if ok and (allowed is None or item in allowed):
            out.append(item.strip())
        else:
            c.err(f"claim.{key}[{i}]", "invalid list item")
    return out


# Convention fields the auditor compares, per metric. Any other field is rejected so
# free text can never ride along into the report.
CONVENTION_FIELDS = {
    "total_return": ("basis", "period"),
    "cagr": ("day_count", "period"),
    "annualized_return": ("periods_per_year", "compounding"),
    "sharpe": ("periods_per_year", "risk_free", "stdev"),
    "max_drawdown": ("basis", "peak_includes_anchor"),
    "trade_count": ("unit",),
    "total_costs": ("currency", "includes"),
}
CONVENTION_VALUE_MAX = 64


def _convention(c, path, metric, conv):
    """Return (kept, dropped): the metric's own fields with short scalar values, and a count.

    A field that is not defined for the metric, or whose value is not a short string, number or
    boolean, is dropped and counted; its name and value are never kept or echoed. The metric is
    then not compared (see ``auditor_compare.compare``), and the rest of the audit continues.
    """
    if conv is None:
        return None, 0
    if not isinstance(conv, dict):
        c.err(f"{path}.convention", "must be an object or null")
        return None, 0
    allowed = CONVENTION_FIELDS.get(metric, ())
    clean, dropped = {}, 0
    for key, value in conv.items():
        scalar = isinstance(value, (bool, int, float)) or (
            isinstance(value, str) and len(value) <= CONVENTION_VALUE_MAX
        )
        if key in allowed and scalar:
            clean[key] = value
        else:
            dropped += 1
    return clean, dropped


def _reported_metrics(c, claim):
    items = claim.get("reported_metrics", [])
    if not isinstance(items, list):
        c.err("claim.reported_metrics", "must be a list")
        return []
    out = []
    for i, it in enumerate(items):
        path = f"claim.reported_metrics[{i}]"
        if not isinstance(it, dict):
            c.err(path, "must be an object")
            continue
        metric = c.enum(it, "metric", REPORTED_METRICS, path)
        value = c.number(it, "value", path)
        dec = c.number(it, "decimals", path, required=False, lo=0, hi=6, integer=True)
        src = c.string(it, "source_artifact", path, required=False, regex=ID_RE)
        conv, dropped = _convention(c, path, metric, it.get("convention"))
        if metric is not None and value is not None:
            entry = {
                "metric": metric,
                "value": value,
                "decimals": dec,
                "source_artifact": src,
                "convention": conv,
            }
            if dropped:
                entry["convention_fields_dropped"] = dropped
            out.append(entry)
    return out


def _provenance(c, claim):
    prov = claim.get("provenance", {})
    if not isinstance(prov, dict):
        c.err("claim.provenance", "must be an object")
        return {}
    out = {}
    for key, ent in prov.items():
        if not isinstance(key, str) or key not in PROVENANCE_FIELDS:
            c.err("claim.provenance", "unknown field name; use a claim field name")
            continue
        path = f"claim.provenance.{key}"
        if not isinstance(ent, dict):
            c.err(path, "must be an object")
            continue
        out[key] = {
            "fixed_before_testing": c.boolean(ent, "fixed_before_testing", path, default=False),
            "source_artifact": c.string(ent, "source_artifact", path, required=False, regex=ID_RE),
            "note": c.string(ent, "note", path, required=False, maxlen=1000),
        }
    return out


def validate_claim(c, claim):
    if not isinstance(claim, dict):
        c.err("claim", "must be an object")
        return None
    ticket = c.string(claim, "ticket_id", "claim", required=False, regex=TICKET_RE)
    bench = claim.get("benchmark")
    if bench is not None and not (isinstance(bench, str) and len(bench) <= 200):
        c.err("claim.benchmark", "must be a string or null")
        bench = None
    return {
        "strategy": _strategy(c, claim),
        "ticket_id": ticket,
        "goal": c.enum(claim, "goal", GOALS, "claim"),
        "claim_scope": c.enum(claim, "claim_scope", SCOPES, "claim"),
        "primary_metric": _primary(c, claim),
        "comparator_series_id": c.string(
            claim, "comparator_series_id", "claim", required=False, regex=ID_RE
        ),
        "benchmark": bench,
        "units": _units(c, claim),
        "period": _period(c, claim),
        "universe": _universe(c, claim),
        "trading_clock": _clock(c, claim),
        "costs": _costs(c, claim),
        "risk_limits": _risk_limits(c, claim),
        "decision_inputs": _str_list(c, claim, "decision_inputs"),
        "has_ml_component": c.boolean(claim, "has_ml_component", "claim", default=False),
        "selection_adjusted": c.boolean(claim, "selection_adjusted", "claim", default=False),
        "rule_frozen": c.boolean(claim, "rule_frozen", "claim", default=False),
        "tolerances": _tolerances(c, claim),
        "decision_criteria": _criteria(c, claim),
        "required_checks": _str_list(c, claim, "required_checks", allowed=CHECK_IDS),
        "reported_metrics": _reported_metrics(c, claim),
        "provenance": _provenance(c, claim),
    }


def _artifact_scope(c, scope, path):
    if scope is None:
        return {}
    if not isinstance(scope, dict):
        c.err(path, "must be an object")
        return {}
    out = {}
    for key in SCOPE_KEYS:
        if key not in scope or scope[key] is None:
            continue
        v = scope[key]
        if key == "period":
            s = parse_date(v.get("start")) if isinstance(v, dict) else None
            e = parse_date(v.get("end")) if isinstance(v, dict) else None
            if s and e:
                out[key] = {"start": s, "end": e}
            else:
                c.err(f"{path}.period", "must hold start and end dates")
        elif isinstance(v, str) and len(v) <= 300:
            out[key] = v.strip()
        else:
            c.err(f"{path}.{key}", "must be a string")
    return out


def _one_artifact(c, i, ent, seen):
    path = f"artifacts[{i}]"
    if not isinstance(ent, dict):
        c.err(path, "must be an object")
        return {
            "id": f"entry-{i}",
            "path": "",
            "sha256": None,
            "producer": None,
            "producer_version": None,
            "role": None,
            "scope": {},
            "invalid": True,
        }
    aid = c.string(ent, "id", path, regex=ID_RE)
    rec = {
        "id": aid or f"entry-{i}",
        "path": ent.get("path") if isinstance(ent.get("path"), str) else "",
        "sha256": ent.get("sha256"),
        "producer": c.string(ent, "producer", path, required=False, maxlen=200),
        "producer_version": c.string(ent, "producer_version", path, required=False, maxlen=100),
        "role": c.enum(ent, "role", ARTIFACT_ROLES, path),
        "scope": _artifact_scope(c, ent.get("scope"), f"{path}.scope"),
        "invalid": aid is None,
    }
    if not (isinstance(rec["sha256"], str) and HEX64_RE.fullmatch(rec["sha256"])):
        c.err(f"{path}.sha256", "must be 64 lowercase hex characters")
        rec["sha256"] = None
        rec["invalid"] = True
    if rec["role"] is None:
        rec["invalid"] = True
    if aid in seen:
        c.err(f"{path}.id", "duplicate artifact id")
        rec["invalid"] = True
    seen.add(aid)
    return rec


def _artifacts(c, raw):
    if not isinstance(raw, list):
        c.err("artifacts", "must be a list")
        return []
    seen = set()
    return [_one_artifact(c, i, ent, seen) for i, ent in enumerate(raw)]


def _series_item(c, i, ent, claim, seen):
    path = f"series[{i}]"
    if not isinstance(ent, dict):
        c.err(path, "must be an object")
        return None
    sid = c.string(ent, "id", path, regex=ID_RE)
    if sid in seen:
        c.err(f"{path}.id", "duplicate series id")
    seen.add(sid)
    cap = ent.get("initial_capital")
    if cap is not None and not (is_num(cap) and cap > 0):
        c.err(f"{path}.initial_capital", "must be a positive finite number")
        cap = None
    start = ent.get("start_date")
    if start is not None and parse_date(start) is None:
        c.err(f"{path}.start_date", "must be a YYYY-MM-DD date")
        start = None
    cur = c.string(ent, "currency", path, regex=CURRENCY_RE)
    units = claim.get("units") if claim else None
    if cur and units and units.get("currency") and cur != units["currency"]:
        c.err(f"{path}.currency", "must equal claim.units.currency")
    basis = ent.get("basis", "net")
    if not isinstance(basis, str):
        c.err(f"{path}.basis", "must be a string")
        basis = None
    tr = ent.get("total_return")
    if tr is not None and not isinstance(tr, bool):
        c.err(f"{path}.total_return", "must be true, false or null")
        tr = None
    return {
        "id": sid,
        "artifact_id": c.string(ent, "artifact_id", path, regex=ID_RE),
        "role": c.enum(ent, "role", SERIES_ROLES, path),
        "value_column": c.enum(ent, "value_column", VALUE_COLUMNS, path),
        "currency": cur,
        "flow_treatment": c.enum(ent, "flow_treatment", FLOW_TREATMENTS, path),
        "basis": basis,
        "total_return": tr,
        "initial_capital": cap,
        "start_date": start,
        "fitted_with_hindsight": c.boolean(ent, "fitted_with_hindsight", path, default=False),
        "match_basis": c.string(ent, "match_basis", path, required=False, maxlen=300),
        "rebalance": c.string(ent, "rebalance", path, required=False, maxlen=200),
        "cost_model": c.string(ent, "cost_model", path, required=False, maxlen=200),
    }


def _series(c, raw, claim):
    if not isinstance(raw, list):
        c.err("series", "must be a list")
        return []
    seen = set()
    out = [_series_item(c, i, ent, claim, seen) for i, ent in enumerate(raw)]
    out = [s for s in out if s is not None]
    for role in ("strategy", "base_portfolio", "portfolio_with_candidate"):
        if len([s for s in out if s["role"] == role]) > 1:
            c.err(
                "series",
                "exactly one strategy series is allowed"
                if role == "strategy"
                else f"at most one {role} series is allowed",
            )
    return out


def _calendar(c, raw):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        c.err("calendar", "must be an object or null")
        return None
    kind = c.enum(raw, "kind", CALENDAR_KINDS, "calendar")
    out = {"kind": kind, "artifact_id": None, "holidays": [], "explained_gaps": []}
    if kind == "sessions_artifact":
        out["artifact_id"] = c.string(raw, "artifact_id", "calendar", regex=ID_RE)
    if kind == "weekdays":
        hol = raw.get("holidays", [])
        if not isinstance(hol, list):
            c.err("calendar.holidays", "must be a list of dates")
            hol = []
        for i, h in enumerate(hol):
            d = parse_date(h)
            if d is None:
                c.err(f"calendar.holidays[{i}]", "must be a YYYY-MM-DD date")
            else:
                out["holidays"].append(d)
    gaps = raw.get("explained_gaps", [])
    if not isinstance(gaps, list):
        c.err("calendar.explained_gaps", "must be a list")
        gaps = []
    for i, g in enumerate(gaps):
        d = parse_date(g.get("date")) if isinstance(g, dict) else None
        reason = g.get("reason") if isinstance(g, dict) else None
        if d is None or not (isinstance(reason, str) and reason.strip()):
            c.err(f"calendar.explained_gaps[{i}]", "needs a date and a reason")
        else:
            out["explained_gaps"].append({"date": d, "reason": reason.strip()[:300]})
    return out if kind else None


def _windows(c, raw):
    if not isinstance(raw, list):
        c.err("stress_windows", "must be a list")
        return []
    out = []
    for i, w in enumerate(raw):
        path = f"stress_windows[{i}]"
        if not isinstance(w, dict):
            c.err(path, "must be an object")
            continue
        s, e = c.date(w, "start", path), c.date(w, "end", path)
        wid = c.string(w, "id", path, maxlen=100)
        label = c.string(w, "label", path, maxlen=200)
        if s and e and wid and s <= e:
            out.append({"id": wid, "label": label or wid, "start": s, "end": e})
        elif s and e:
            c.err(path, "start must not be after end")
    ordered = sorted(out, key=lambda w: w["start"])
    for a, b in zip(ordered, ordered[1:]):
        if b["start"] <= a["end"]:
            c.err("stress_windows", "windows must not overlap")
            break
    return ordered


def _objective_comparison(c, value):
    """Optional frozen comparison. Absent means the report omits the table."""
    if value is None:
        return None
    if not isinstance(value, dict):
        c.err("objective_comparison", "must be an object")
        return None
    return value


def _leave_one_out(c, raw):
    """Requested leave-one-out diagnostics; null or an empty list requests none."""
    if raw is None:
        return []
    if not isinstance(raw, list) or any(x not in LEAVE_ONE_OUT for x in raw):
        c.err("leave_one_out", "must be a list of: " + ", ".join(LEAVE_ONE_OUT))
        return []
    return sorted(set(raw))


def _ref(c, raw, key):
    if raw is None:
        return None
    aid = raw.get("artifact_id") if isinstance(raw, dict) else None
    if isinstance(aid, str) and ID_RE.fullmatch(aid):
        return aid
    c.err(key, "must be null or an object with artifact_id")
    return None


def _expected_pins(c, ent, path):
    """The ``expected`` pins of one upstream entry; anything unusable is a manifest error."""
    raw = ent.get("expected")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        c.err(f"{path}.expected", "must be an object")
        return {}
    out = {}
    for key in ("check_hash", "input_hash"):
        if raw.get(key) is None:
            continue
        v = raw[key]
        if isinstance(v, str) and HEX64_RE.fullmatch(v):
            out[key] = v
        else:
            c.err(f"{path}.expected.{key}", "must be 64 lowercase hex characters")
    draft = raw.get("draft_id")
    if draft is not None:
        if isinstance(draft, str) and draft.strip() and len(draft) <= 200:
            out["draft_id"] = draft
        else:
            c.err(f"{path}.expected.draft_id", "must be a non-empty string")
    ref = raw.get("draft_artifact_id")
    if ref is not None:
        if isinstance(ref, str) and ID_RE.fullmatch(ref):
            out["draft_artifact_id"] = ref
        else:
            c.err(f"{path}.expected.draft_artifact_id", "must be an artifact id")
    return out


def _upstream(c, raw):
    if not isinstance(raw, list):
        c.err("upstream_evidence", "must be a list")
        return []
    out = []
    for i, ent in enumerate(raw):
        path = f"upstream_evidence[{i}]"
        if not isinstance(ent, dict):
            c.err(path, "must be an object")
            continue
        aid = c.string(ent, "artifact_id", path, regex=ID_RE)
        kind = c.enum(ent, "kind", UPSTREAM_KINDS, path)
        flags = ent.get("accepted_gate_flags", [])
        if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
            c.err(f"{path}.accepted_gate_flags", "must be a list of strings")
            flags = []
        expected = _expected_pins(c, ent, path)
        if aid and kind:
            out.append(
                {
                    "artifact_id": aid,
                    "kind": kind,
                    "accepted_gate_flags": flags,
                    "expected": expected,
                }
            )
    return out


FULL_SINGLE = (
    ("frozen_rules_artifact", "frozen_rules"),
    ("code_artifact", "code_snapshot"),
    ("environment_artifact", "environment_record"),
)
FULL_LISTS = (
    ("data_artifacts", None),
    ("replay", "replay_evidence"),
    ("perturbation", "perturbation_evidence"),
    ("sensitivity", "sensitivity_evidence"),
)


def _code_ref(c, raw):
    if raw is None:
        return None
    ok = (
        isinstance(raw, dict)
        and isinstance(raw.get("repo"), str)
        and REPO_RE.fullmatch(raw["repo"])
        and isinstance(raw.get("commit"), str)
        and COMMIT_RE.fullmatch(raw["commit"])
    )
    if not ok:
        c.err("full_audit_evidence.code_ref", "must hold a repo and a commit hash")
        return None
    return {"repo": raw["repo"], "commit": raw["commit"]}


def _full_audit(c, raw):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        c.err("full_audit_evidence", "must be an object or null")
        return None
    out = {"artifact_ids": [], "required_roles": []}
    for key, role in FULL_SINGLE:
        v = raw.get(key)
        out[key] = None
        if v is None:
            continue
        if isinstance(v, str) and ID_RE.fullmatch(v):
            out[key] = v
            out["artifact_ids"].append(v)
            out["required_roles"].append((v, role))
        else:
            c.err(f"full_audit_evidence.{key}", "must be an artifact id or null")
    for key, role in FULL_LISTS:
        v = raw.get(key, [])
        out[key] = []
        if not isinstance(v, list):
            c.err(f"full_audit_evidence.{key}", "must be a list of artifact ids")
            continue
        for item in v:
            if isinstance(item, str) and ID_RE.fullmatch(item):
                out[key].append(item)
                out["artifact_ids"].append(item)
                if role:
                    out["required_roles"].append((item, role))
            else:
                c.err(f"full_audit_evidence.{key}", "must be a list of artifact ids")
    seeds = raw.get("seeds", [])
    if isinstance(seeds, list) and all(
        isinstance(s, int) and not isinstance(s, bool) for s in seeds
    ):
        out["seeds"] = list(seeds)
    else:
        c.err("full_audit_evidence.seeds", "must be a list of integers")
        out["seeds"] = []
    out["code_ref"] = _code_ref(c, raw.get("code_ref"))
    return out


def _cross_refs(c, m):
    ids = {a["id"]: a for a in m["artifacts"]}
    for s in m["series"]:
        art = ids.get(s["artifact_id"])
        if art is None or art["role"] != "series_csv":
            c.err(f"series.{s['id']}", "artifact_id must name a series_csv artifact")
    cal = m["calendar"]
    if cal and cal["kind"] == "sessions_artifact":
        art = ids.get(cal["artifact_id"])
        if art is None or art["role"] != "calendar_csv":
            c.err("calendar", "artifact_id must name a calendar_csv artifact")
    for key, role in (
        ("fills", "fills_csv"),
        ("episodes", "episodes_csv"),
        ("distributions", "distributions_csv"),
        ("trial_history", "trial_ledger"),
    ):
        ref = m[key]
        if ref is not None and (ids.get(ref) is None or ids[ref]["role"] != role):
            c.err(key, f"artifact_id must name a {role} artifact")
    for u in m["upstream_evidence"]:
        if u["artifact_id"] not in ids:
            c.err("upstream_evidence", "artifact_id is not declared in artifacts")
        ref = u["expected"].get("draft_artifact_id")
        if ref is not None and ref not in ids:
            c.err("upstream_evidence", "expected.draft_artifact_id is not declared in artifacts")
    _full_audit_refs(c, m, ids)
    claim = m["claim"]
    if claim:
        cmp_id = claim.get("comparator_series_id")
        if cmp_id:
            target = next((s for s in m["series"] if s["id"] == cmp_id), None)
            if target is not None and target["role"] not in COMPARATOR_ROLES:
                c.err("claim.comparator_series_id", "must name a benchmark or control series")
        for rm in claim["reported_metrics"]:
            if rm["source_artifact"] and rm["source_artifact"] not in ids:
                c.err("claim.reported_metrics", "source_artifact is not declared in artifacts")


def _full_audit_refs(c, m, ids):
    full = m["full_audit_evidence"]
    if not full:
        return
    for aid in full["artifact_ids"]:
        if aid not in ids:
            c.err("full_audit_evidence", "an artifact id is not declared in artifacts")
    for aid, want in full["required_roles"]:
        art = ids.get(aid)
        if art is not None and art["role"] != want:
            c.err("full_audit_evidence", f"artifact {aid} must have role {want}")


def validate_manifest(obj):
    """Validate the parsed manifest. Raises ManifestError only for schema mismatch."""
    schema, version = obj.get("schema"), obj.get("schema_version")
    if not (isinstance(schema, str) and schema == MANIFEST_SCHEMA):
        raise ManifestError("manifest schema must be " + MANIFEST_SCHEMA)
    if not (isinstance(version, str) and version == MANIFEST_VERSION):
        raise ManifestError("manifest schema_version must be " + MANIFEST_VERSION)
    c = Collector()
    run_id = c.string(obj, "run_id", "manifest", regex=RUN_ID_RE)
    mode = c.enum(obj, "requested_mode", MODES, "manifest")
    as_of = c.date(obj, "as_of", "manifest")
    claim = validate_claim(c, obj.get("claim"))
    m = {
        "run_id": run_id or "invalid",
        "requested_mode": mode or "quick_review",
        "as_of": as_of,
        "claim": claim,
        "calendar": _calendar(c, obj.get("calendar")),
        "artifacts": _artifacts(c, obj.get("artifacts", [])),
        "series": _series(c, obj.get("series", []), claim),
        "stress_windows": _windows(c, obj.get("stress_windows", [])),
        "leave_one_out": _leave_one_out(c, obj.get("leave_one_out")),
        "trial_history": _ref(c, obj.get("trial_history"), "trial_history"),
        "fills": _ref(c, obj.get("fills"), "fills"),
        "episodes": _ref(c, obj.get("episodes"), "episodes"),
        "distributions": _ref(c, obj.get("distributions"), "distributions"),
        "upstream_evidence": _upstream(c, obj.get("upstream_evidence", [])),
        "full_audit_evidence": _full_audit(c, obj.get("full_audit_evidence")),
        "objective_comparison": _objective_comparison(c, obj.get("objective_comparison")),
    }
    k = obj.get("top_episode_k")
    if "top_episodes" in m["leave_one_out"]:
        if type(k) is not int or not 1 <= k <= MAX_TOP_EPISODES:
            c.err("top_episode_k", f"top_episodes requires an integer from 1 to {MAX_TOP_EPISODES}")
        else:
            m["top_episode_k"] = k
    elif "top_episode_k" in obj:
        c.err("top_episode_k", "only valid with top_episodes in leave_one_out")
    _cross_refs(c, m)
    m["errors"] = c.errors
    m["unknown_fields"] = sorted(k for k in obj if isinstance(k, str) and k not in TOP_LEVEL)[:20]
    return m
