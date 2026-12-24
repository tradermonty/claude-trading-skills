"""Auditor A10 pair export: two NAV series and a manifest fragment for trading-strategy-auditor.

The pair is one scenario and its parent, simulated with the same capital, calendar, rebalance
policy and cost convention. Each series is ``date,nav``: an anchor row equal to the declared
capital, then the post-cost NAV per date, taken from the same engine arrays as
``scenarios/<id>_nav.csv``. The export never audits, never invents a claim and never pads a short
series. Standard library only; float formatting is ``repr`` so re-runs are byte-identical.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re

import spa_redact as RD
import spa_series as S

SCHEMA = "strategy_portfolio_auditor_export"
SCHEMA_VERSION = "1.0"
PRODUCER = "strategy-portfolio-analyzer"
MIN_ALIGNED_DAYS = 126  # the auditor's A5/A10 minimum (auditor_ctx.MIN_ALIGNED_DAYS)
HELD_TOL = 1e-12  # a parent weight above this counts as already holding the candidate
MIN_NAV_REL = 1e-6  # a NAV below this share of the capital cannot be rebuilt from returns
DATE_HEADROOM_DAYS = 30  # the auditor steps past the last date; refuse dates too close to date.max
CAPITAL_REL_TOL = 1e-9  # the auditor's funded-identity capital tolerance
BASE_FILE = "base_portfolio.csv"
WITH_FILE = "portfolio_with_candidate.csv"
CALENDAR_FILE = "calendar_sessions.csv"
BASE_SERIES, WITH_SERIES = "spa-base", "spa-with-candidate"
NOTICE = (
    "Export only. Not audited. The auditor decides funded identity, uncertainty and disposition."
)
HEX_GROUP = re.compile(r"(.{4})(?=.)")
RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


class ExportError(Exception):
    """The requested pair cannot be exported. ``code`` is a stable rejection code."""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def rebalance_text(policy):
    """``buy_and_hold``, ``daily`` or ``calendar:<frequency>``."""
    if policy.get("policy") == "calendar":
        return "calendar:" + policy["frequency"]
    return policy["policy"]


def cost_model_text(costs):
    """Deterministic cost-model label with a digest of the canonical costs object.

    The digest is split into groups of four so that it never holds a run of eight digits, which
    the auditor's redaction patterns would mask.
    """
    canonical = json.dumps(costs["digest_source"], sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return (
        "spa-v1 incremental sum_abs_traded_notional bps schedule "
        + HEX_GROUP.sub(r"\1-", digest)
        + "; initial_funding "
        + costs["initial_funding"]
        + "; internal costs in net strategy returns"
    )


def scenario_assumptions(model, sim):
    """Everything the auditor's funded-identity probe compares, read from one simulated scenario."""
    return {
        "currency": model.currency,
        "initial_capital": sim["nav"][0],
        "rebalance": rebalance_text(model.rebalance),
        "cost_model": cost_model_text(model.costs),
        "dates": tuple(d.isoformat() for d in model.dates),
    }


def compare_assumptions(base, other):
    """Names of the assumptions that differ between the two scenarios (empty when they agree)."""
    diffs = []
    for key in ("currency", "rebalance", "cost_model", "dates"):
        if base[key] != other[key]:
            diffs.append(key)
    a, b = base["initial_capital"], other["initial_capital"]
    if not (a > 0 and b > 0) or abs(a / b - 1.0) > CAPITAL_REL_TOL:
        diffs.append("initial_capital")
    return sorted(diffs)


def resolve_pair(model, scenario_id):
    """Return (parent record, scenario record). Raises ExportError for a pair that is not exportable."""
    by_id = {s["id"]: s for s in model.scenarios}
    sc = by_id.get(scenario_id)
    if sc is None:
        raise ExportError("scenario_missing", "no scenario with this id")
    if sc["class"] != "alternative" or sc["no_trade"] or not sc["candidate"]:
        raise ExportError(
            "scenario_not_exportable",
            "only a funded candidate, a grid cell or a user alternative with a candidate can be exported",
        )
    moves = sc["moves"] or []
    if not moves or any(m.get("to") != sc["candidate"] for m in moves):
        raise ExportError(
            "scenario_not_exportable", "every move of the scenario must fund its candidate"
        )
    parent = by_id.get(sc["parent"])
    if parent is None:
        raise ExportError("scenario_missing", "the scenario has no parent in the analysis")
    if parent["kind"] != "base":
        raise ExportError(
            "scenario_not_exportable",
            "the parent must be the base scenario; a funded parent has paid its own entry cost",
        )
    if parent["weights"].get(sc["candidate"], 0.0) > HELD_TOL:
        raise ExportError(
            "scenario_not_exportable",
            "the base already holds the candidate; A10 would measure more of it, not adding it",
        )
    dup = duplicate_holdings(model, parent, sc["candidate"])
    if dup:
        raise ExportError(
            "scenario_not_exportable",
            "the candidate input series is byte-identical to a held strategy: " + ", ".join(dup),
        )
    return parent, sc


def duplicate_holdings(model, parent, candidate_id):
    """Ids of strategies the base holds whose input file has the candidate's SHA-256."""
    digests = {e["id"]: e.get("sha256") for e in model.strategy_entries}
    mine = digests.get(candidate_id)
    if not mine:
        return []
    return sorted(
        sid
        for sid, w in parent["weights"].items()
        if sid != candidate_id and w > HELD_TOL and digests.get(sid) == mine
    )


def similarity_findings(parent, candidate_id, pairs):
    """(refusals, caveats) from the analyzer's returns classes between the candidate and held sleeves."""
    refuse, caveats = [], []
    for p in pairs:
        if candidate_id not in (p["a"], p["b"]):
            continue
        other = p["b"] if p["a"] == candidate_id else p["a"]
        if parent["weights"].get(other, 0.0) <= HELD_TOL:
            continue
        if p["class"] == "identical":
            refuse.append(other)
        elif p["class"] in ("near_identical", "scaled_clone_suspect"):
            caveats.append(f"candidate_{p['class']}_to:{other}")
    return sorted(refuse), sorted(caveats)


def check_date_range(model):
    """Refuse an analysis whose last date the auditor cannot step past."""
    limit = datetime.date.max - datetime.timedelta(days=DATE_HEADROOM_DAYS)
    if model.dates[-1] > limit:
        raise ExportError("date_out_of_range", "the last date is too close to 9999-12-31")


def check_nav(model, sim, name):
    """Length, anchor and positivity checks on one simulated NAV path."""
    nav = sim["nav"]
    if len(nav) != len(model.dates):
        raise ExportError("series_invalid:" + name, "NAV length differs from the date list")
    if abs(nav[0] / model.capital - 1.0) > CAPITAL_REL_TOL:
        raise ExportError("series_invalid:" + name, "the anchor NAV is not the declared capital")
    floor = MIN_NAV_REL * model.capital
    if not all(math.isfinite(v) and v >= floor for v in nav):
        raise ExportError(
            "series_invalid:" + name, "the NAV falls below the floor the auditor can rebuild"
        )


def _nav_text(model, sim):
    lines = ["date,nav"]
    for d, value in zip(model.dates, sim["nav"]):
        lines.append(d.isoformat() + "," + repr(float(value)))
    return "\n".join(lines) + "\n"


def _check_own_csv(model, name, text):
    """Run the copied auditor series probes over our own bytes; a failing file is never written."""
    data = S.parse_series_csv(text.encode("utf-8"))
    meta = {"value_column": "nav", "flow_treatment": "none", "basis": "net"}
    probes, rows = S.validate_series(meta, data, model.calendar, None, set(model.explained))
    failed = [p["id"] for p in probes if p["status"] == "FAIL"]
    if rows is None or failed:
        raise ExportError(
            "series_invalid:" + name, "the exported series fails: " + ", ".join(failed or ["rows"])
        )


def _artifact(art_id, path, data, role, scope):
    return {
        "id": art_id,
        "path": path,
        "sha256": hashlib.sha256(data).hexdigest(),
        "producer": PRODUCER,
        "producer_version": SCHEMA_VERSION,
        "role": role,
        "scope": scope,
    }


def _series_entry(sid, art_id, role, model, assumptions):
    entry = next(e for e in model.strategy_entries if e["role"] != "cash")
    return {
        "id": sid,
        "artifact_id": art_id,
        "role": role,
        "value_column": "nav",
        "currency": assumptions["currency"],
        "flow_treatment": "none",
        "basis": "net",
        "total_return": entry["total_return"],
        "initial_capital": assumptions["initial_capital"],
        "rebalance": assumptions["rebalance"],
        "cost_model": assumptions["cost_model"],
    }


def _calendar_block(model):
    cal = model.calendar
    out = {"kind": cal.kind}
    extra_files = {}
    if cal.kind == "weekdays":
        out["holidays"] = sorted(d.isoformat() for d in cal.holidays)
    elif cal.kind == "sessions_artifact":
        text = "date\n" + "".join(d.isoformat() + "\n" for d in cal.sessions)
        extra_files[CALENDAR_FILE] = text.encode("utf-8")
        out["artifact_id"] = "spa-calendar"
    if model.explained:
        out["explained_gaps"] = [
            {"date": d.isoformat(), "reason": RD.redact_user_text(r)}
            for d, r in sorted(model.explained.items())
        ]
    return out, extra_files


def _stress_windows(model):
    return [
        {
            "id": w["id"],
            "label": RD.redact_user_text(w["label"]),
            "start": w["start"].isoformat(),
            "end": w["end"].isoformat(),
        }
        for w in model.stress_windows
    ]


def _stress_provenance(model):
    """The analysis' predeclaration record for the stress windows, in the auditor's vocabulary."""
    entry = (model.provenance or {}).get("stress_windows") or {}
    fixed = bool(entry.get("fixed_before_outcomes"))
    note = entry.get("note")
    return {
        "fixed_before_testing": fixed,
        "note": RD.redact_user_text(note) if isinstance(note, str) else None,
    }


def _honesty_notes(sc, aligned_days, model=None):
    notes = []
    if (
        model is not None
        and model.stress_windows
        and not _stress_provenance(model)["fixed_before_testing"]
    ):
        notes.append("stress_windows_not_predeclared")
    if sc["diagnostic"]:
        notes.append("scenario_chosen_after_outcomes")
    if sc["kind"] == "grid_cell":
        notes.append("grid_cell_trial_history_needed")
    if aligned_days < MIN_ALIGNED_DAYS:
        notes.append("below_a5_minimum")
    return notes


def build_export(
    model, sims, scenario_id, *, audit_run_id=None, generated_at=None, redundancy_pairs=()
):
    """Return ``(files, summary)`` for one pair. ``files`` maps relative names to bytes."""
    if audit_run_id is not None and not RUN_ID_RE.fullmatch(audit_run_id):
        raise ExportError("run_id_invalid", "audit run id must match the auditor's run_id rule")
    base, sc = resolve_pair(model, scenario_id)
    check_date_range(model)
    check_nav(model, sims[base["id"]], "base")
    check_nav(model, sims[sc["id"]], "with_candidate")
    refuse, similar = similarity_findings(base, sc["candidate"], redundancy_pairs)
    if refuse:
        raise ExportError(
            "scenario_not_exportable",
            "the candidate's returns are identical to a held strategy: " + ", ".join(refuse),
        )
    base_a = scenario_assumptions(model, sims[base["id"]])
    with_a = scenario_assumptions(model, sims[sc["id"]])
    diffs = compare_assumptions(base_a, with_a)
    if diffs:
        raise ExportError("assumptions_mismatch", "the pair differs in: " + ", ".join(diffs))
    base_csv, with_csv = _nav_text(model, sims[base["id"]]), _nav_text(model, sims[sc["id"]])
    _check_own_csv(model, "base", base_csv)
    _check_own_csv(model, "with_candidate", with_csv)
    start, end = model.dates[0].isoformat(), model.dates[-1].isoformat()
    scope = {"period": {"start": start, "end": end}, "units": "decimal/" + model.currency}
    scope["cost_basis"] = "net"
    if audit_run_id is not None:
        scope["run_id"] = audit_run_id
    cand = next(e for e in model.strategy_entries if e["id"] == sc["candidate"])
    with_scope = dict(scope, strategy_version=cand["version"])
    calendar, extra = _calendar_block(model)
    files = {BASE_FILE: base_csv.encode("utf-8"), WITH_FILE: with_csv.encode("utf-8")}
    files.update(extra)
    artifacts = [
        _artifact("spa-base-nav", BASE_FILE, files[BASE_FILE], "series_csv", dict(scope)),
        _artifact("spa-with-candidate-nav", WITH_FILE, files[WITH_FILE], "series_csv", with_scope),
    ]
    if CALENDAR_FILE in files:
        artifacts.append(
            _artifact(
                "spa-calendar", CALENDAR_FILE, files[CALENDAR_FILE], "calendar_csv", dict(scope)
            )
        )
    series = [
        _series_entry(BASE_SERIES, "spa-base-nav", "base_portfolio", model, base_a),
        _series_entry(
            WITH_SERIES, "spa-with-candidate-nav", "portfolio_with_candidate", model, with_a
        ),
    ]
    aligned = len(model.dates) - 1
    fragment = {
        "artifacts": artifacts,
        "series": series,
        "calendar": calendar,
        "stress_windows": _stress_windows(model),
        "spa_export": {
            "schema": SCHEMA,
            "schema_version": SCHEMA_VERSION,
            "analysis_sha256": model.manifest_sha256,
            "scenario_ids": {"base_portfolio": base["id"], "portfolio_with_candidate": sc["id"]},
            "selection_status": sc["selection_status"],
            "class": sc["class"],
            "claim_period": {"start": start, "end": end},
            "as_of": model.as_of.isoformat(),
            "aligned_return_days": aligned,
            "auditor_a5_minimum": MIN_ALIGNED_DAYS,
            "meets_minimum": aligned >= MIN_ALIGNED_DAYS,
            "caveats": _honesty_notes(sc, aligned, model) + similar,
            "candidate": {
                "id": cand["id"],
                "name": RD.redact_user_text(cand["name"]),
                "version": cand["version"],
                "input_sha256": cand.get("sha256"),
            },
            "claim_provenance_hint": {"stress_windows": _stress_provenance(model)},
            "not_generated": ["claim", "candidate_strategy_series", "comparator_series"],
            "notice": NOTICE,
        },
    }
    if generated_at is not None:
        fragment["spa_export"]["generated_at"] = generated_at
    text = json.dumps(fragment, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    files["manifest_fragment.json"] = text.encode("utf-8")
    return files, fragment["spa_export"]
