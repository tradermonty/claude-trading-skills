"""Pipeline step that reads the JSON evidence and upstream reports into ``ctx.imports``.

An artifact becomes ``verified`` only when it is hash-checked, scope-bound, schema-valid and,
where the plan asks for it, bound to the verified series or the manifest pins. Anything else is
quarantined with a reason, and its upstream reasons are echoed as untrusted text.
"""

from __future__ import annotations

import auditor_adapters as ad
import auditor_imports as imp

IMPORT_ROLES = {
    "trial_ledger": imp.parse_trial_ledger,
    "perturbation_evidence": imp.parse_perturbation,
    "replay_evidence": imp.parse_replay,
    "sensitivity_evidence": imp.parse_sensitivity,
}
SAME_CODE_NAV_REL = 1e-9
INDEPENDENT_NAV_REL = 1e-4
CLAIM_MISMATCH_ABS = 1e-6
EXPECT_REASON = "hash-checked only; used to pin the research panel report identity"


class ImportState:
    """Validated evidence by kind; every record carries its artifact id."""

    def __init__(self):
        self.ledger = None
        self.perturbation = []
        self.replay = []
        self.sensitivity = []
        self.upstream = {}
        self.notes = []

    def of(self, kind):
        return self.upstream.get(kind, [])


def quarantine(res, reason):
    if res["status"] != "quarantined":
        res["reasons"] = []
    res["status"] = "quarantined"
    if reason not in res["reasons"]:
        res["reasons"].append(reason)


def _usable(res):
    return res is not None and res["status"] != "quarantined"


def _verify(res):
    res["status"] = "verified"
    res["reasons"] = []


def _parse_ctx(ctx):
    claim = ctx.claim
    return {
        "run_id": ctx.m["run_id"],
        "strategy_version": claim["strategy"]["version"],
        "execution_lag_sessions": claim["trading_clock"]["execution_lag_sessions"],
        "calendar": ctx.cal,
        "period": claim["period"],
        "primary_metric": claim["primary_metric"]["name"],
        "comparator_series_id": claim["comparator_series_id"],
    }


def _load(res):
    obj, reason = ad.load_json(res["data"])
    if reason:
        quarantine(res, reason)
        return None
    if obj is None:  # a JSON null parses cleanly but is not a document
        quarantine(res, "schema_invalid")
        return None
    return obj


# ---------------------------------------------------------------------------
# JSON evidence (plan 6)
# ---------------------------------------------------------------------------


def _ledger_ids(ctx):
    declared = ctx.m["trial_history"]
    if declared:
        return [declared]
    return ctx.ids_with_role("trial_ledger")[:1]


def _import_role_artifact(ctx, art_id, parse, pctx):
    res = ctx.artifacts.get(art_id)
    if not _usable(res):
        return None
    obj = _load(res)
    if obj is None:
        return None
    value, reason = parse(obj, pctx)
    if reason:
        quarantine(res, "schema_invalid")
        return None
    _verify(res)
    return {"id": art_id, "data": value}


def _import_json_roles(ctx, state):
    pctx = _parse_ctx(ctx)
    for art_id in _ledger_ids(ctx):
        state.ledger = _import_role_artifact(ctx, art_id, imp.parse_trial_ledger, pctx)
    for role, attr in (
        ("perturbation_evidence", "perturbation"),
        ("sensitivity_evidence", "sensitivity"),
        ("replay_evidence", "replay"),
    ):
        for art_id in ctx.ids_with_role(role):
            rec = _import_role_artifact(ctx, art_id, IMPORT_ROLES[role], pctx)
            if rec is not None:
                getattr(state, attr).append(rec)
    extra = [
        i
        for i in ctx.ids_with_role("trial_ledger")
        if state.ledger is None or i != state.ledger["id"]
    ]
    for art_id in extra:
        res = ctx.artifacts.get(art_id)
        if _usable(res) and res["status"] != "verified":
            res["reasons"] = ["only one trial ledger is used; this one was not read"]


# ---------------------------------------------------------------------------
# Replay recomputation (plan 6.3)
# ---------------------------------------------------------------------------


def _normalized(window):
    """NAV path divided by its anchor value, aligned with window['dates']."""
    return [n / window["nav0"] for n in window["navs"]]


def recompute_divergence(strategy_window, replay_window, kind):
    """Divergence of the replayed NAV from the frozen one, recomputed by the auditor."""
    a, b = _normalized(strategy_window), _normalized(replay_window)
    limit = SAME_CODE_NAV_REL if kind == "same_code_replay" else INDEPENDENT_NAV_REL
    worst, first = 0.0, None
    for d, x, y in zip(strategy_window["dates"], a, b):
        rel = abs(x - y) / abs(x)
        worst = max(worst, rel)
        if first is None and rel > limit:
            first = d
    final = abs((a[-1] - 1.0) - (b[-1] - 1.0))
    return {"max_rel": worst, "first_divergence": first, "final_cumulative_diff": final}


def _replay_claim_mismatch(data, got):
    claimed = data["claimed"]
    if (claimed["first_divergence_date"] is None) != (got["first_divergence"] is None):
        return True
    if (
        claimed["first_divergence_date"]
        and claimed["first_divergence_date"] != got["first_divergence"]
    ):
        return True
    return abs(claimed["max_abs_nav_rel_diff"] - got["max_rel"]) > CLAIM_MISMATCH_ABS


def _finish_replay(ctx, rec):
    data = rec["data"]
    rec["recomputed"], rec["unverifiable"] = None, ""
    other = ctx.series.get(data["replayed_series_id"])
    s = ctx.strategy
    if other is None or other.meta["role"] != "replayed_strategy":
        rec["unverifiable"] = "replayed_series_id does not name a replayed_strategy series"
    elif s is None or not s.usable or not other.usable:
        rec["unverifiable"] = "strategy or replayed series not verified"
    else:
        ok = ctx.pairs.get((s.id, other.id))
        if ok is None or not ok[0]:
            rec["unverifiable"] = "replayed series return dates differ from the strategy"
        else:
            rec["recomputed"] = recompute_divergence(s.window, other.window, data["replay_kind"])
            rec["claim_mismatch"] = _replay_claim_mismatch(data, rec["recomputed"])


# ---------------------------------------------------------------------------
# Upstream reports (plan 5)
# ---------------------------------------------------------------------------


def _panel_file_shas(ctx):
    out = set()
    for art_id in ctx.ids_with_role("panel_file"):
        res = ctx.artifacts.get(art_id)
        if _usable(res) and res["sha256_actual"]:
            out.add(res["sha256_actual"])
            if res["status"] != "verified":
                res["reasons"] = [EXPECT_REASON]
    return out


def _stale(rec_extra, message):
    rec_extra.append(("stale_panel_hash", "INSUFFICIENT_EVIDENCE", message))


def _adapt_panel(ctx, res, ent, shas):
    obj = _load(res)
    if obj is None:
        return None
    data, reason, extra = ad.parse_panel(obj)
    if reason:
        quarantine(res, reason)
        return None
    identity, note = ad.panel_identity(data, ent["expected"], shas)
    if identity == "stale":
        quarantine(res, "binding_mismatch")
        _stale(extra, "the pinned research panel hash differs from the supplied report")
        return {"identity": identity, "data": data, "extra": extra, "quarantined": True}
    if ad.panel_scope_problem(data, ctx.claim):
        quarantine(res, "scope_mismatch")
        return {"identity": identity, "data": data, "extra": extra, "quarantined": True}
    _verify(res)
    return {"identity": identity, "data": data, "extra": extra, "quarantined": False}


def _adapt_residual(ctx, res):
    obj = _load(res)
    if obj is None:
        return None
    data, reason, _ = ad.adapt_residual(obj)
    if reason:
        quarantine(res, reason)
        return None
    s = ctx.strategy
    if s is None or not s.usable:
        res["reasons"] = ["strategy series not verified; return-date binding unavailable"]
        return {"data": data, "bound": False}
    if ad.residual_binding_problem(data, s.window["dates"]):
        quarantine(res, "binding_mismatch")
        return None
    _verify(res)
    return {"data": data, "bound": True}


def _adapt_edge_review(ctx, res, ent):
    if ad.looks_like_yaml(res["data"]):
        quarantine(res, "unsupported_format")
        res["hint"] = "re-run edge-strategy-reviewer with --format json"
        return None
    obj = _load(res)
    if obj is None:
        return None
    ref = ent["expected"].get("draft_artifact_id")
    sha = None
    if ref:
        art = ctx.artifacts.get(ref)
        sha = art["sha256_actual"] if _usable(art) else ""
    data, reason, _ = ad.adapt_edge_review(obj, ent["expected"], sha)
    if reason:
        quarantine(res, reason)
        return None
    _verify(res)
    return {"data": data, "draft_bound": bool(ref)}


def _adapt_simple(res, adapter):
    obj = _load(res)
    if obj is None:
        return None
    data, reason, _ = adapter(obj)
    if reason:
        quarantine(res, reason)
        return None
    _verify(res)
    return {"data": data}


def _adapt_one(ctx, res, ent, shas):
    kind = ent["kind"]
    if kind == "research_panel_check":
        return _adapt_panel(ctx, res, ent, shas)
    if kind == "residual_edge_report":
        return _adapt_residual(ctx, res)
    if kind == "edge_strategy_review":
        return _adapt_edge_review(ctx, res, ent)
    adapters = {
        "backtest_expert_assessment": ad.adapt_backtest_expert,
        "manifoldbt_run": ad.adapt_manifoldbt,
        "quant_research_plan": ad.adapt_quant_plan,
    }
    return _adapt_simple(res, adapters[kind])


def _import_upstream(ctx, state):
    shas = _panel_file_shas(ctx)
    for ent in ctx.m["upstream_evidence"]:
        res = ctx.artifacts.get(ent["artifact_id"])
        if not _usable(res):
            continue
        rec = _adapt_one(ctx, res, ent, shas)
        if rec is None:
            continue
        rec.update({"id": ent["artifact_id"], "entry": ent})
        state.upstream.setdefault(ent["kind"], []).append(rec)


def _bind_runs_to_assessments(ctx, state):
    """Runs and assessments that disagree on the eight shared inputs are both quarantined."""
    runs = state.of("manifoldbt_run")
    for run in runs:
        for be in state.of("backtest_expert_assessment"):
            if ad.inputs_agree(run["data"]["inputs"], be["data"]["inputs"]):
                continue
            for rec in (run, be):
                res = ctx.artifacts[rec["id"]]
                quarantine(res, "binding_mismatch")
                rec["dropped"] = True
    for kind in ("manifoldbt_run", "backtest_expert_assessment"):
        state.upstream[kind] = [r for r in state.of(kind) if not r.get("dropped")]


def process_imports(ctx):
    state = ImportState()
    ctx.imports = state
    if not ctx.valid:
        return
    _import_json_roles(ctx, state)
    for rec in state.replay:
        _finish_replay(ctx, rec)
    _import_upstream(ctx, state)
    _bind_runs_to_assessments(ctx, state)


def upstream_ids(ctx):
    return {u["artifact_id"] for u in ctx.m["upstream_evidence"]}


__all__ = ["ImportState", "process_imports", "quarantine"]
