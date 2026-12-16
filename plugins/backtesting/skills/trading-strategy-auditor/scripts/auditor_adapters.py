"""Upstream adapters (plan section 5). Stdlib only; nothing from an upstream file is executed.

Every adapter takes the strictly loaded object and returns ``(data, reason, extra)``:
``data`` is a dict of validated fields (None on rejection), ``reason`` is a quarantine reason
(None when accepted) and ``extra`` is a list of ``(code, floor, message)`` blockers that
ride with the result. Types are checked before allowlists, bool is never a number and an
unknown enum string is ``schema_invalid``. Only the fields named here are ever echoed.
"""

from __future__ import annotations

import hashlib
import json

from auditor_imports import enum, is_int, is_num
from auditor_io import HEX64_RE, JsonRejected, strict_loads_bytes
from auditor_series import parse_date

MAX_LIST = 200
BE_DECISIONS = frozenset(
    {
        "NOT_EVALUABLE",
        "REJECT",
        "RISK_LIMIT_EXCEEDED",
        "VALIDATION_REQUIRED",
        "DEPLOY",
        "REFINE",
        "ABANDON",
    }
)
BE_BLOCKING_DECISIONS = frozenset(
    {"NOT_EVALUABLE", "REJECT", "RISK_LIMIT_EXCEEDED", "VALIDATION_REQUIRED"}
)
BE_REASONS = frozenset(
    {
        "profit_factor_overflow",
        "small_sample",
        "negative_expectancy",
        "zero_expectancy",
        "excessive_drawdown",
        "risk_limit_exceeded",
        "no_slippage_test",
        "short_test_period",
        "too_good",
    }
)
BE_NOT_EVALUABLE_REASONS = frozenset({"small_sample", "profit_factor_overflow"})
BE_VERDICTS = frozenset({"Deploy", "Refine", "Abandon"})
SHARED_INPUT_KEYS = (
    "total_trades",
    "win_rate",
    "avg_win_pct",
    "avg_loss_pct",
    "max_drawdown_pct",
    "years_tested",
    "num_parameters",
    "slippage_tested",
)
INT_INPUTS = ("total_trades", "num_parameters")
PANEL_STATUSES = frozenset({"PASS", "WARN", "INSUFFICIENT_DATA"})
PANEL_VERSIONS = frozenset({"1.2.0"})
PANEL_FLAGS = frozenset({"look_ahead_unchecked", "survivorship_unchecked"})
SEVERITIES = frozenset({"blocking", "warning", "info"})
RESIDUAL_STATUSES = frozenset(
    {"RESIDUAL_EDGE", "BASELINE_EXPLAINED", "RESIDUAL_FRAGILE", "INSUFFICIENT_EVIDENCE"}
)
MODEL_STATUSES = frozenset({"RESIDUAL_EDGE", "BASELINE_EXPLAINED", "RESIDUAL_FRAGILE"})
ELIGIBILITY = frozenset({"ELIGIBLE", "REVIEW_REQUIRED"})
WARN_SEVERITIES = frozenset({"high", "medium", "low"})
EVIDENCE_STATUSES = frozenset({"ADEQUATE", "THIN"})
REVIEW_VERDICTS = frozenset({"PASS", "REVISE", "REJECT"})
EMPIRICAL_DECISIONS = frozenset(
    {
        "insufficient_data",
        "insufficient_events",
        "concentration",
        "no_predictive_edge",
        "factor_exposure",
        "cost_erosion",
        "outlier_driven",
        "design_blocked",
        "ready_for_backtest",
    }
)
PLAN_READINESS = frozenset({"provisional", "ready_for_implementation", "blocked"})
PLAN_EVIDENCE = frozenset(
    {"design_only", "exploratory", "development_oos", "untouched_oos", "paper_forward", "live"}
)
LABEL_CAP = 64


def load_json(raw):
    """Strictly load untrusted bytes. Returns (obj, reason)."""
    try:
        return strict_loads_bytes(raw), None
    except JsonRejected:
        return None, "parse_error"


def _num_ok(v, nonneg=False):
    return is_num(v) and (not nonneg or v >= 0)


def _str_items(v, allowed=None, cap=MAX_LIST):
    """A list of strings (optionally all inside an allowlist); None when invalid."""
    if not isinstance(v, list) or len(v) > cap:
        return None
    if not all(isinstance(x, str) for x in v):
        return None
    if allowed is not None and not all(x in allowed for x in v):
        return None
    return list(v)


# ---------------------------------------------------------------------------
# 5.1 backtest-expert assessment and 5.2 manifoldbt run
# ---------------------------------------------------------------------------


def _shared_inputs(inp):
    """The eight keys the producers share, typed; None when any is wrong."""
    if not isinstance(inp, dict):
        return None
    out = {}
    for key in SHARED_INPUT_KEYS:
        v = inp.get(key)
        if key == "slippage_tested":
            ok = isinstance(v, bool)
        elif key in INT_INPUTS:
            ok = is_int(v)
        else:
            ok = _num_ok(v)
        if not ok:
            return None
        out[key] = v
    return out


def adapt_backtest_expert(obj):
    if not isinstance(obj, dict):
        return None, "schema_invalid", []
    decision, reasons = obj.get("decision"), obj.get("blocking_reasons")
    if not enum(decision, BE_DECISIONS):
        return None, "schema_invalid", []
    items = _str_items(reasons, BE_REASONS, 20)
    if items is None:
        return None, "schema_invalid", []
    if (decision in BE_BLOCKING_DECISIONS) != bool(items):
        return None, "schema_invalid", []
    inputs = _shared_inputs(obj.get("inputs"))
    raw_inputs = obj.get("inputs")
    dd_cap = raw_inputs.get("max_acceptable_drawdown_pct") if isinstance(raw_inputs, dict) else None
    verdict = obj.get("verdict")
    flags = obj.get("red_flags", [])
    ok = (
        inputs is not None
        and _num_ok(dd_cap)
        and enum(verdict, BE_VERDICTS)
        and _num_ok(obj.get("quality_score"))
        and isinstance(flags, list)
        and len(flags) <= MAX_LIST
    )
    if not ok:
        return None, "schema_invalid", []
    return (
        {
            "decision": decision,
            "reasons": items,
            "verdict": verdict,
            "quality_score": float(obj["quality_score"]),
            "red_flag_count": len(flags),
            "inputs": inputs,
        },
        None,
        [],
    )


def adapt_manifoldbt(obj):
    if not isinstance(obj, dict):
        return None, "schema_invalid", []
    spec, ev = obj.get("spec"), obj.get("evaluation_inputs")
    delay = spec.get("signal_delay") if isinstance(spec, dict) else None
    inputs = _shared_inputs(ev)
    warnings = _str_items(ev.get("warnings", []), None, 20) if isinstance(ev, dict) else None
    if not is_int(delay) or inputs is None or warnings is None:
        return None, "schema_invalid", []
    return (
        {
            "signal_delay": delay,
            "inputs": inputs,
            "warnings": [w[:300] for w in warnings],
        },
        None,
        [],
    )


def inputs_agree(run_inputs, assessment_inputs):
    """Eight shared keys: ints and bools exactly, floats within 1e-9."""
    for key in SHARED_INPUT_KEYS:
        a, b = run_inputs[key], assessment_inputs[key]
        if isinstance(a, bool) or isinstance(b, bool) or key in INT_INPUTS:
            if a != b or isinstance(a, bool) != isinstance(b, bool):
                return False
        elif abs(float(a) - float(b)) > 1e-9:
            return False
    return True


# ---------------------------------------------------------------------------
# 5.3 research panel
# ---------------------------------------------------------------------------


def panel_check_hash(checker_version, gate_flags, input_hash, thresholds):
    """Recompute the producer's check hash (check_research_panel.compute_check_hash)."""
    payload = json.dumps(
        {
            "checker_version": checker_version,
            "gate_flags": gate_flags,
            "input_hash": input_hash,
            "report_schema": "research_panel_check",
            "report_schema_version": "1.0",
            "thresholds": {k: str(v) for k, v in thresholds.items()},
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def combined_input_hash(hashes):
    return hashlib.sha256("\n".join(sorted(hashes)).encode("ascii")).hexdigest()


def _hex(v):
    return isinstance(v, str) and bool(HEX64_RE.fullmatch(v))


def _panel_inputs(obj):
    inp = obj.get("inputs")
    if not isinstance(inp, dict):
        return None
    man = inp.get("manifest")
    files = inp.get("files")
    if not (isinstance(man, dict) and _hex(man.get("sha256")) and isinstance(files, dict)):
        return None
    if not _hex(inp.get("input_hash")) or len(files) > MAX_LIST:
        return None
    hashes = []
    for ent in files.values():
        sha = ent.get("sha256") if isinstance(ent, dict) else False
        if sha in (None, ""):
            continue
        if not _hex(sha):
            return None
        hashes.append(sha)
    return {"manifest_sha": man["sha256"], "file_shas": hashes, "input_hash": inp["input_hash"]}


def _finding(f):
    ok = (
        isinstance(f, dict)
        and isinstance(f.get("code"), str)
        and enum(f.get("severity"), SEVERITIES)
        and isinstance(f.get("message"), str)
        and is_int(f.get("count", 0))
    )
    if not ok:
        return None
    return {
        "code": f["code"][:LABEL_CAP],
        "severity": f["severity"],
        "message": f["message"][:300],
        "count": f.get("count", 0),
    }


def _skipped(s):
    ok = (
        isinstance(s, dict) and isinstance(s.get("check"), str) and isinstance(s.get("reason"), str)
    )
    return {"check": s["check"][:LABEL_CAP], "reason": s["reason"][:200]} if ok else None


def _panel_declarations(obj):
    decl = obj.get("declarations")
    period = decl.get("period") if isinstance(decl, dict) else None
    uni = decl.get("universe") if isinstance(decl, dict) else None
    start = parse_date(period.get("start")) if isinstance(period, dict) else None
    end = parse_date(period.get("end")) if isinstance(period, dict) else None
    name = uni.get("name") if isinstance(uni, dict) else None
    if start is None or end is None or not isinstance(name, str):
        return None
    return {"start": start, "end": end, "universe": name}


def _panel_lists(obj):
    sc, pv = obj.get("structural_checks"), obj.get("provider_verification")
    if not isinstance(sc, dict) or not isinstance(pv, dict):
        return None
    raw_f, raw_s = sc.get("findings", []), sc.get("checks_skipped", [])
    if not isinstance(raw_f, list) or not isinstance(raw_s, list):
        return None
    if len(raw_f) > MAX_LIST or len(raw_s) > MAX_LIST:
        return None
    findings = [_finding(f) for f in raw_f]
    skipped = [_skipped(s) for s in raw_s]
    not_checked = _str_items(pv.get("not_checked", []), None, 40)
    if None in findings or None in skipped or not_checked is None:
        return None
    if not isinstance(pv.get("performed"), bool):
        return None
    return {
        "findings": findings,
        "skipped": skipped,
        "not_checked": [x[:200] for x in not_checked],
        "performed": pv["performed"],
    }


def _panel_core(obj):
    """Header, enums and the self-consistency of the report; None on any failure."""
    if obj.get("schema") != "research_panel_check" or obj.get("schema_version") != "1.0":
        return None
    if not isinstance(obj.get("schema"), str) or not isinstance(obj.get("schema_version"), str):
        return None
    flags = _str_items(obj.get("gate_flags"), PANEL_FLAGS, 10)
    thresholds = obj.get("thresholds")
    reasons = _str_items(obj.get("blocking_reasons"), None, MAX_LIST)
    ok = (
        enum(obj.get("status"), PANEL_STATUSES)
        and enum(obj.get("checker_version"), PANEL_VERSIONS)
        and flags is not None
        and reasons is not None
        and isinstance(thresholds, dict)
        and len(thresholds) <= 100
        and _hex(obj.get("check_hash"))
    )
    if not ok:
        return None
    return {"flags": flags, "thresholds": thresholds, "reasons": reasons}


def parse_panel(obj):
    """Validate the report on its own. Identity and scope are decided by the caller."""
    if not isinstance(obj, dict):
        return None, "schema_invalid", []
    core, inputs = _panel_core(obj), _panel_inputs(obj)
    decl, lists = _panel_declarations(obj), _panel_lists(obj)
    if None in (core, inputs, decl, lists):
        return None, "schema_invalid", []
    expect = panel_check_hash(
        obj["checker_version"], core["flags"], inputs["input_hash"], core["thresholds"]
    )
    if expect != obj["check_hash"]:
        return None, "schema_invalid", []
    if combined_input_hash([inputs["manifest_sha"]] + inputs["file_shas"]) != inputs["input_hash"]:
        return None, "schema_invalid", []
    return (
        {
            "status": obj["status"],
            "check_hash": obj["check_hash"],
            "input_hash": inputs["input_hash"],
            "manifest_sha": inputs["manifest_sha"],
            "file_shas": inputs["file_shas"],
            "gate_flags": core["flags"],
            "blocking_reasons": [r[:300] for r in core["reasons"][:20]],
            "declarations": decl,
            **lists,
        },
        None,
        [],
    )


def panel_identity(data, expected, panel_file_shas):
    """('pinned' | 'files' | 'unpinned' | 'stale', note) per plan 5.3 rule 4."""
    pinned_check, pinned_input = expected.get("check_hash"), expected.get("input_hash")
    if pinned_check is not None and pinned_check != data["check_hash"]:
        return "stale", "expected check_hash differs"
    if pinned_input is not None and pinned_input != data["input_hash"]:
        return "stale", "expected input_hash differs"
    if pinned_check is not None or pinned_input is not None:
        return "pinned", ""
    needed = [data["manifest_sha"]] + data["file_shas"]
    if panel_file_shas and all(h in panel_file_shas for h in needed):
        return "files", ""
    return "unpinned", ""


def panel_scope_problem(data, claim):
    decl = data["declarations"]
    period = claim["period"]
    if not (decl["start"] <= period["start"] and decl["end"] >= period["end"]):
        return "period"
    if decl["universe"] != claim["universe"]["name"]:
        return "universe"
    return None


# ---------------------------------------------------------------------------
# 5.4 residual-edge report
# ---------------------------------------------------------------------------


def _residual_model(m):
    ok = (
        isinstance(m, dict)
        and isinstance(m.get("name"), str)
        and enum(m.get("diagnostic_status"), MODEL_STATUSES)
    )
    return {"name": m["name"][:LABEL_CAP], "status": m["diagnostic_status"]} if ok else None


def _regimes(raw):
    """regime_analysis: {column: [{label, observation_count, evidence_status}]}."""
    if not isinstance(raw, dict) or len(raw) > 40:
        return None
    out = []
    for col, rows in raw.items():
        if not isinstance(rows, list) or len(rows) > MAX_LIST:
            return None
        for r in rows:
            ok = (
                isinstance(r, dict)
                and isinstance(r.get("label"), str)
                and is_int(r.get("observation_count"))
                and enum(r.get("evidence_status"), EVIDENCE_STATUSES)
            )
            if not ok:
                return None
            out.append(
                {
                    "column": str(col)[:LABEL_CAP],
                    "label": r["label"][:LABEL_CAP],
                    "observations": r["observation_count"],
                    "evidence": r["evidence_status"],
                }
            )
    return out


def adapt_residual(obj):
    if not isinstance(obj, dict):
        return None, "schema_invalid", []
    data, verdict = obj.get("data"), obj.get("verdict")
    if not isinstance(data, dict) or not isinstance(verdict, dict):
        return None, "schema_invalid", []
    start, end = parse_date(data.get("start_date")), parse_date(data.get("end_date"))
    models_raw, warns = obj.get("models", []), obj.get("warnings", [])
    ok = (
        obj.get("schema_version") == "1.0"
        and obj.get("analysis_type") == "returns_based_residual_edge"
        and start is not None
        and end is not None
        and is_int(data.get("observation_count"))
        and enum(verdict.get("status"), RESIDUAL_STATUSES)
        and enum(verdict.get("decision_eligibility"), ELIGIBILITY)
        and verdict.get("trade_authorization") == "NOT_AUTHORIZED"
        and isinstance(models_raw, list)
        and isinstance(warns, list)
        and len(models_raw) <= MAX_LIST
        and len(warns) <= MAX_LIST
    )
    models = [_residual_model(m) for m in models_raw] if ok else [None]
    regimes = _regimes(obj.get("regime_analysis", {})) if ok else None
    wok = ok and all(
        isinstance(w, dict)
        and isinstance(w.get("id"), str)
        and enum(w.get("severity"), WARN_SEVERITIES)
        for w in warns
    )
    if not ok or None in models or regimes is None or not wok:
        return None, "schema_invalid", []
    reasons = verdict.get("reasons", [])
    return (
        {
            "status": verdict["status"],
            "eligibility": verdict["decision_eligibility"],
            "start": start,
            "end": end,
            "observations": data["observation_count"],
            "models": models,
            "regimes": regimes,
            "reasons": [r[:300] for r in reasons[:10] if isinstance(r, str)]
            if isinstance(reasons, list)
            else [],
            "warning_ids": [w["id"][:LABEL_CAP] for w in warns[:20]],
        },
        None,
        [],
    )


def residual_binding_problem(data, dates):
    """Return-date binding: start, end and count must equal the kept strategy returns."""
    if not dates:
        return "no kept returns"
    if data["start"] != dates[0] or data["end"] != dates[-1] or data["observations"] != len(dates):
        return "return dates or observation count differ from the verified strategy series"
    return None


# ---------------------------------------------------------------------------
# 5.5 edge-strategy-reviewer
# ---------------------------------------------------------------------------


def looks_like_yaml(raw):
    """True when the first non-space character is not an opening brace or bracket."""
    text = raw.lstrip(b" \t\r\n\xef\xbb\xbf")
    return bool(text) and text[:1] not in (b"{", b"[")


def _review(r):
    emp = r.get("empirical_review") if isinstance(r, dict) else None
    ok = (
        isinstance(r, dict)
        and isinstance(r.get("draft_id"), str)
        and enum(r.get("verdict"), REVIEW_VERDICTS)
    )
    if not ok:
        return None
    out = {
        "draft_id": r["draft_id"],
        "verdict": r["verdict"],
        "decision": None,
        "draft_sha256": None,
    }
    if emp is not None:
        if not (
            isinstance(emp, dict)
            and enum(emp.get("decision"), EMPIRICAL_DECISIONS)
            and _hex(emp.get("draft_sha256"))
        ):
            return None
        out["decision"], out["draft_sha256"] = emp["decision"], emp["draft_sha256"]
    return out


def adapt_edge_review(obj, expected, draft_sha):
    """Pick the review for ``expected.draft_id`` (or the only review) and bind its draft."""
    if not isinstance(obj, dict) or not isinstance(obj.get("reviews"), list):
        return None, "schema_invalid", []
    raw = obj["reviews"]
    if len(raw) > MAX_LIST:
        return None, "schema_invalid", []
    reviews = [_review(r) for r in raw]
    if None in reviews:
        return None, "schema_invalid", []
    want = expected.get("draft_id")
    if want is None and len(reviews) != 1:
        return None, "binding_mismatch", []
    picked = [r for r in reviews if want is None or r["draft_id"] == want]
    if len(picked) != 1:
        return None, "binding_mismatch", []
    rev = picked[0]
    if draft_sha is not None and rev["draft_sha256"] != draft_sha:
        return None, "binding_mismatch", []
    return {"verdict": rev["verdict"], "decision": rev["decision"]}, None, []


# ---------------------------------------------------------------------------
# 5.6 quant-method-selector plan
# ---------------------------------------------------------------------------


def adapt_quant_plan(obj):
    if not isinstance(obj, dict):
        return None, "schema_invalid", []
    sc = obj.get("search_control")
    ok = (
        obj.get("schema_version") == "quant-research-plan/v1"
        and enum(obj.get("readiness"), PLAN_READINESS)
        and enum(obj.get("evidence_status"), PLAN_EVIDENCE)
        and isinstance(sc, dict)
        and isinstance(sc.get("history_completeness", "unknown"), str)
    )
    if not ok:
        return None, "schema_invalid", []
    prior = sc.get("prior_trials")
    return (
        {
            "readiness": obj["readiness"],
            "evidence_status": obj["evidence_status"],
            "history_complete": sc.get("history_completeness", "unknown") == "complete",
            "prior_trials": prior if is_int(prior) else None,
        },
        None,
        [],
    )
