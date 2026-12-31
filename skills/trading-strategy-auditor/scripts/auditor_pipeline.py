"""Audit pipeline: read artifacts, run checks, decide, build the report dict."""

from __future__ import annotations

import os
from datetime import date

import auditor_checks as ch
import auditor_checks_more as ch2
import auditor_disposition as disp
import auditor_evidence as ev
import auditor_import_step as step
import auditor_series as sres
from auditor_ctx import Ctx, SeriesRes
from auditor_io import (
    JsonRejected,
    ReadBudget,
    load_manifest_file,
    safe_read,
    sha256_hex,
    strict_loads_bytes,
)
from auditor_manifest import loosened_tolerances, validate_manifest
from auditor_objectives import compare_objectives
from auditor_probe import (
    blocker_record,
    build_check,
    make_probe,
    not_applicable_check,
    public_probe,
)

AUDITOR_VERSION = "1.0.0"
REPORT_SCHEMA = "trading_strategy_audit_report"
REPORT_VERSION = "1.0"

CHECK_TITLES = {
    "A1": "Does it reproduce?",
    "A2": "Was the decision possible then?",
    "A3": "Was the universe knowable?",
    "A4": "Could orders have filled?",
    "A5": "How uncertain is the benefit?",
    "A6": "How much was searched?",
    "A7": "Does it survive small changes?",
    "A8": "What explains the gain?",
    "A9": "When does it work?",
    "A10": "Does it improve the portfolio?",
}
READ_ROLES = ("series_csv", "calendar_csv", "fills_csv", "episodes_csv", "distributions_csv")
UNPROCESSED_REASON = {
    "upstream_report": "no upstream_evidence entry names this artifact; hash-checked only",
}
DEFAULT_UNPROCESSED = "hash-checked only; content not read by this version"
MAX_UPSTREAM_REASONS = 20


def _scope_mismatches(claim, scope):
    """Names of stated scope keys that do not match the claim."""
    bad = []
    s = claim["strategy"]
    expect = {
        "strategy_version": s["version"],
        "ticket_id": claim["ticket_id"],
        "universe": claim["universe"]["name"],
        "units": f"{claim['units']['return_unit']}/{claim['units']['currency']}",
        "cost_basis": claim["costs"]["basis"],
        "benchmark": claim["benchmark"],
    }
    for key, want in expect.items():
        if key in scope and scope[key] != want:
            bad.append(key)
    if "period" in scope:
        p, cp = scope["period"], claim["period"]
        if not (p["start"] <= cp["start"] and p["end"] >= cp["end"]):
            bad.append("period")
    return bad


def _upstream_reasons(data):
    """Reason strings from a quarantined upstream JSON file, untrusted and capped."""
    try:
        obj = strict_loads_bytes(data)
    except JsonRejected:
        return None
    if not isinstance(obj, dict):
        return None
    found = []
    for src in (
        obj.get("blocking_reasons"),
        (obj.get("verdict") or {}).get("reasons") if isinstance(obj.get("verdict"), dict) else None,
    ):
        if isinstance(src, list):
            found.extend(x for x in src if isinstance(x, str))
    if not found:
        return None
    return {
        "label": "from quarantined artifact, not trusted",
        "items": [x[:500] for x in found[:MAX_UPSTREAM_REASONS]],
        "omitted": max(0, len(found) - MAX_UPSTREAM_REASONS),
    }


def _quarantine(res, reason):
    res["status"] = "quarantined"
    if reason not in res["reasons"]:
        res["reasons"].append(reason)


def _display_path(path):
    """A rejected path is shown by its last component only (no directories or home names)."""
    if not isinstance(path, str):
        return ""
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1][:64]


INVALID_PATH_LABEL = "[invalid path]"


def _read_artifact(art, claim, run_id, base_dir, budget):
    res = {
        "id": art["id"],
        "role": art["role"],
        "producer": art["producer"],
        "producer_version": art["producer_version"],
        "path": art["path"],
        "sha256_declared": art["sha256"],
        "sha256_actual": None,
        "status": "hash_checked_unprocessed",
        "reasons": [],
        "scope": art.get("scope") or {},
        "scope_mismatch_keys": [],
        "data": b"",
    }
    if art.get("invalid"):
        _quarantine(res, "manifest_invalid")
        res["path"] = _display_path(art["path"])
        return res
    reason, data = safe_read(base_dir, art["path"], budget)
    if reason is not None:
        _quarantine(res, reason)
        if reason == "path_invalid":
            res["path"] = INVALID_PATH_LABEL
        elif reason in ("symlink_rejected", "not_regular_file", "unreadable"):
            res["path"] = _display_path(art["path"])
        return res
    res["data"] = data
    res["sha256_actual"] = sha256_hex(data)
    if res["sha256_actual"] != art["sha256"]:
        _quarantine(res, "sha256_mismatch")
    bad = _scope_mismatches(claim, res["scope"]) if claim is not None else []
    if "run_id" in res["scope"] and res["scope"]["run_id"] != run_id:
        bad.append("run_id")
    if bad:
        res["scope_mismatch_keys"] = sorted(bad)
        _quarantine(res, "scope_mismatch")
    return res


def _used_ids(m):
    used = {s["artifact_id"] for s in m["series"]}
    cal = m["calendar"]
    if cal and cal["artifact_id"]:
        used.add(cal["artifact_id"])
    for key in ("fills", "episodes", "distributions"):
        if m[key]:
            used.add(m[key])
    return used


def _process_artifacts(ctx, base_dir):
    m = ctx.m
    budget = ReadBudget()
    used = _used_ids(m)
    for art in m["artifacts"]:
        res = _read_artifact(art, ctx.claim if ctx.valid else None, m["run_id"], base_dir, budget)
        ctx.artifacts[art["id"]] = res
        if res["status"] == "quarantined":
            continue
        if art["role"] in READ_ROLES and art["id"] in used:
            res["status"] = "verified"
        else:
            res["status"] = "hash_checked_unprocessed"
            res["reasons"] = [UNPROCESSED_REASON.get(art["role"], DEFAULT_UNPROCESSED)]


def _echo_upstream_reasons(ctx):
    """Reasons from a quarantined upstream file, echoed as untrusted text."""
    named = step.upstream_ids(ctx)
    for art in ctx.m["artifacts"]:
        res = ctx.artifacts.get(art["id"])
        if res is None or res["status"] != "quarantined" or not res["data"]:
            continue
        if art["role"] == "upstream_report" or art["id"] in named:
            echo = _upstream_reasons(res["data"])
            if echo:
                res["unverified_upstream_reasons"] = echo


def _setup_calendar(ctx):
    cal = ctx.m["calendar"]
    if cal is None:
        return
    ctx.explained = {g["date"] for g in cal["explained_gaps"]}
    if cal["kind"] != "sessions_artifact":
        ctx.cal = sres.Calendar(cal["kind"], cal["holidays"])
        ctx.cal_state = "ok"
        return
    ctx.cal_state = "unusable"
    res = ctx.artifacts.get(cal["artifact_id"])
    if res is None or res["status"] == "quarantined":
        return
    dates, err = sres.parse_calendar_csv(res["data"])
    if err:
        _quarantine(res, "schema_invalid")
        return
    ctx.cal = sres.Calendar("sessions_artifact", sessions=dates)
    period = (res.get("scope") or {}).get("period")
    ctx.cal.scope_end = period["end"] if period else None
    ctx.cal_state = "ok"


def _unavailable(reason):
    return [
        {"id": pid, "status": "NOT_TESTED", "reason": reason, "observed": None}
        for pid in sres.SERIES_PROBES
    ]


def _process_one_series(ctx, meta):
    res = ctx.artifacts.get(meta["artifact_id"])
    sr = SeriesRes(meta, res)
    if res is None or res["status"] == "quarantined":
        sr.probes = _unavailable("series artifact quarantined or missing")
        return sr
    data = sres.parse_series_csv(res["data"])
    sr.data = data
    if data.structure_error:
        _quarantine(res, data.structure_error[0])
    probes, rows = sres.validate_series(meta, data, ctx.cal, ctx.claim, ctx.explained)
    sr.probes, sr.rows = probes, rows
    if rows is not None:
        _build_window(ctx, sr)
    return sr


def _build_window(ctx, sr):
    period = ctx.claim["period"]
    try:
        points = sres.build_points(sr.meta, sr.rows)
    except (OverflowError, ZeroDivisionError):
        points = None
    if points is None or not sres.points_finite(points):
        _fail_finite(sr)
        return
    cutoff = _cutoff_end(ctx)
    sr.window = sres.truncate(points, period["start"], cutoff)
    if sr.window is not None:
        sr.window["rows_after_as_of"] = len(
            [1 for d, _v, _t in sr.rows if cutoff < d <= period["end"]]
        )
        by_date = {d: tv for d, _v, tv in sr.rows}
        sr.window["turnover"] = [by_date.get(d) for d in sr.window["dates"]]
    cov = sres.coverage_probe(
        sr.window, ctx.cal, period["end"], period["start"], as_of=ctx.m["as_of"]
    )
    sr.probes = [cov if p["id"] == "coverage" else p for p in sr.probes]
    ready = sr.window is not None and sr.window["dates"] and not sr.own_failures and sr.covered
    if ready:
        try:
            sr.metrics = sres.compute_metrics(sr.window, ctx.P)
        except (OverflowError, ZeroDivisionError):
            sr.metrics = None
        if (
            sr.metrics is None
            or sr.metrics["total_return"] is None
            or sr.metrics["max_drawdown"] is None
        ):
            _fail_finite(sr)
            sr.metrics = None


def _cutoff_end(ctx):
    """Last date any evidence may use: the claim period end, or the as_of cut-off if earlier."""
    return ctx.cutoff_end


def _as_of_blockers(ctx):
    as_of = ctx.m["as_of"]
    if as_of is None or as_of >= ctx.claim["period"]["end"]:
        return []
    return [
        {
            "code": "as_of_before_period_end",
            "check_id": None,
            "probe_id": None,
            "floor": "INSUFFICIENT_EVIDENCE",
            "message": "the evidence cut-off (as_of) is before the claim period end; "
            "rows after as_of are excluded and the claim period cannot be covered",
            "artifact_id": None,
            "affected": ["as_of", "claim.period.end"],
        }
    ]


def _fail_finite(sr):
    sr.probes = [
        {
            "id": "finite",
            "status": "FAIL",
            "reason": "computed NAV, return or metric is not finite (values out of range)",
            "observed": None,
        }
        if p["id"] == "finite"
        else p
        for p in sr.probes
    ]


def _process_series(ctx):
    for meta in ctx.m["series"]:
        sr = _process_one_series(ctx, meta)
        ctx.series[meta["id"]] = sr
    strat_v = [s for s in ctx.series.values() if s.meta["role"] == "strategy"]
    ctx.strategy = strat_v[0] if strat_v else None
    cid = ctx.claim["comparator_series_id"]
    ctx.comparator = ctx.series.get(cid) if cid else None


def _pair_entries(ctx):
    """Compute alignment for strategy vs others and base vs with-candidate."""
    entries = []
    combos = []
    if ctx.strategy:
        combos += [(ctx.strategy, s) for s in ctx.series.values() if s is not ctx.strategy]
    base, with_c = ch2.portfolio_pair(ctx)
    if base and with_c:
        combos.append((base, with_c))
    seen = set()
    for a, b in combos:
        key = (a.id, b.id)
        if key in seen:
            continue
        seen.add(key)
        if a.window is not None and b.window is not None and a.usable and b.usable:
            ok, diffs = sres.alignment(a.window, b.window)
            ctx.pairs[key] = (ok, diffs)
            probe = {
                "id": "alignment",
                "status": "PASS" if ok else "FAIL",
                "reason": "" if ok else "return dates differ",
                "observed": None if ok else diffs,
            }
        else:
            probe = {
                "id": "alignment",
                "status": "NOT_TESTED",
                "reason": "a series is not usable",
                "observed": None,
            }
        entries.append({"pair": [a.id, b.id], "probes": [probe]})
    return entries


def _process_evidence_csv(ctx):
    for key, parser, attr in (
        ("fills", ev.parse_fills, "fills"),
        ("episodes", ev.parse_episodes, "episodes"),
        ("distributions", ev.parse_distributions, "distributions"),
    ):
        aid = ctx.m[key]
        res = ctx.artifacts.get(aid) if aid else None
        if res is None or res["status"] == "quarantined":
            continue
        value, err = parser(res["data"])
        if err:
            _quarantine(res, "schema_invalid")
            continue
        _keep_in_window(ctx, key, attr, value)


def _keep_in_window(ctx, key, attr, value):
    """Use only observations inside the claim period and on or before the as_of cut-off."""
    start, end = ctx.claim["period"]["start"], _cutoff_end(ctx)
    if key == "fills":
        ctx.fills_all = value
        kept = [f for f in value if start <= f.date <= end]
        ctx.fills_excluded = len(value) - len(kept)
        ctx.fills = kept
        return
    if key == "episodes":
        kept = [(a, b) for a, b in value if start <= a and b <= end]
    else:
        kept = [(d, v) for d, v in value if start <= d <= end]
    ctx.rows_excluded[key] = len(value) - len(kept)
    setattr(ctx, attr, kept)


def _full_gaps(ctx):
    """What is still missing for a Full Audit; empty when the plan's conditions hold."""
    full = ctx.m["full_audit_evidence"]
    if not full:
        return ["no full_audit_evidence block is declared"]

    def ok(art_id):
        res = ctx.artifacts.get(art_id) if art_id else None
        return res is not None and res["status"] != "quarantined"

    gaps = []
    for key, label in (
        ("frozen_rules_artifact", "a verified frozen rules artifact"),
        ("environment_artifact", "a verified environment record"),
    ):
        if not ok(full[key]):
            gaps.append(label)
    if not (ok(full["code_artifact"]) or full["code_ref"]):
        gaps.append("a verified code artifact or a code_ref")
    if not any(ok(a) for a in full["data_artifacts"]):
        gaps.append("at least one verified data artifact")
    if not full["seeds"]:
        gaps.append("at least one seed")
    if not any(
        r["id"] in full["replay"] and r["recomputed"] is not None for r in ctx.imports.replay
    ):
        gaps.append("a verified replay with a recomputed divergence")
    if not any(r["id"] in full["perturbation"] for r in ctx.imports.perturbation):
        gaps.append("a verified perturbation evidence file")
    return gaps


def _mode(ctx):
    if ctx.requested_mode == "quick_review":
        return "quick_review"
    s = ctx.strategy
    if s is None or not s.usable:
        return "quick_review"
    if ctx.requested_mode == "full_audit" and not _full_gaps(ctx):
        return "full_audit"
    return "standard_audit"


def _evaluate_checks(ctx):
    """Run A1-A10. Returns (checks, blockers, missing)."""
    na = {"A3": ch.a3_not_applicable(ctx), "A10": ch2.a10_not_applicable(ctx)}
    funcs = {
        "A1": ch.check_a1,
        "A2": ch.check_a2,
        "A3": ch.check_a3,
        "A4": ch.check_a4,
        "A5": ch.check_a5,
        "A6": ch2.check_a6,
        "A7": ch2.check_a7,
        "A8": ch2.check_a8,
        "A9": ch2.check_a9,
        "A10": ch2.check_a10,
    }
    checks, blockers, missing = [], [], []
    for cid, fn in funcs.items():
        if na.get(cid):
            record = not_applicable_check(cid, CHECK_TITLES[cid], na[cid])
            if cid == "A3":
                probe = ch.dividend_probe(ctx)
                record["probes"] = [public_probe(probe)]
                blockers.extend(blocker_record(b, cid, probe["id"]) for b in probe["_blockers"])
            checks.append(record)
            continue
        probes = fn(ctx)
        record, bl, ms = build_check(cid, CHECK_TITLES[cid], probes, artifact_refs=_refs(ctx, cid))
        checks.append(record)
        blockers.extend(bl)
        missing.extend(ms)
    return checks, blockers, missing


def _refs(ctx, cid):
    ids = []
    if cid in ("A1", "A4", "A5", "A9", "A10") and ctx.strategy:
        ids.append(ctx.strategy.meta["artifact_id"])
    if cid == "A4" and ctx.m["fills"]:
        ids.append(ctx.m["fills"])
    out = []
    for aid in sorted(set(ids)):
        res = ctx.artifacts.get(aid)
        if res and res["sha256_actual"]:
            out.append({"artifact_id": aid, "sha256": res["sha256_actual"]})
    return out


def _invalid_checks(ctx):
    checks, blockers = [], []
    for cid, title in CHECK_TITLES.items():
        probe = make_probe(
            "manifest_valid",
            "testability",
            "NOT_TESTED",
            reason="manifest has validation errors; checks were not evaluated",
            blockers=None,
        )
        record, _, _ = build_check(cid, title, [probe])
        checks.append(record)
    for err in ctx.m["errors"]:
        blockers.append(
            {
                "code": "manifest_invalid",
                "check_id": None,
                "probe_id": None,
                "floor": "INSUFFICIENT_EVIDENCE",
                "message": err["message"],
                "artifact_id": None,
                "affected": [err["path"]],
            }
        )
    return checks, blockers


def _artifact_blockers(ctx):
    out = []
    for res in ctx.artifacts.values():
        if res["status"] != "quarantined":
            continue
        for reason in res["reasons"]:
            out.append(
                {
                    "code": f"artifact_quarantined:{reason}",
                    "check_id": None,
                    "probe_id": None,
                    "floor": "INSUFFICIENT_EVIDENCE",
                    "message": f"artifact {res['id']} quarantined ({reason}); fix or remove it from the manifest",
                    "artifact_id": res["id"],
                    "affected": [],
                }
            )
    return out


def _series_blockers(ctx):
    """Own-probe failures of non-strategy series and misaligned non-comparator pairs."""
    out = []
    needed = {s.id for s in (ctx.comparator,) if s}
    for s in ctx.series.values():
        if s is ctx.strategy:
            continue
        floor = (
            "INSUFFICIENT_EVIDENCE"
            if (s.id in needed or s.meta["role"] in ("base_portfolio", "portfolio_with_candidate"))
            else "HOLD"
        )
        for pid in s.own_failures:
            out.append(
                {
                    "code": f"series_probe_failed:{pid}",
                    "check_id": None,
                    "probe_id": None,
                    "floor": floor,
                    "message": f"series {s.id} failed validation probe {pid}",
                    "artifact_id": s.meta["artifact_id"],
                    "affected": [],
                }
            )
    return out


RISK_LIMIT_TOLERANCE = 1e-12  # absolute; equal to the limit up to float error is not a breach


def _stop_rules(ctx):
    claim = ctx.claim
    prov = claim["provenance"]

    def fixed(key):
        return bool(prov.get(key, {}).get("fixed_before_testing"))

    out = []
    for rule in claim["decision_criteria"]["stop_rules"]:
        kind = rule["kind"]
        if kind == "risk_limit_breached":
            limit = claim["risk_limits"]["max_drawdown"]
            s = ctx.strategy
            met = bool(
                s
                and s.usable
                and limit is not None
                and s.metrics["max_drawdown"] > limit + RISK_LIMIT_TOLERANCE
            )
            pre = fixed("stop_rules") and fixed("risk_limits")
            note = (
                f"breached only when the max drawdown exceeds the limit by more than {RISK_LIMIT_TOLERANCE}"
                if limit is not None
                else "no risk_limits.max_drawdown declared"
            )
        else:
            met = ctx.improvement_ruled_out
            pre = (
                fixed("stop_rules")
                and fixed("primary_metric")
                and fixed("min_worthwhile_improvement")
                and fixed("comparator_series_id")
            )
            note = (
                "the paired interval upper bound is below the minimum for every block length"
                if met
                else ""
            )
        out.append({"kind": kind, "met": met, "predeclared": pre, "note": note})
    return out


def _criteria_retrospective(ctx):
    prov = ctx.claim["provenance"]
    out = []
    for key in ("primary_metric", "min_worthwhile_improvement", "comparator_series_id"):
        if not prov.get(key, {}).get("fixed_before_testing"):
            out.append(key)
    if loosened_tolerances(ctx.tol) and not prov.get("tolerances", {}).get("fixed_before_testing"):
        out.append("tolerances")
    return out


def _label(ctx, key):
    ent = ctx.claim["provenance"].get(key)
    if not ent or not ent["fixed_before_testing"]:
        return "retrospective"
    src = ctx.artifacts.get(ent["source_artifact"]) if ent["source_artifact"] else None
    if src is not None and src["status"] != "quarantined":
        return "predeclared (artifact-hashed, timing not verified)"
    return "predeclared (declared only)"


def _iso(obj):
    """Convert dates and tuples to JSON-friendly values."""
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _iso(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_iso(v) for v in obj]
    return obj


def _claims_echo(ctx):
    claim = ctx.claim
    if not ctx.valid or claim is None:
        return {"valid": False}
    keys = (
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
    )
    out = {k: _iso(claim[k]) for k in keys}
    out["reported_metrics"] = [
        dict(rm, evidence_origin="reported") for rm in claim["reported_metrics"]
    ]
    names = list(claim["provenance"].keys())
    for k in (
        "primary_metric",
        "min_worthwhile_improvement",
        "comparator_series_id",
        "risk_limits",
        "stop_rules",
        "stress_windows",
        "accepted_gate_flags",
    ):
        if k not in names:
            names.append(k)
    if loosened_tolerances(ctx.tol) and "tolerances" not in names:
        names.append("tolerances")
    out["provenance"] = {k: dict(v) for k, v in sorted(claim["provenance"].items())}
    out["provenance_labels"] = {k: _label(ctx, k) for k in sorted(names)}
    out["valid"] = True
    return out


def _artifact_report(ctx):
    rows = []
    for res in ctx.artifacts.values():
        row = {
            k: res[k]
            for k in (
                "id",
                "role",
                "producer",
                "producer_version",
                "path",
                "sha256_declared",
                "sha256_actual",
                "status",
                "reasons",
            )
        }
        if res.get("hint"):
            row["hint"] = res["hint"]
        if res["scope_mismatch_keys"]:
            row["scope_mismatch_keys"] = res["scope_mismatch_keys"]
        if "unverified_upstream_reasons" in res:
            row["unverified_upstream_reasons"] = res["unverified_upstream_reasons"]
        rows.append(row)
    return rows


def _safe_column_names(names):
    return [
        n if n.isidentifier() and len(n) <= 64 else "[unnamed column]" for n in names[:MAX_NAMES]
    ]


MAX_NAMES = 20


def _series_report(ctx, pair_entries):
    out = []
    for s in ctx.series.values():
        entry = {
            "series": s.id,
            "role": s.meta["role"],
            "artifact_id": s.meta["artifact_id"],
            "probes": s.probes,
            "metrics": s.metrics,
            "ignored_columns": _safe_column_names(s.data.extra_columns) if s.data else [],
            "notes": [],
        }
        gaps = [p for p in s.probes if p["id"] == "gaps" and p["status"] == "PASS" and p["reason"]]
        if gaps:
            entry["notes"].append(gaps[0]["reason"])
        out.append(entry)
    return out + pair_entries


def run_audit(manifest_path, generated_at=None):
    """Run the full audit and return the report dict (before redaction)."""
    obj, raw = load_manifest_file(manifest_path)
    m = validate_manifest(obj)
    base_dir = os.path.dirname(os.path.abspath(manifest_path))
    ctx = Ctx(m)
    _process_artifacts(ctx, base_dir)
    pair_entries = []
    if ctx.valid:
        _setup_calendar(ctx)
        _process_series(ctx)
        _process_evidence_csv(ctx)
        pair_entries = _pair_entries(ctx)
        step.process_imports(ctx)
    _echo_upstream_reasons(ctx)
    ctx.achieved_mode = _mode(ctx) if ctx.valid else "quick_review"
    return _assemble(ctx, raw, manifest_path, pair_entries, generated_at)


def _assemble(ctx, raw, manifest_path, pair_entries, generated_at):
    m = ctx.m
    if ctx.valid:
        checks, blockers, missing = _evaluate_checks(ctx)
        blockers += _series_blockers(ctx)
        blockers += _as_of_blockers(ctx)
        stops = _stop_rules(ctx)
        rule_frozen = ctx.claim["rule_frozen"]
        retro = _criteria_retrospective(ctx)
    else:
        checks, blockers = _invalid_checks(ctx)
        missing, stops, retro = [], [], []
        rule_frozen = bool(ctx.claim and ctx.claim.get("rule_frozen"))
    blockers += _artifact_blockers(ctx)
    dctx = {
        "achieved_mode": ctx.achieved_mode,
        "rule_frozen": rule_frozen,
        "criteria_retrospective": retro,
        "stop_rules": stops,
        "stopping_guidance": ctx.stopping_guidance,
    }
    blockers += disp.global_blockers(dctx)
    disposition, blockers = disp.decide(blockers, checks, dctx)
    blockers = disp.sort_blockers(blockers)
    missing = sorted(missing, key=lambda x: (x["check_id"], x["probe_id"]))
    report = {
        "schema": REPORT_SCHEMA,
        "schema_version": REPORT_VERSION,
        "run_id": m["run_id"],
        "requested_mode": m["requested_mode"],
        "achieved_mode": ctx.achieved_mode,
        "mode_notes": _mode_notes(ctx),
        "claims": _claims_echo(ctx),
        "checks": checks,
        "disposition": disposition,
        "blocking_reasons": blockers,
        "next_actions": disp.build_next_actions(disposition, blockers, missing, dctx),
        "generated_by": _generated_by(generated_at),
        "manifest": {"name": os.path.basename(manifest_path), "sha256": sha256_hex(raw)},
        "manifest_errors": m["errors"],
        "manifest_unknown_fields": m["unknown_fields"],
        "artifacts": _artifact_report(ctx),
        "series_validation": _series_report(ctx, pair_entries),
        "stop_rules": stops,
        "missing_evidence": missing,
        "stopping_guidance": ctx.stopping_guidance,
        "redactions": 0,
        "trade_authorization": "NOT_AUTHORIZED",
    }
    comparison = _objective_report(m)
    if comparison is not None:
        report["objective_comparison"] = comparison
    return report


def _objective_report(m):
    """Attach the optional table only. It never changes checks or disposition."""
    declared = m.get("objective_comparison")
    if not declared:
        return None
    return compare_objectives(declared, declared.get("scenarios") or [], audit_as_of=m.get("as_of"))


def _generated_by(generated_at):
    out = {"tool": "audit.py", "auditor_version": AUDITOR_VERSION}
    if generated_at:
        out["generated_at"] = generated_at
    return out


def _mode_notes(ctx):
    notes = []
    if ctx.requested_mode == "full_audit" and ctx.valid and ctx.achieved_mode == "standard_audit":
        notes.append(
            "full audit was requested but not reached; missing: " + "; ".join(_full_gaps(ctx))
        )
    if ctx.achieved_mode == "quick_review" and ctx.requested_mode != "quick_review":
        notes.append("the strategy series is not verified, so the requested mode was not reached")
    return notes
