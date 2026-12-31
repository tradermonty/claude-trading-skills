"""Manifest loading and validation: header fields, calendar, rebalance, costs and tolerances.

``load`` returns ``(model, errors)``. An input problem is an error entry with a code from the
documented list; the model is None when any error exists.
"""

from __future__ import annotations

import os

import spa_activity_load as AL
import spa_check as C
import spa_io
import spa_scenarios as SC
import spa_series as S
import spa_series_load as SL
import spa_timing_load as TL

SCHEMA = "strategy_portfolio_analysis_manifest"
SCHEMA_VERSION = "1.0"
MAX_CELLS = 10_000_000
MAX_BPS = 1000
KNOWN_TOP = {
    "schema",
    "schema_version",
    "analysis_id",
    "as_of",
    "currency",
    "initial_capital",
    "window",
    "alignment",
    "calendar",
    "strategies",
    "cash",
    "passive_control",
    "rebalance",
    "costs",
    "scenarios",
    "leave_one_out",
    "grids",
    "selection",
    "holdings",
    "activity",
    "allocation_timing",
    "sector_exposures",
    "stress_windows",
    "risk_limits",
    "tolerances",
    "provenance",
}
FREQUENCIES = ("week_end", "month_end", "quarter_end")
TOLERANCE_DEFAULTS = {
    "weight_sum_tolerance": 1e-9,
    "reconciliation_rel": 1e-9,
    "identical_abs": 1e-12,
    "near_identical_corr": 0.995,
    "near_identical_te": 0.01,
    "tie_abs": 1e-12,
    "rolling_window": 63,
    "risk_capital_gap": 0.20,
    "single_window_share_max": 0.5,
    "max_snapshot_age_days": 31,
    "coverage_min": 0.98,
}
# (minimum, maximum, integer only) for each tolerance; rolling_window is also capped by the
# number of aligned return days once the series are loaded.
TOLERANCE_RANGES = {
    "weight_sum_tolerance": (0.0, 1e-6, False),
    "reconciliation_rel": (1e-14, 1e-6, False),
    "identical_abs": (0.0, 1e-6, False),
    "near_identical_corr": (0.5, 1.0, False),
    "near_identical_te": (0.0, 0.1, False),
    "tie_abs": (0.0, 1e-6, False),
    "rolling_window": (2, 100000, True),
    "risk_capital_gap": (0.0, 1.0, False),
    "single_window_share_max": (0.0, 1.0, False),
    "max_snapshot_age_days": (0, 3650, True),
    "coverage_min": (0.0, 1.0, False),
}
# +1: a larger value is looser; -1: a smaller value is looser.
LOOSER_DIRECTION = {
    "weight_sum_tolerance": 1,
    "reconciliation_rel": 1,
    "identical_abs": 1,
    "near_identical_corr": -1,
    "near_identical_te": 1,
    "tie_abs": 1,
    "risk_capital_gap": 1,
    "single_window_share_max": 1,
    "max_snapshot_age_days": 1,
    "coverage_min": -1,
}
PROVENANCE_KEYS = (
    "scenarios",
    "grids",
    "leave_one_out",
    "stress_windows",
    "risk_limits",
    "tolerances",
)
LIMIT_KEYS = ("max_drawdown", "max_volatility", "max_single_weight", "max_risk_share")


class Model:
    """Everything the analysis needs, after validation and alignment."""

    def __init__(self):
        self.notes = []


def _tolerances(chk, raw, provenance):
    out = dict(TOLERANCE_DEFAULTS)
    if raw is None:
        return out
    if not isinstance(raw, dict):
        chk.bad("tolerances", "must be an object")
        return out
    for key, value in raw.items():
        if key not in TOLERANCE_DEFAULTS or not C.is_number(value) or value < 0:
            chk.bad("tolerances." + str(key), "unknown key or invalid number")
            continue
        low, high, integer = TOLERANCE_RANGES[key]
        if (integer and not isinstance(value, int)) or not low <= value <= high:
            chk.bad(
                "tolerances." + key,
                f"must be {'an integer' if integer else 'a number'} in [{low:g}, {high:g}]",
            )
            continue
        out[key] = value
    fixed = bool((provenance.get("tolerances") or {}).get("fixed_before_outcomes"))
    loosened = [k for k, d in LOOSER_DIRECTION.items() if (out[k] - TOLERANCE_DEFAULTS[k]) * d > 0]
    if loosened and not fixed:
        chk.note("tolerance_loosened_retrospectively", ", ".join(sorted(loosened)))
    return out


def _provenance(chk, raw):
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        chk.bad("provenance", "must be an object")
        return {}
    out = {}
    for key, entry in raw.items():
        if key not in PROVENANCE_KEYS or not isinstance(entry, dict):
            chk.bad("provenance." + str(key), "unknown key or not an object")
            continue
        flag = entry.get("fixed_before_outcomes")
        if not isinstance(flag, bool):
            chk.bad(f"provenance.{key}.fixed_before_outcomes", "must be true or false")
            continue
        note = C.check_text(chk, entry.get("note"), f"provenance.{key}.note")
        out[key] = {"fixed_before_outcomes": flag, "note": note}
    return out


def _rebalance(chk, raw):
    if raw is None:
        chk.err("assumption_missing:rebalance", "rebalance", "a rebalance policy is required")
        return None
    policy = raw.get("policy") if isinstance(raw, dict) else None
    if policy in ("buy_and_hold", "daily"):
        return {"policy": policy}
    if policy == "calendar" and raw.get("frequency") in FREQUENCIES:
        return {"policy": "calendar", "frequency": raw["frequency"]}
    chk.bad("rebalance", "policy must be buy_and_hold, daily or calendar with a frequency")
    return None


def _costs(chk, raw, sleeve_ids):
    if raw is None:
        chk.err("assumption_missing:costs", "costs", "a cost convention is required")
        return None
    if not isinstance(raw, dict):
        chk.bad("costs", "must be an object")
        return None
    bps = raw.get("incremental_turnover_bps")
    default = bps.get("default") if isinstance(bps, dict) else None
    by = bps.get("by_strategy", {}) if isinstance(bps, dict) else None
    ok = C.is_number(default) and 0 <= default <= MAX_BPS and isinstance(by, dict)
    ok = ok and all(k in sleeve_ids and C.is_number(v) and 0 <= v <= MAX_BPS for k, v in by.items())
    if not ok:
        chk.bad(
            "costs.incremental_turnover_bps",
            f"needs a default and by_strategy entries for known ids, each from 0 to {MAX_BPS} bps",
        )
    if raw.get("turnover_convention") != "sum_abs_traded_notional":
        chk.bad("costs.turnover_convention", "must be sum_abs_traded_notional")
    if raw.get("initial_funding") not in ("from_parent", "none"):
        chk.bad("costs.initial_funding", "must be from_parent or none")
    if raw.get("internal_strategy_costs") != "included_in_net_returns":
        chk.bad("costs.internal_strategy_costs", "must be included_in_net_returns")
    if not ok:
        return None
    return {
        "default_bps": float(default),
        "by_strategy": {k: float(v) for k, v in by.items()},
        "initial_funding": raw.get("initial_funding"),
        "digest_source": {
            "default": float(default),
            "by_strategy": {k: float(v) for k, v in sorted(by.items())},
        },
    }


def _risk_limits(chk, raw):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        chk.bad("risk_limits", "must be null or an object")
        return None
    for key in sorted(str(k) for k in raw):
        if key not in LIMIT_KEYS:
            chk.bad("risk_limits." + key[:60], "unknown limit; use " + ", ".join(LIMIT_KEYS))
    out = {}
    for key in LIMIT_KEYS:
        value = raw.get(key)
        if value is not None and not (C.is_number(value) and 0 < value <= 1):
            chk.bad("risk_limits." + key, "must be a decimal in (0, 1] or null")
        out[key] = value
    return out


def _stress_windows(chk, raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        chk.bad("stress_windows", "must be a list")
        return []
    out, seen = [], set()
    for i, w in enumerate(raw):
        path = f"stress_windows[{i}]"
        if not isinstance(w, dict):
            chk.bad(path, "must be an object")
            continue
        start, end = C.get_date(chk, w, "start", path), C.get_date(chk, w, "end", path)
        wid, label = w.get("id"), C.get_str(chk, w, "label", path, 200)
        if not isinstance(wid, str) or not C.ID_RE.fullmatch(wid):
            chk.bad(path + ".id", "must match the strategy ID rule")
            continue
        if wid in seen:
            chk.err("duplicate_id", path + ".id", wid)
            continue
        seen.add(wid)
        if start and end and start <= end:
            out.append({"id": wid, "label": label or wid, "start": start, "end": end})
        elif start and end:
            chk.bad(path, "start must not be after end")
    out.sort(key=lambda w: w["start"])
    for a, b in zip(out, out[1:]):
        if b["start"] <= a["end"]:
            chk.bad("stress_windows", "windows must not overlap")
            break
    return out


def _header(chk, m, model):
    if m.get("schema") != SCHEMA or m.get("schema_version") != SCHEMA_VERSION:
        chk.err("schema_mismatch", "schema", f"expected {SCHEMA} {SCHEMA_VERSION}")
    for key in sorted(set(m) - KNOWN_TOP):
        if C.check_text(chk, key, "manifest.keys") is not None:
            chk.note("unknown_top_level_key", key)
    aid = m.get("analysis_id")
    if not isinstance(aid, str) or not C.RUN_ID_RE.fullmatch(aid):
        chk.bad("analysis_id", "must match the run-ID rule")
    model.analysis_id = aid
    model.as_of = C.get_date(chk, m, "as_of", "")
    cur = m.get("currency")
    if not isinstance(cur, str) or not C.CURRENCY_RE.fullmatch(cur):
        chk.bad("currency", "must be a three-letter upper-case code")
    model.currency = cur
    cap = m.get("initial_capital")
    if not C.is_number(cap) or cap <= 0:
        chk.bad("initial_capital", "must be a finite number above zero")
    model.capital = float(cap) if C.is_number(cap) and cap > 0 else None
    win = m.get("window")
    start = C.get_date(chk, win, "start", "window") if isinstance(win, dict) else None
    end = C.get_date(chk, win, "end", "window") if isinstance(win, dict) else None
    if not isinstance(win, dict):
        chk.bad("window", "must be an object with start and end")
    elif start and end and not start < end:
        chk.bad("window", "start must be before end")
    model.window = (start, end)
    if model.as_of and end and model.as_of < end:
        chk.err("as_of_before_window_end", "as_of", "rows after as_of are never read")
    alignment = m.get("alignment")
    if alignment is None:
        alignment = {"mode": "strict"}
    if not isinstance(alignment, dict):
        chk.bad("alignment", "must be an object")
        alignment = {"mode": "strict"}
    mode = alignment.get("mode")
    reason = C.check_text(
        chk, alignment.get("reason"), "alignment.reason", required=mode == "common_window"
    )
    if mode == "common_window":
        if alignment.get("requested_by_user") is not True:
            chk.bad("alignment", "common_window needs requested_by_user true and a reason")
    elif mode != "strict":
        chk.bad("alignment", "mode must be strict or common_window")
    model.alignment_mode = mode if mode in ("strict", "common_window") else "strict"
    model.alignment_reason = reason


def _calendar(chk, raw, base_dir, budget, model):
    """Returns (Calendar, explained gap dict) or (None, {})."""
    if raw is None:
        chk.err("calendar_missing", "calendar", "a calendar is required")
        return None, {}
    if not isinstance(raw, dict):
        chk.bad("calendar", "must be an object")
        return None, {}
    kind = raw.get("kind")
    explained = {}
    gaps, holidays_raw = raw.get("explained_gaps"), raw.get("holidays")
    if gaps is not None and not isinstance(gaps, list):
        chk.bad("calendar.explained_gaps", "must be a list")
        gaps = []
    if holidays_raw is not None and not isinstance(holidays_raw, list):
        chk.bad("calendar.holidays", "must be a list")
        holidays_raw = []
    index = {}
    for i, gap in enumerate(gaps or []):
        d = S.parse_date(gap.get("date")) if isinstance(gap, dict) else None
        reason = gap.get("reason") if isinstance(gap, dict) else None
        if d is None or not C.text_ok(reason, C.TEXT_MAX) or not reason.strip():
            chk.bad(f"calendar.explained_gaps[{i}]", "needs a date and a reason")
        elif d in explained:
            chk.err("duplicate_id", f"calendar.explained_gaps[{i}]", d.isoformat())
        else:
            explained[d] = reason.strip()
            index[d] = i
    model.explained_index = index
    if kind == "all_days":
        return S.Calendar("all_days"), explained
    if kind == "weekdays":
        holidays = []
        for i, h in enumerate(holidays_raw or []):
            d = S.parse_date(h)
            if d is None:
                chk.bad(f"calendar.holidays[{i}]", "must be a YYYY-MM-DD date")
            else:
                holidays.append(d)
        return S.Calendar("weekdays", holidays=holidays), explained
    if kind == "sessions_artifact":
        raw_bytes = SL.read_bound(chk, base_dir, raw, "calendar", budget)
        if raw_bytes is None:
            return None, {}
        dates, why = S.parse_calendar_csv(raw_bytes)
        if dates is None:
            chk.err("series_invalid:calendar:columns", "calendar", why)
            return None, {}
        return S.Calendar("sessions_artifact", sessions=dates), explained
    chk.bad("calendar.kind", "must be weekdays, all_days or sessions_artifact")
    return None, {}


def _cash_and_passive(chk, m, strategies):
    """Resolve the cash sleeve and passive control. Returns (cash_id, cash_mode, passive_id)."""
    cash, cash_id, mode = m.get("cash"), None, None
    roles = {s["id"]: s["role"] for s in strategies}
    if cash is not None:
        mode = cash.get("mode") if isinstance(cash, dict) else None
        cash_ref = cash.get("strategy_id") if isinstance(cash, dict) else None
        note = (
            C.check_text(chk, cash.get("note"), "cash.note", required=True)
            if (mode == "declared_zero")
            else None
        )
        if mode == "declared_zero" and note is not None:
            cash_id = "cash"
            if "cash" in roles:
                chk.err(
                    "duplicate_id",
                    "cash",
                    "a strategy already uses the id cash; the declared zero-yield cash sleeve "
                    "is added under that id",
                )
        elif mode == "declared_zero":
            mode = None
        elif mode == "series" and isinstance(cash_ref, str) and roles.get(cash_ref) == "cash":
            cash_id = cash_ref
        else:
            chk.bad(
                "cash",
                "needs mode declared_zero with a note, or series naming a role cash strategy",
            )
            mode = None
    for sid, role in roles.items():
        if role == "cash" and sid != cash_id:
            chk.bad(
                "strategies", f"strategy {sid} has role cash but is not the declared cash series"
            )
    passive = m.get("passive_control")
    passive_id = None
    if passive is not None:
        pid = passive.get("strategy_id") if isinstance(passive, dict) else None
        if isinstance(pid, str) and roles.get(pid) == "passive_control":
            passive_id = pid
        else:
            chk.bad("passive_control", "must name a strategy with role passive_control")
    return cash_id, mode, passive_id


def _fees(costs, sleeve_ids, cash_id):
    fees = []
    for sid in sleeve_ids:
        if sid in costs["by_strategy"]:
            bps = costs["by_strategy"][sid]
        elif sid == cash_id:
            bps = 0.0
        else:
            bps = costs["default_bps"]
        fees.append(bps / 1e4)
    return fees


def _extras(chk, m, model, base_dir, budget, strategy_ids):
    """Holdings, sector exposures, stress windows, risk limits."""
    model.stress_windows = _stress_windows(chk, m.get("stress_windows"))
    model.risk_limits = _risk_limits(chk, m.get("risk_limits"))
    model.holdings_entries = SL.read_holdings(
        chk, m.get("holdings"), base_dir, budget, strategy_ids
    )
    model.sector_exposures_raw = SL.read_sectors(chk, m.get("sector_exposures"), strategy_ids)


def load(path):
    """Read, validate and align a manifest. Returns (model, errors)."""
    try:
        return _load(path)
    except (TypeError, AttributeError, KeyError, ValueError, IndexError, OverflowError) as exc:
        detail = f"unexpected structure ({type(exc).__name__})"
        return None, [{"code": "manifest_unusable", "path": "", "detail": detail}]


def _load(path):
    try:
        m, raw = spa_io.load_manifest_file(path)
    except spa_io.ManifestError as exc:
        return None, [{"code": "manifest_unusable", "path": "", "detail": str(exc)[:200]}]
    chk = C.Checker()
    model = Model()
    model.manifest = m
    model.manifest_sha256 = spa_io.sha256_hex(raw)
    base_dir = os.path.dirname(os.path.abspath(path))
    budget = spa_io.ReadBudget()
    _header(chk, m, model)
    model.provenance = _provenance(chk, m.get("provenance"))
    model.tolerances = _tolerances(chk, m.get("tolerances"), model.provenance)
    model.rebalance = _rebalance(chk, m.get("rebalance"))
    model.explained_index = {}
    calendar, explained = _calendar(chk, m.get("calendar"), base_dir, budget, model)
    model.calendar, model.explained = calendar, explained
    strategies = SL.parse_strategies(chk, m.get("strategies"), model)
    model.strategy_entries = strategies
    cash_id, cash_mode, passive_id = _cash_and_passive(chk, m, strategies)
    model.cash_id, model.cash_mode, model.passive_id = cash_id, cash_mode, passive_id
    model.sleeves = SL.sleeve_list(model)
    model.sleeve_ids = [s["id"] for s in model.sleeves]
    model.costs = _costs(chk, m.get("costs"), model.sleeve_ids)
    SL.load_series(chk, model, base_dir, budget)
    _extras(chk, m, model, base_dir, budget, {s["id"] for s in strategies})
    _scenarios(chk, m, model)
    model.activity = None
    if "activity" in m:
        model.activity = AL.read_activity(chk, m["activity"], base_dir, budget, model)
    _finish(chk, m, model)
    model.allocation_timing = None
    if not chk.errors and "allocation_timing" in m:
        model.allocation_timing = TL.read_timing(chk, m["allocation_timing"], model)
    if chk.errors:
        return None, chk.errors
    return model, []


def _scenarios(chk, m, model):
    model.strategy_sleeves = [s["id"] for s in model.sleeves if s["kind"] != "cash"]
    if model.capital is None or len(model.strategy_entries) < 1:
        model.scenarios = []
        return
    ctx = SC.Context(
        model.sleeve_ids,
        model.strategy_sleeves,
        model.cash_id,
        model.passive_id,
        model.tolerances["weight_sum_tolerance"],
        model.capital,
    )
    model.scenarios = SC.expand(
        chk, m.get("scenarios"), m.get("grids"), m.get("leave_one_out"), ctx
    )


def _finish(chk, m, model):
    chk.notes.extend(model.notes)
    model.notes = chk.notes
    sel = m.get("selection")
    ids = {s["id"] for s in model.scenarios}
    if sel is not None:
        picked = sel.get("selected_scenario_id") if isinstance(sel, dict) else None
        ok = isinstance(picked, str) and picked in ids
        if not ok:
            chk.bad("selection", "needs selected_scenario_id of a known scenario")
        if isinstance(sel, dict):
            C.check_text(chk, sel.get("selection_rule"), "selection.selection_rule", required=True)
            C.check_text(chk, sel.get("rationale"), "selection.rationale", C.LONG_TEXT_MAX)
    model.selection = sel
    if not chk.errors and getattr(model, "dates", None) is not None:
        explicit = isinstance(m.get("tolerances"), dict) and "rolling_window" in m["tolerances"]
        if explicit and model.tolerances["rolling_window"] > len(model.dates) - 1:
            chk.bad("tolerances.rolling_window", "must not exceed the aligned return days")
        cells = len(model.scenarios) * len(model.dates) * len(model.sleeve_ids)
        if cells > MAX_CELLS:
            chk.err(
                "analysis_too_large",
                "scenarios",
                f"{cells} scenario-date-sleeve cells exceed {MAX_CELLS}",
            )
