"""Scenario expansion: declared moves, grids and generated controls.

Weights are always derived from a parent and declared moves; they are never inferred.
Float rule: never use builtin ``sum`` on floats; use ``math.fsum``.
"""

from __future__ import annotations

import hashlib
import math

import spa_check as C

MAX_SCENARIOS = 2000
MAX_STRATEGIES = 20
LEVERAGE_CAP = 1.0 + 1e-6
USER_KINDS = ("base", "funded_candidate", "user_alternative")
SELECTIONS = ("predeclared", "chosen_after_outcomes")
SPLITS = ("pro_rata", "equal")
FUNDING_RULES = ("pro_rata", "to_cash", "to_passive")
HINDSIGHT = "chosen_after_outcomes"


class Context:
    """What scenario validation needs to know about the sleeves."""

    def __init__(self, sleeve_ids, strategy_ids, cash_id, passive_id, tol, capital):
        self.sleeve_ids = sleeve_ids
        self.strategy_ids = strategy_ids  # non-cash sleeves
        self.cash_id = cash_id
        self.passive_id = passive_id
        self.tol = tol
        self.capital = capital


def generated_id(prefix, source):
    """A stable control ID derived from its source: readable, or hashed when too long."""
    candidate = prefix + "-" + source
    if len(candidate) <= 40:
        return candidate
    return prefix + "-" + hashlib.sha256(source.encode("utf-8")).hexdigest()[:12]


def _check_weights(chk, raw, path, ctx):
    """Validate a full weights object. Returns an ordered dict over the sleeves, or None."""
    if not isinstance(raw, dict):
        chk.bad(path, "must be an object that names every strategy")
        return None
    ok = True
    allowed = set(ctx.sleeve_ids)
    for key in raw:
        if key == "cash" and ctx.cash_id is None:
            continue
        if key not in allowed:
            chk.err("unknown_strategy", path + "." + str(key), "not a declared strategy")
            ok = False
    values = {}
    for sid in ctx.sleeve_ids:
        value = raw.get(sid)
        if value is None:
            chk.bad(path, "missing weight for " + sid)
            ok = False
        elif not C.is_number(value):
            chk.bad(path + "." + sid, "must be a finite number")
            ok = False
        else:
            values[sid] = float(value)
    cash_weight = raw.get("cash") if ctx.cash_id is None else None
    if cash_weight is not None and (not C.is_number(cash_weight) or abs(cash_weight) > ctx.tol):
        chk.err("cash_assumption_missing", path + ".cash", "weight on cash needs a cash object")
        ok = False
    if not ok:
        return None
    return _check_totals(chk, values, path, ctx)


def _check_totals(chk, values, path, ctx):
    if any(v < 0 for v in values.values()):
        chk.err("negative_weight", path, "weights must be non-negative")
        return None
    total = math.fsum(values.values())
    if total > LEVERAGE_CAP:
        chk.err("leverage_not_supported", path, "weights total more than 100%")
        return None
    if abs(total - 1.0) > ctx.tol:
        chk.err("weights_sum_invalid", path, "weights must total 1 within the tolerance")
        return None
    return normalized({sid: values[sid] for sid in ctx.sleeve_ids})


def normalized(weights):
    """Rescale weights to total exactly 1 (within round-off) so the engine identities hold."""
    total = math.fsum(weights.values())
    return {sid: w / total for sid, w in weights.items()}


def _move_end(chk, mv, key, path, ctx):
    value = mv.get(key)
    if value is None:
        return None
    if value == "cash" and ctx.cash_id is None:
        chk.err("cash_assumption_missing", path + "." + key, "cash is used but not declared")
        return None
    if value not in ctx.sleeve_ids:
        chk.err("unknown_strategy", path + "." + key, str(value)[:40])
        return None
    return value


def _parse_moves(chk, raw_moves, path, ctx):
    """Validate declared moves. Returns a list of {from,to,weight} or None."""
    if not isinstance(raw_moves, list) or not raw_moves:
        chk.err("unfunded_addition", path, "a scenario needs declared moves that name the source")
        return None
    moves, ok = [], True
    for j, mv in enumerate(raw_moves):
        mpath = f"{path}[{j}]"
        if not isinstance(mv, dict):
            chk.bad(mpath, "must be an object")
            ok = False
            continue
        if mv.get("from") is None:
            chk.err("unfunded_addition", mpath, "an increase needs a named source")
            ok = False
            continue
        src, dst = _move_end(chk, mv, "from", mpath, ctx), _move_end(chk, mv, "to", mpath, ctx)
        weight = mv.get("weight")
        if src is None or dst is None or not C.is_number(weight) or weight <= 0:
            if src is not None and dst is not None:
                chk.bad(mpath + ".weight", "must be a positive finite number")
            ok = False
        elif src == dst:
            chk.bad(mpath, "from and to must differ")
            ok = False
        else:
            moves.append({"from": src, "to": dst, "weight": float(weight)})
    return moves if ok else None


def apply_moves(parent, moves, tol):
    """Apply moves to parent weights. Returns (weights, error text or None)."""
    out = dict(parent)
    for mv in moves:
        out[mv["from"]] = out[mv["from"]] - mv["weight"]
        if out[mv["from"]] < -tol:
            return None, "source {} holds less than the moved weight".format(mv["from"])
        out[mv["to"]] = out[mv["to"]] + mv["weight"]
    for key, value in out.items():
        if abs(value) <= tol:
            out[key] = 0.0
    return normalized(out), None


def _scenario_record(raw, source, kind, weights, parent_id, moves, selection, extra=None):
    status = selection
    cls = (
        "alternative"
        if kind in ("funded_candidate", "user_alternative", "grid_cell")
        else "planned_control"
    )
    rec = {
        "id": raw["id"],
        "label": raw.get("label") if isinstance(raw.get("label"), str) else raw["id"],
        "kind": kind,
        "class": cls,
        "source": source,
        "selection_status": status,
        "declared_selection": selection,
        "diagnostic": status == HINDSIGHT,
        "parent": parent_id,
        "candidate": raw.get("candidate"),
        "moves": moves,
        "weights": weights,
        "rationale": raw.get("rationale") if isinstance(raw.get("rationale"), str) else None,
        "derived_for": None,
        "removed": None,
        "funding_rule": None,
        "grid_id": None,
    }
    rec.update(extra or {})
    return rec


def _user_selection(chk, raw, path):
    value = raw.get("selection")
    if value is None:
        chk.note(
            "selection_status_defaulted",
            path + " has no selection; treated as chosen_after_outcomes",
        )
        return HINDSIGHT
    if value not in SELECTIONS:
        chk.bad(path + ".selection", "must be predeclared or chosen_after_outcomes")
        return HINDSIGHT
    return value


def _check_capital(chk, raw, path, ctx):
    if "initial_capital" not in raw:
        return
    cap = raw["initial_capital"]
    if not C.is_number(cap) or abs(cap - ctx.capital) > 1e-9 * abs(ctx.capital):
        chk.err("capital_mismatch", path + ".initial_capital", "must equal the manifest capital")


def _check_candidate(chk, raw, moves, path, ctx):
    cand = raw.get("candidate")
    if cand not in ctx.strategy_ids or any(mv["to"] != cand for mv in moves):
        chk.bad(path + ".candidate", "must be a strategy that is the target of every move")
        return False
    return True


def _derived_weights(chk, raw, moves, path, ctx, parent_weights):
    weights, why = apply_moves(parent_weights, moves, ctx.tol)
    if weights is None:
        chk.bad(path + ".moves", why)
        return None
    if "weights" in raw:
        given = _check_weights(chk, raw["weights"], path + ".weights", ctx)
        if given is None:
            return None
        diff = [s for s in ctx.sleeve_ids if abs(given[s] - weights[s]) > ctx.tol]
        if diff:
            chk.err(
                "undeclared_funding",
                path + ".weights",
                "weights differ from the moves for: " + ", ".join(diff),
            )
            return None
    return weights


def _user_scenario(chk, raw, i, done, ctx):
    path = f"scenarios[{i}]"
    kind = raw.get("kind")
    texts = (("label", C.TEXT_MAX), ("rationale", C.LONG_TEXT_MAX))
    text_ok = [
        raw.get(key) is None or C.check_text(chk, raw[key], f"{path}.{key}", cap) is not None
        for key, cap in texts
    ]
    if not all(text_ok):
        return None
    if kind == "base":
        weights = _check_weights(chk, raw.get("weights"), path + ".weights", ctx)
        if weights is None:
            return None
        if raw.get("parent") is not None or raw.get("moves"):
            chk.bad(path, "the base scenario has no parent or moves")
            return None
        _check_capital(chk, raw, path, ctx)
        selection = raw.get("selection") if raw.get("selection") in SELECTIONS else "predeclared"
        return _scenario_record(raw, "user", "base", weights, None, [], selection)
    parent_ref = raw.get("parent")
    parent = done.get(parent_ref) if isinstance(parent_ref, str) else None
    if parent is None:
        chk.bad(path + ".parent", "must name a scenario defined earlier in the list")
        return None
    if "moves" not in raw:
        chk.err(
            "unfunded_addition", path, "a non-base scenario needs declared moves, not weights alone"
        )
        return None
    moves = _parse_moves(chk, raw["moves"], path + ".moves", ctx)
    if moves is None:
        return None
    if kind == "funded_candidate" and not _check_candidate(chk, raw, moves, path, ctx):
        return None
    weights = _derived_weights(chk, raw, moves, path, ctx, parent["weights"])
    if weights is None:
        return None
    _check_capital(chk, raw, path, ctx)
    selection = _user_selection(chk, raw, path)
    rec = _scenario_record(raw, "user", kind, weights, parent["id"], moves, selection)
    if kind == "user_alternative":
        rec["candidate"] = (
            raw.get("candidate") if raw.get("candidate") in ctx.strategy_ids else None
        )
    return rec


def _user_scenarios(chk, raw_list, ctx):
    if not isinstance(raw_list, list) or not raw_list:
        chk.bad("scenarios", "must be a non-empty list with exactly one base scenario")
        return []
    done, out, seen = {}, [], set()
    for i, raw in enumerate(raw_list):
        path = f"scenarios[{i}]"
        if not isinstance(raw, dict):
            chk.bad(path, "must be an object")
            continue
        sid = raw.get("id")
        if not isinstance(sid, str) or not C.ID_RE.fullmatch(sid):
            chk.bad(path + ".id", "must match the strategy ID rule")
            continue
        if sid in seen:
            chk.err("duplicate_id", path + ".id", sid)
            continue
        seen.add(sid)
        if raw.get("kind") not in USER_KINDS:
            chk.bad(path + ".kind", "must be base, funded_candidate or user_alternative")
            continue
        rec = _user_scenario(chk, raw, i, done, ctx)
        if rec is not None:
            done[sid] = rec
            out.append(rec)
    if len([r for r in out if r["kind"] == "base"]) != 1:
        chk.bad("scenarios", "exactly one valid base scenario is required")
    return out


def _grid_moves(grid, parent, amount):
    """Moves that take ``amount`` from the grid sources, or None when a source is too small."""
    sources = grid["from"]
    if grid["split"] == "equal":
        shares = [(s, amount / len(sources)) for s in sources]
    else:
        total = math.fsum(parent[s] for s in sources)
        if total <= 0:
            return None
        shares = [(s, amount * parent[s] / total) for s in sources]
    for s, share in shares:
        if share > parent[s] + 1e-12:
            return None
    return [{"from": s, "to": grid["to"], "weight": share} for s, share in shares if share > 0]


def _grid_valid(chk, grid, gi, done, ctx):
    path = f"grids[{gi}]"
    if not isinstance(grid, dict):
        chk.bad(path, "must be an object")
        return None
    gid = grid.get("id")
    if not isinstance(gid, str) or not C.ID_RE.fullmatch(gid) or len(gid) > 30:
        chk.bad(path + ".id", "must match the ID rule and have at most 30 characters")
        return None
    parent_ref = grid.get("parent")
    parent = done.get(parent_ref) if isinstance(parent_ref, str) else None
    srcs = grid.get("from")
    amounts = grid.get("amounts")
    ok = parent is not None
    ok = ok and grid.get("to") in ctx.strategy_ids
    ok = ok and isinstance(srcs, list) and bool(srcs) and all(s in ctx.sleeve_ids for s in srcs)
    ok = ok and grid.get("to") not in (srcs or [])
    ok = ok and grid.get("split") in SPLITS
    ok = (
        ok
        and isinstance(amounts, list)
        and bool(amounts)
        and all(C.is_number(a) and a > 0 for a in amounts)
    )
    if not ok:
        chk.bad(path, "needs parent, to, from, split and positive amounts")
        return None
    return parent


def _grid_cells(chk, grids, done, ctx, seen):
    out = []
    for gi, grid in enumerate(grids if isinstance(grids, list) else []):
        parent = _grid_valid(chk, grid, gi, done, ctx)
        if parent is None:
            continue
        selection = _user_selection(chk, grid, f"grids[{gi}]")
        for k, amount in enumerate(grid["amounts"], start=1):
            cid = f"g-{grid['id']}-{k}"
            moves = _grid_moves(grid, parent["weights"], float(amount))
            if moves is None:
                chk.err("grid_amount_exceeds_source", f"grids[{gi}].amounts[{k - 1}]", str(amount))
                continue
            weights, _why = apply_moves(parent["weights"], moves, ctx.tol)
            if cid in seen:
                chk.err("duplicate_id", f"grids[{gi}]", cid)
                continue
            seen.add(cid)
            raw = {"id": cid, "label": f"{grid['id']} cell {k}", "candidate": grid["to"]}
            out.append(
                _scenario_record(
                    raw,
                    "grid",
                    "grid_cell",
                    weights,
                    parent["id"],
                    moves,
                    selection,
                    {"grid_id": grid["id"]},
                )
            )
    return out


def _control(prefix, kind, source, target, ctx, parent, derived_kind):
    moves = [
        {"from": mv["from"], "to": target, "weight": mv["weight"]}
        for mv in source["moves"]
        if mv["from"] != target
    ]
    if not moves:
        return None
    weights, _why = apply_moves(parent["weights"], moves, ctx.tol)
    if weights is None:
        return None
    raw = {"id": generated_id(prefix, source["id"]), "label": derived_kind + " for " + source["id"]}
    rec = _scenario_record(
        raw,
        "generated",
        kind,
        weights,
        parent["id"],
        moves,
        "generated_control",
        {"derived_for": source["id"]},
    )
    rec["diagnostic"] = source["diagnostic"]
    return rec


def _alt_controls(chk, sources, by_id, ctx, seen):
    out = []
    for src in sources:
        parent = by_id[src["parent"]]
        pairs = [("alt-cash", "cash_alternative", ctx.cash_id, "cash alternative")]
        if ctx.passive_id is not None:
            pairs.append(
                ("alt-passive", "passive_alternative", ctx.passive_id, "passive alternative")
            )
        for prefix, kind, target, text in pairs:
            rec = _control(prefix, kind, src, target, ctx, parent, text)
            if rec is None:
                chk.note("control_skipped", "{} for {}: no source moves".format(kind, src["id"]))
                continue
            if rec["id"] in seen:
                chk.err("duplicate_id", "scenarios", rec["id"])
                continue
            seen.add(rec["id"])
            out.append(rec)
    return out


def _loo_moves(base, removed, rule, ctx):
    weight = base["weights"][removed]
    if rule == "to_cash":
        return [{"from": removed, "to": ctx.cash_id, "weight": weight}]
    if rule == "to_passive":
        return [{"from": removed, "to": ctx.passive_id, "weight": weight}]
    peers = [s for s in ctx.strategy_ids if s != removed and base["weights"][s] > ctx.tol]
    total = math.fsum(base["weights"][s] for s in peers)
    if total <= 0:
        return []
    return [
        {"from": removed, "to": s, "weight": weight * base["weights"][s] / total} for s in peers
    ]


def _leave_one_out(chk, spec, base, ctx, seen):
    if spec is None:
        return []
    rule = spec.get("funding_rule") if isinstance(spec, dict) else None
    declared = spec.get("selection") if isinstance(spec, dict) else None
    if rule not in FUNDING_RULES or declared not in SELECTIONS:
        chk.bad("leave_one_out", "needs funding_rule and selection")
        return []
    if rule == "to_cash" and ctx.cash_id is None:
        chk.err("cash_assumption_missing", "leave_one_out", "to_cash needs a cash object")
        return []
    if rule == "to_passive" and ctx.passive_id is None:
        chk.err(
            "assumption_missing:passive_control",
            "leave_one_out",
            "to_passive needs a passive control",
        )
        return []
    out = []
    for sid in ctx.strategy_ids:
        if base["weights"][sid] <= ctx.tol or sid == ctx.passive_id and rule == "to_passive":
            continue
        moves = _loo_moves(base, sid, rule, ctx)
        if not moves:
            chk.note("control_skipped", f"leave-one-out for {sid}: no remaining sleeve")
            continue
        weights, _why = apply_moves(base["weights"], moves, ctx.tol)
        raw = {"id": generated_id("loo", sid), "label": "Leave out " + sid}
        rec = _scenario_record(
            raw,
            "generated",
            "leave_one_out",
            weights,
            base["id"],
            moves,
            "generated_control",
            {"removed": sid, "funding_rule": rule},
        )
        rec["declared_selection"] = declared
        rec["diagnostic"] = declared == HINDSIGHT
        if rec["id"] in seen:
            chk.err("duplicate_id", "leave_one_out", rec["id"])
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out


def expand(chk, raw_scenarios, grids, loo_spec, ctx):
    """Return every scenario in the fixed order: user, grid cells, then generated controls."""
    users = _user_scenarios(chk, raw_scenarios, ctx)
    by_id = {s["id"]: s for s in users}
    seen = set(by_id)
    base = [s for s in users if s["kind"] == "base"]
    if not base:
        return users
    if grids is not None and not isinstance(grids, list):
        chk.bad("grids", "must be a list")
        grids = []
    total_cells = sum(  # int-sum
        len(g["amounts"])
        for g in (grids or [])
        if isinstance(g, dict) and isinstance(g.get("amounts"), list)
    )
    if len(users) + total_cells > MAX_SCENARIOS:
        chk.err(
            "too_many_scenarios", "grids", f"more than {MAX_SCENARIOS} scenarios before controls"
        )
        return users
    cells = _grid_cells(chk, grids, by_id, ctx, seen)
    by_id.update({s["id"]: s for s in cells})
    funded = [s for s in users + cells if s["kind"] in ("funded_candidate", "grid_cell")]
    if funded and ctx.cash_id is None:
        chk.err(
            "cash_assumption_missing",
            "cash",
            "a funded candidate needs an explicit cash assumption",
        )
        return users + cells
    controls = _alt_controls(chk, funded, by_id, ctx, seen)
    controls += _leave_one_out(chk, loo_spec, base[0], ctx, seen)
    out = users + cells + controls
    if len(out) > MAX_SCENARIOS:
        chk.err("too_many_scenarios", "scenarios", f"{len(out)} scenarios exceed {MAX_SCENARIOS}")
    return out
