"""Event envelope and per-type payload validation (no journal state needed here).

Every failure raises ``Rejected`` (CLI exit code 2). Messages carry a field path and a
rule code, never raw input content.
"""

from __future__ import annotations

import re

from journal_io import (
    MAX_INT,
    Rejected,
    canonical_bytes,
    json_depth,
    recorded_not_before,
    sha256_hex,
    valid_date,
    valid_datetime,
    valid_when,
)
from journal_redact import has_sensitive

SCHEMA = "strategy_research_journal_event"
SCHEMA_VERSION = "1.0"

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
TICKET_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
VERSION_RE = re.compile(r"^\S{1,128}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")

MAX_LINE_BYTES = 256 * 1024
MAX_LOG_BYTES = 64 * 1024 * 1024
MAX_LOG_EVENTS = 200_000
MAX_BATCH = 12_000
MAX_TEXT = 1000
MAX_NOTE = 2000
MAX_PARAMS_BYTES = 16 * 1024
MAX_DEPTH = 8
MAX_SEED = 2**64 - 1

WRITER_FIELDS = ("seq", "batch", "recorded_at", "capture", "prev_line_sha256", "line_sha256")
INPUT_KEYS = frozenset(
    {
        "schema",
        "schema_version",
        "event_id",
        "type",
        "occurred_at",
        "actor",
        "source",
        "supersedes",
        "correction_reason",
        "payload",
        "content_sha256",
    }
    | set(WRITER_FIELDS)
)

ACTOR_KINDS = ("human", "ai_assistant", "automation", "unknown")
SOURCE_KINDS = ("manual_entry", "backtester_output", "plan_import", "journal_import")
CAPTURES = ("contemporaneous", "retrospective_import")
ROLES = ("holdout", "validation")
ORIGINS = ("grid_cell", "manual", "ai_assistant", "optimizer", "portfolio_weight_search")
VARIATION_KINDS = (
    "parameter",
    "seed_robustness",
    "seed_selection",
    "dataset_change",
    "rule_change",
    "period_change",
    "portfolio_weight",
)
RUN_STATUSES = ("scored", "failed_pre_score", "invalid_after_score")
SHARPE_UNITS = ("per_period", "annualized")
FP_KINDS = ("git_commit", "sha256", "panel_input_hash", "label")
PURPOSES = ("final_evaluation", "redesign", "diagnostic", "unknown")
SCOPES = ("variant", "hypothesis", "family")
CATEGORIES = (
    "invalid_data",
    "inconclusive",
    "no_benefit",
    "costs",
    "risk",
    "redundancy",
    "operational",
    "legacy_unrecorded",
)
COMPLETENESS = ("complete", "partial", "unknown")
DIRECTIONS = ("higher_is_better", "lower_is_better")
CHANGE_KINDS = (
    "economic_hypothesis",
    "objective",
    "evaluation_protocol",
    "data",
    "search",
    "parameter",
)

# Fields whose text is exported without redaction, so credentials and paths are refused.
EXPORTED_TEXT = frozenset({"selection_rule", "reason", "method"})


def fail(path: str, msg: str, code: str = "schema_invalid"):
    raise Rejected(code, path + ": " + msg)


# ---------------------------------------------------------------------------
# Field checkers: (value, path) -> cleaned value
# ---------------------------------------------------------------------------


def c_id(v, path):
    if not isinstance(v, str) or not ID_RE.fullmatch(v):
        fail(path, "must match the ID rule")
    return v


def c_run_id(v, path):
    if not isinstance(v, str) or not RUN_ID_RE.fullmatch(v):
        fail(path, "must match the run ID rule")
    return v


def text(limit=MAX_TEXT, exported=False):
    def check(v, path):
        if not isinstance(v, str) or not v.strip() or len(v) > limit:
            fail(path, f"text of 1-{limit} characters required")
        if exported and has_sensitive(v):
            fail(path, "credential or user path in exported text", "sensitive_text")
        return v

    return check


def enum(*values):
    def check(v, path):
        if not isinstance(v, str) or v not in values:
            fail(path, "must be one of " + ", ".join(values))
        return v

    return check


def c_date(v, path):
    if not valid_date(v):
        fail(path, "YYYY-MM-DD required")
    return v


def c_period(v, path):
    if not isinstance(v, dict) or set(v) != {"start", "end"}:
        fail(path, "object with start and end required")
    start, end = c_date(v["start"], path + ".start"), c_date(v["end"], path + ".end")
    if end < start:
        fail(path, "end before start")
    return {"start": start, "end": end}


def c_int(lo=0, hi=MAX_INT):
    def check(v, path):
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            fail(path, f"integer in {lo}..{hi} required")
        return v

    return check


def c_number_ge(lo):
    def check(v, path):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < lo:
            fail(path, f"number >= {lo} required")
        return v

    return check


def id_list(maxn=5000, checker=c_id):
    def check(v, path):
        if not isinstance(v, list) or len(v) > maxn:
            fail(path, f"list of at most {maxn} IDs required")
        out = [checker(x, f"{path}[{i}]") for i, x in enumerate(v)]
        if len(set(out)) != len(out):
            fail(path, "duplicate entries")
        return out

    return check


def text_list(maxn=50, limit=MAX_TEXT):
    inner = text(limit)

    def check(v, path):
        if not isinstance(v, list) or len(v) > maxn:
            fail(path, f"list of at most {maxn} texts required")
        return [inner(x, f"{path}[{i}]") for i, x in enumerate(v)]

    return check


def c_params(v, path):
    if not isinstance(v, dict):
        fail(path, "object required")
    if json_depth(v) > MAX_DEPTH:
        fail(path, f"nesting deeper than {MAX_DEPTH}")
    if len(canonical_bytes(v)) > MAX_PARAMS_BYTES:
        fail(path, f"larger than {MAX_PARAMS_BYTES} bytes")
    _check_ints(v, path, allow_big=False)
    return v


def _check_ints(obj, path, allow_big):
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, bool):
            continue
        if isinstance(cur, int) and abs(cur) > MAX_INT and not allow_big:
            fail(path, f"integer above {MAX_INT}")
        elif isinstance(cur, dict):
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def c_metrics(v, path):
    if not isinstance(v, dict) or len(v) > 32:
        fail(path, "object of at most 32 keys required")
    out = {}
    for key, val in v.items():
        if not isinstance(key, str) or not 1 <= len(key) <= 64:
            fail(path, "metric names must be 1-64 characters")
        if val is None:
            out[key] = None
        elif isinstance(val, bool) or not isinstance(val, (int, float)):
            fail(path + "." + key, "number or null required (no lists, objects or rows)")
        elif isinstance(val, int) and abs(val) > MAX_INT:
            fail(path + "." + key, f"integer above {MAX_INT}")
        else:
            out[key] = val
    return out


def c_sharpe(v, path):
    if not isinstance(v, dict) or not set(v) <= {"value", "unit", "periods_per_year"}:
        fail(path, "object with value, unit, periods_per_year required")
    value = v.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        fail(path + ".value", "finite number required")
    unit = enum(*SHARPE_UNITS)(v.get("unit"), path + ".unit")
    ppy = v.get("periods_per_year")
    if ppy is not None:
        c_int(1)(ppy, path + ".periods_per_year")
    if unit == "annualized" and ppy is None:
        fail(path, "annualized needs periods_per_year")
    return {"value": value, "unit": unit, "periods_per_year": ppy}


def c_fingerprint(v, path):
    if not isinstance(v, dict) or set(v) != {"kind", "value"}:
        fail(path, "object with kind and value required")
    enum(*FP_KINDS)(v["kind"], path + ".kind")
    text(200)(v["value"], path + ".value")
    return {"kind": v["kind"], "value": v["value"]}


def c_evidence(v, path):
    if not isinstance(v, list) or len(v) > 20:
        fail(path, "list of at most 20 evidence items required")
    out = []
    for i, item in enumerate(v):
        p = f"{path}[{i}]"
        if not isinstance(item, dict) or not set(item) <= {
            "role",
            "path",
            "sha256",
            "bytes",
            "description",
        }:
            fail(p, "object with role, path, sha256, bytes, description required")
        clean = {"role": text(64)(item.get("role"), p + ".role")}
        from journal_io import PATH_RE

        rel = item.get("path")
        if not isinstance(rel, str) or not PATH_RE.fullmatch(rel):
            fail(p + ".path", "relative path required", "evidence_path_invalid")
        if any(part in (".", "..") for part in rel.split("/")):
            fail(p + ".path", "relative path required", "evidence_path_invalid")
        clean["path"] = rel
        sha = item.get("sha256")
        if sha is not None and (not isinstance(sha, str) or not HEX64.fullmatch(sha)):
            fail(p + ".sha256", "64 lowercase hex characters required")
        clean["sha256"] = sha
        if item.get("bytes") is not None:
            c_int(0)(item["bytes"], p + ".bytes")
        clean["bytes"] = item.get("bytes")
        if item.get("description") is not None:
            clean["description"] = text(200)(item["description"], p + ".description")
        out.append(clean)
    return out


def c_seed(v, path):
    if isinstance(v, bool):
        fail(path, "integer or text required")
    if isinstance(v, int):
        return c_int(0, MAX_SEED)(v, path)
    return text(64)(v, path)


def c_obj_opt(v, path):
    if not isinstance(v, dict):
        fail(path, "object required")
    if json_depth(v) > MAX_DEPTH or len(canonical_bytes(v)) > MAX_PARAMS_BYTES:
        fail(path, "too large")
    return v


def c_extra(v, path):
    return c_obj_opt(v, path)


def c_ticket(v, path):
    if not isinstance(v, str) or not TICKET_RE.fullmatch(v):
        fail(path, "ticket ID rule")
    return v


def c_version(v, path):
    if not isinstance(v, str) or not VERSION_RE.fullmatch(v):
        fail(path, "no whitespace, 1-128 characters")
    return v


def c_name(v, path):
    return text(120)(v, path)


def c_content(v, path):
    """Revision content (full before/after state of the hypothesis and protocol)."""
    keys = {
        "hypothesis",
        "mechanism",
        "falsifier",
        "objective",
        "comparator",
        "evaluation_protocol",
        "data",
        "search",
        "stop_criteria",
    }
    if not isinstance(v, dict) or not set(v) <= keys:
        fail(path, "unknown or missing content keys")
    out = {}
    for key in ("hypothesis", "mechanism", "falsifier"):
        out[key] = text()(v.get(key), path + "." + key)
    obj = v.get("objective")
    if not isinstance(obj, dict) or set(obj) != {"primary_metric", "direction"}:
        fail(path + ".objective", "primary_metric and direction required")
    out["objective"] = {
        "primary_metric": text(120)(obj["primary_metric"], path + ".objective.primary_metric"),
        "direction": enum(*DIRECTIONS)(obj["direction"], path + ".objective.direction"),
    }
    if v.get("comparator") is not None:
        out["comparator"] = text()(v["comparator"], path + ".comparator")
    out.update(_content_blocks(v, path))
    return out


def _opt_text_obj(v, path, fields, checkers):
    if not isinstance(v, dict) or not set(v) <= set(fields):
        fail(path, "keys must be among " + ", ".join(fields))
    out = {}
    for key in fields:
        if v.get(key) is not None:
            out[key] = checkers[key](v[key], path + "." + key)
    return out


def _content_blocks(v, path):
    out = {}
    if v.get("evaluation_protocol") is not None:
        out["evaluation_protocol"] = _opt_text_obj(
            v["evaluation_protocol"],
            path + ".evaluation_protocol",
            ("validation_scheme", "selection_rule", "holdout_id", "cost_model"),
            {
                "validation_scheme": text(),
                "selection_rule": text(exported=True),
                "holdout_id": c_id,
                "cost_model": text(),
            },
        )
    if v.get("data") is not None:
        out["data"] = _opt_text_obj(
            v["data"],
            path + ".data",
            ("universe", "dataset_label", "period"),
            {"universe": text(), "dataset_label": text(), "period": c_period},
        )
    if v.get("search") is not None:
        out["search"] = _opt_text_obj(
            v["search"],
            path + ".search",
            ("trial_budget", "trial_definition", "planned_grid"),
            {"trial_budget": c_int(0), "trial_definition": text(), "planned_grid": c_obj_opt},
        )
    if v.get("stop_criteria") is not None:
        out["stop_criteria"] = text_list()(v["stop_criteria"], path + ".stop_criteria")
    return out


def c_change(v, path):
    if not isinstance(v, dict) or not set(v) <= {
        "reason",
        "triggering_event_ids",
        "trigger_note",
        "affected_trial_ids",
        "declared_kinds",
    }:
        fail(path, "unknown change keys")
    out = {"reason": text()(v.get("reason"), path + ".reason")}
    out["triggering_event_ids"] = id_list(200)(v.get("triggering_event_ids"), path + ".trig")
    if v.get("trigger_note") is not None:
        out["trigger_note"] = text()(v["trigger_note"], path + ".trigger_note")
    if not out["triggering_event_ids"] and "trigger_note" not in out:
        fail(path, "empty triggering_event_ids needs trigger_note")
    out["affected_trial_ids"] = id_list()(v.get("affected_trial_ids"), path + ".affected")
    kinds = v.get("declared_kinds")
    if not isinstance(kinds, list) or not kinds:
        fail(path + ".declared_kinds", "non-empty list required")
    out["declared_kinds"] = sorted(
        {enum(*CHANGE_KINDS)(k, path + ".declared_kinds") for k in kinds}
    )
    return out


# ---------------------------------------------------------------------------
# Payload specs: type -> (id field or None, kind, {field: (checker, required)})
# ---------------------------------------------------------------------------

REQ, OPT = True, False

SPECS = {
    "journal_initialized": (
        "journal_id",
        "journal",
        {"journal_id": (c_id, REQ), "title": (text(120), REQ)},
    ),
    "family_declared": (
        "family_id",
        "family",
        {"family_id": (c_id, REQ), "name": (c_name, REQ), "mechanism": (text(), REQ)},
    ),
    "alias_added": (None, "alias", {"target_id": (c_id, REQ), "alias": (c_name, REQ)}),
    "hypothesis_declared": (
        "hypothesis_id",
        "hypothesis",
        {
            "hypothesis_id": (c_id, REQ),
            "family_id": (c_id, REQ),
            "name": (c_name, REQ),
            "parent_hypothesis_id": (c_id, OPT),
        },
    ),
    "revision_declared": (
        "revision_id",
        "revision",
        {
            "revision_id": (c_id, REQ),
            "hypothesis_id": (c_id, REQ),
            "parent_revision_id": (c_id, OPT),
            "content": (c_content, REQ),
            "change": (c_change, OPT),
        },
    ),
    "history_scope_declared": (
        None,
        "scope",
        {
            "family_id": (c_id, REQ),
            "trials_completeness": (enum(*COMPLETENESS), REQ),
            "holdout_access_completeness": (enum(*COMPLETENESS), REQ),
            "covers_since": (c_date, REQ),
            "note": (text(MAX_NOTE), OPT),
        },
    ),
    "holdout_declared": (
        "holdout_id",
        "holdout",
        {
            "holdout_id": (c_id, REQ),
            "family_id": (c_id, REQ),
            "hypothesis_id": (c_id, OPT),
            "role": (enum(*ROLES), REQ),
            "period": (c_period, REQ),
            "data_fingerprint": (c_fingerprint, OPT),
        },
    ),
    "trial_registered": (
        "trial_id",
        "trial",
        {
            "trial_id": (c_id, REQ),
            "revision_id": (c_id, REQ),
            "params": (c_params, REQ),
            "origin": (enum(*ORIGINS), REQ),
            "derived_from_trial_id": (c_id, OPT),
            "variation_kind": (enum(*VARIATION_KINDS), OPT),
            "rule_fingerprint": (c_fingerprint, OPT),
            "seed": (c_seed, OPT),
            "data_fingerprint": (c_fingerprint, OPT),
            "data_period": (c_period, OPT),
            "batch_label": (text(120), OPT),
        },
    ),
    "run_recorded": (
        "run_id",
        "run",
        {
            "run_id": (c_run_id, REQ),
            "trial_id": (c_id, REQ),
            "status": (enum(*RUN_STATUSES), REQ),
            "metrics": (c_metrics, OPT),
            "sharpe": (c_sharpe, OPT),
            "strategy_version": (c_version, OPT),
            "ticket_id": (c_ticket, OPT),
            "code_fingerprint": (c_fingerprint, OPT),
            "data_fingerprint": (c_fingerprint, OPT),
            "data_period": (c_period, OPT),
            "replay_of_run_id": (c_run_id, OPT),
            "failure_note": (text(), OPT),
            "evidence": (c_evidence, OPT),
        },
    ),
    "holdout_viewed": (
        "view_id",
        "view",
        {
            "view_id": (c_id, REQ),
            "holdout_id": (c_id, OPT),
            "period": (c_period, OPT),
            "purpose": (enum(*PURPOSES), REQ),
            "run_id": (c_run_id, OPT),
            "hypothesis_id": (c_id, REQ),
        },
    ),
    "selection_made": (
        "selection_id",
        "selection",
        {
            "selection_id": (c_id, REQ),
            "family_id": (c_id, REQ),
            "hypothesis_id": (c_id, REQ),
            "selected_trial_id": (c_id, REQ),
            "selected_run_id": (c_run_id, REQ),
            "selection_rule": (text(exported=True), REQ),
            "candidate_trial_ids": (id_list(), REQ),
            "rationale": (text(), OPT),
        },
    ),
    "variant_rejected": (
        "rejection_id",
        "rejection",
        {
            "rejection_id": (c_id, REQ),
            "scope": (enum(*SCOPES), REQ),
            "target_ids": (id_list(5000), REQ),
            "category": (enum(*CATEGORIES), REQ),
            "reason": (text(exported=True), OPT),
            "evidence_event_ids": (id_list(200), OPT),
            "reopen_criteria": (text_list(20), OPT),
        },
    ),
    "reopened": (
        "reopen_id",
        "reopen",
        {
            "reopen_id": (c_id, REQ),
            "rejection_id": (c_id, REQ),
            "criteria_met": (text_list(20), REQ),
            "evidence_event_ids": (id_list(200), OPT),
        },
    ),
    "paused": (
        "decision_id",
        "decision",
        {"decision_id": (c_id, REQ), "target_id": (c_id, REQ), "reason": (text(), REQ)},
    ),
    "resumed": (
        "decision_id",
        "decision",
        {"decision_id": (c_id, REQ), "target_id": (c_id, REQ), "reason": (text(), REQ)},
    ),
    "archived": (
        "decision_id",
        "decision",
        {"decision_id": (c_id, REQ), "target_id": (c_id, REQ), "reason": (text(), REQ)},
    ),
    "pivoted": (
        "decision_id",
        "decision",
        {
            "decision_id": (c_id, REQ),
            "from_hypothesis_id": (c_id, REQ),
            "to_hypothesis_id": (c_id, REQ),
            "reason": (text(), REQ),
            "triggering_event_ids": (id_list(200), OPT),
        },
    ),
    "frozen": (
        "decision_id",
        "decision",
        {"decision_id": (c_id, REQ), "revision_id": (c_id, REQ), "reason": (text(), REQ)},
    ),
    "family_blocked": (
        "block_id",
        "block",
        {
            "block_id": (c_id, REQ),
            "family_id": (c_id, REQ),
            "anchor_trial_id": (c_id, OPT),
            "blocker": (text(), REQ),
            "category": (enum(*CATEGORIES), REQ),
        },
    ),
    "family_unblocked": (None, "unblock", {"block_id": (c_id, REQ), "reason": (text(), REQ)}),
    "effective_trials_estimated": (
        "estimate_id",
        "estimate",
        {
            "estimate_id": (c_id, REQ),
            "family_id": (c_id, REQ),
            "value": (c_number_ge(1), REQ),
            "method": (text(200, exported=True), REQ),
            "base_trial_count": (c_int(0), OPT),
        },
    ),
    "question_opened": (
        "question_id",
        "question",
        {"question_id": (c_id, REQ), "text": (text(), REQ), "target_id": (c_id, OPT)},
    ),
    "question_resolved": (
        None,
        "resolution",
        {"question_id": (c_id, REQ), "resolution": (text(), REQ)},
    ),
    "note": (
        "note_id",
        "note",
        {"note_id": (c_id, REQ), "target_id": (c_id, OPT), "text": (text(MAX_NOTE), REQ)},
    ),
    "event_retracted": (None, "retraction", {}),
}
EXTRA_TYPES = frozenset(SPECS) - {"journal_initialized", "event_retracted"}
KIND_OF = {t: spec[1] for t, spec in SPECS.items()}
ID_FIELD = {t: spec[0] for t, spec in SPECS.items()}


def norm_id(value: str) -> str:
    """Collision key shared by IDs, names and aliases."""
    return re.sub(r"[\s_-]+", "-", value.casefold())


# ---------------------------------------------------------------------------
# Payload and envelope validation
# ---------------------------------------------------------------------------


def check_payload(etype: str, payload, capture: str):
    if etype not in SPECS:
        fail("type", "unknown event type")
    if not isinstance(payload, dict):
        fail("payload", "object required")
    _, _, spec = SPECS[etype]
    extra = payload.get("extra")
    body = {k: v for k, v in payload.items() if k != "extra"}
    unknown = sorted(set(body) - set(spec))
    if unknown:
        fail("payload", "unknown keys: " + ", ".join(unknown[:5]))
    out = {}
    for name, (checker, required) in spec.items():
        value = body.get(name)
        if value is None:
            if required:
                fail("payload." + name, "required")
            if name in body:
                out[name] = None
            continue
        out[name] = checker(value, "payload." + name)
    if extra is not None:
        out["extra"] = c_extra(extra, "payload.extra")
    _post_check(etype, out, capture)
    return out


def _post_check_run(p, capture):
    status = p["status"]
    if status == "scored" and p.get("metrics") is None:
        fail("payload.metrics", "required for a scored run")
    if status == "failed_pre_score" and (p.get("metrics") or p.get("sharpe")):
        fail("payload", "a failed pre-score attempt carries no results")
    if status != "scored" and p.get("sharpe") and p.get("metrics") is None:
        fail("payload.metrics", "sharpe needs metrics")
    if status == "scored" and capture == "contemporaneous" and p.get("data_period") is None:
        fail("payload.data_period", "required for a contemporaneous scored run")


def _post_check_view(p, capture):
    if p.get("holdout_id") is None and p.get("period") is None and capture == "contemporaneous":
        fail("payload", "a contemporaneous view needs holdout_id or period")


def _post_check_rejection(p, capture):
    legacy = p["category"] == "legacy_unrecorded"
    if legacy and capture == "contemporaneous":
        fail("payload.category", "legacy_unrecorded is for retrospective imports only")
    if not legacy:
        if not p.get("reason"):
            fail("payload.reason", "required", "missing_reason")
        if not p.get("reopen_criteria"):
            fail("payload.reopen_criteria", "at least one criterion required", "missing_reason")
    if not p["target_ids"]:
        fail("payload.target_ids", "at least one target required")


def _post_check_revision(p, capture):
    if p.get("parent_revision_id") is None and p.get("change") is not None:
        fail("payload.change", "a first revision carries no change")
    if p.get("parent_revision_id") is not None and p.get("change") is None:
        fail("payload.change", "required with a parent revision", "missing_reason")


def _post_check_pivot(p, capture):
    if p["from_hypothesis_id"] == p["to_hypothesis_id"]:
        fail("payload", "a pivot needs two different hypotheses")


POST = {
    "run_recorded": _post_check_run,
    "holdout_viewed": _post_check_view,
    "variant_rejected": _post_check_rejection,
    "revision_declared": _post_check_revision,
    "pivoted": _post_check_pivot,
}


def _post_check(etype, payload, capture):
    hook = POST.get(etype)
    if hook is not None:
        hook(payload, capture)


def check_actor(v):
    if v is None:
        return {"kind": "unknown", "label": None}
    if not isinstance(v, dict) or set(v) != {"kind", "label"}:
        fail("actor", "object with kind and label required")
    kind = enum(*ACTOR_KINDS)(v["kind"], "actor.kind")
    label = v["label"]
    if label is not None:
        c_id(label, "actor.label")
    return {"kind": kind, "label": label}


def check_source(v):
    if v is None:
        return {"kind": "manual_entry", "tool": None, "tool_version": None}
    if not isinstance(v, dict) or not set(v) <= {"kind", "tool", "tool_version"}:
        fail("source", "object with kind, tool, tool_version required")
    kind = enum(*SOURCE_KINDS)(v.get("kind"), "source.kind")
    tool, ver = v.get("tool"), v.get("tool_version")
    if tool is not None:
        text(64)(tool, "source.tool")
    if ver is not None:
        text(32)(ver, "source.tool_version")
    return {"kind": kind, "tool": tool, "tool_version": ver}


def content_hash(core: dict) -> str:
    keys = (
        "type",
        "occurred_at",
        "actor",
        "source",
        "supersedes",
        "correction_reason",
        "payload",
    )
    return sha256_hex(canonical_bytes({k: core.get(k) for k in keys}))


def normalize_event(raw, *, capture: str, recorded_at: str, enrich=None):
    """Validate one input event and return the envelope without writer fields.

    Writer fields in the input are dropped. ``occurred_at`` defaults to ``recorded_at``
    for a contemporaneous append and stays null for a retrospective import. ``enrich``
    may fill writer-computed payload fields before hashing.
    """
    if not isinstance(raw, dict):
        fail("event", "object required")
    unknown = sorted(set(raw) - INPUT_KEYS)
    if unknown:
        fail("event", "unknown keys: " + ", ".join(unknown[:5]))
    etype = raw.get("type")
    if not isinstance(etype, str) or etype not in SPECS:
        fail("type", "unknown event type")
    if raw.get("schema") not in (None, SCHEMA):
        fail("schema", "unexpected schema")
    if raw.get("schema_version") not in (None, SCHEMA_VERSION):
        fail("schema_version", "unsupported version")
    occurred = raw.get("occurred_at")
    if occurred is None:
        occurred = recorded_at if capture == "contemporaneous" else None
    elif not valid_when(occurred):
        fail("occurred_at", "YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ required")
    elif not recorded_not_before(occurred, recorded_at):
        fail("occurred_at", "later than recorded_at")
    supersedes, reason = raw.get("supersedes"), raw.get("correction_reason")
    if supersedes is not None:
        c_id(supersedes, "supersedes")
        text()(reason, "correction_reason")
    elif reason is not None:
        fail("correction_reason", "only valid with supersedes")
    if etype == "event_retracted" and supersedes is None:
        fail("supersedes", "a retraction needs supersedes")
    given_payload = payload = raw.get("payload")
    if enrich is not None and isinstance(payload, dict):
        payload = dict(payload)
        enrich(etype, payload)
    core = {
        "type": etype,
        "occurred_at": occurred,
        "actor": check_actor(raw.get("actor")),
        "source": check_source(raw.get("source")),
        "supersedes": supersedes,
        "correction_reason": reason,
        "payload": check_payload(etype, payload, capture),
    }
    digest = content_hash(core)
    given = raw.get("content_sha256")
    if given is not None and given != digest:
        raise Rejected("content_hash_mismatch", "content_sha256 does not match the content")
    event_id = raw.get("event_id")
    if event_id is None:
        # A writer-filled field must not change the ID: hash the content as supplied.
        base = digest
        if payload != given_payload:
            base = content_hash(dict(core, payload=check_payload(etype, given_payload, capture)))
        event_id = "ev-" + base[:24]
    else:
        c_id(event_id, "event_id")
    core["event_id"] = event_id
    core["content_sha256"] = digest
    return core


def check_stored_event(ev):
    """Validate the envelope and payload of a stored event. Raises ``Rejected``.

    A stored line carries writer fields next to the normalized event. ``normalize_event``
    skips missing optional fields, so the stored form is checked explicitly: capture,
    recorded_at, event_id and content_sha256 must be present and valid.
    """
    capture = ev.get("capture")
    if capture not in CAPTURES:
        fail("capture", "contemporaneous or retrospective_import required")
    recorded = ev.get("recorded_at")
    if not valid_datetime(recorded):
        fail("recorded_at", "YYYY-MM-DDTHH:MM:SSZ required")
    if ev.get("event_id") is None:
        fail("event_id", "required")
    if capture == "contemporaneous" and ev.get("occurred_at") is None:
        fail("occurred_at", "required for a contemporaneous event")
    if ev.get("content_sha256") is None:
        fail("content_sha256", "required")
    return normalize_event(ev, capture=capture, recorded_at=recorded)


def entity_id_of(core: dict):
    """Declared entity ID of a normalized event, or None for ID-less types."""
    field = ID_FIELD[core["type"]]
    return core["payload"].get(field) if field else None
