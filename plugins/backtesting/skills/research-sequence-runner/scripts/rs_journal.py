"""Bind a sequence to the append-only research journal, including a one-shot final view."""

from __future__ import annotations

from functools import wraps

from rs_common import digest, require, sibling

JOURNAL = "strategy-research-journal"
SOURCE = {"kind": "backtester_output", "tool": "research-sequence-runner", "tool_version": "1.0"}


def _guard(fn):
    @wraps(fn)
    def invoke(*args, **kwargs):
        io = sibling(JOURNAL, "journal_io")
        try:
            return fn(*args, **kwargs)
        except (io.Rejected, io.StoreError) as exc:
            raise ValueError(f"Journal rejected {fn.__name__}: {exc.code}") from exc

    return invoke


def _id(cfg, name):
    return "rs-" + name + "-" + digest(cfg["execution_id"])[:24]


def _event(cfg, name, kind, **payload):
    return {
        "type": kind,
        "source": SOURCE,
        "actor": {"kind": "automation", "label": "sequence"},
        "event_id": _id(cfg, "event-" + name),
        "payload": payload,
    }


def _read(journal):
    store = sibling(JOURNAL, "journal_store")
    require(
        not journal.is_symlink()
        and not (journal / store.LOCK_NAME).is_symlink()
        and not (journal / store.LOG_NAME).is_symlink(),
        "Unsafe journal path",
    )
    report = store.validate_journal(journal)
    require(not report["rule_violations"] and not report["torn_tail"], "Invalid journal history")
    log = store.read_journal(journal)
    require(not log.torn and report["log_tail_sha256"] == log.last_hash, "Journal changed")
    return sibling(JOURNAL, "journal_views").View(log)


def _append(journal, view, events, *, retrospective=False):
    """Compare the validated prefix again inside the journal writer's exclusive lock."""
    store = sibling(JOURNAL, "journal_store")
    capture = "retrospective_import" if retrospective else "contemporaneous"

    def guarded_events():
        # write_events consumes this iterable under journal_lock. The last_hash
        # comparison prevents another workdir winning the same fresh period.
        current = store.read_journal(journal, lock=False)
        require(current.last_hash == view.prefix_hash, "Journal changed before append")
        for event in events:
            known = view.state.events.get(event.get("event_id"))
            if known:
                require(
                    known["capture"] == capture and known["superseded_by"] is None,
                    "Journal event superseded or capture changed",
                )
                # The journal writer includes occurred_at in its content hash.
                # On a lost acknowledgement only the original timestamp may be reused.
                event = dict(event, occurred_at=known["occurred_at"])
            yield event

    store.write_events(journal, guarded_events(), capture=capture)


def _get(state, label, kind):
    entity = state.get(label, kind)
    require(entity, f"Missing journal {kind}: {label}")
    return entity["payload"]


def _binding(cfg, state):
    family = cfg["family_id"]
    hyp = cfg["hypothesis_id"]
    revision = _get(state, cfg["revision_id"], "revision")
    require(
        state.family_of_hypothesis(hyp) == family and revision["hypothesis_id"] == hyp,
        "Journal revision or hypothesis belongs to another family",
    )
    content = revision["content"]
    require(
        content["objective"]
        == {"primary_metric": cfg["objective"], "direction": "higher_is_better"}
        and content.get("comparator") == cfg["comparator"]
        and content.get("search", {}).get("trial_definition")
        and content.get("evaluation_protocol", {}).get("holdout_id") == cfg["holdout_id"],
        "Check the journal objective, comparator, trial definition and holdout",
    )
    holdout = _get(state, cfg["holdout_id"], "holdout")
    require(
        holdout["family_id"] == family
        and holdout.get("hypothesis_id") in (None, hyp)
        and holdout["role"] == "holdout"
        and holdout["period"] == cfg["periods"]["final"]
        and holdout.get("data_fingerprint")
        in (None, {"kind": "sha256", "value": cfg["final_data_sha256"]}),
        "Wrong journal holdout or final period",
    )
    declarations = [
        _get(state, family, "family"),
        _get(state, hyp, "hypothesis"),
        revision,
        holdout,
    ]
    return {"plan_sha256": cfg["plan_sha256"], "declarations_sha256": digest(declarations)}


def _open(cfg, journal, *, initial=False, frozen=False):
    view = _read(journal)
    state = view.state
    binding = _binding(cfg, state)
    if not initial or state.exists_any(_id(cfg, "register")):
        note = _get(state, _id(cfg, "register"), "note")
        require(note.get("extra") == binding, "Journal declarations or sequence plan changed")
    reports = sibling(JOURNAL, "journal_holdout").family_holdouts(state, cfg["family_id"])
    holdout = next(h for h in reports if h["holdout_id"] == cfg["holdout_id"])
    require(holdout["freshness"] == "fresh", f"Holdout is {holdout['freshness']}")
    summary = sibling(JOURNAL, "journal_views").run_query(view.journal, family=cfg["family_id"])
    require(summary["family"]["status"] == "active", "Journal family is not active")
    status = state.latest_effective(
        "decision",
        lambda p: p.get("target_id"),
        lambda d: d["payload"].get("target_id") == cfg["hypothesis_id"],
    )
    require(not status or status["type"] == "resumed", "Journal hypothesis is not active")
    for blocker in summary["blockers"]:
        # Retrospective evidence makes trial counts lower bounds. Never hide
        # this fact in the ledger or conflate it with unknown holdout access.
        require(blocker["code"] == "history_incomplete", f"Journal blocker: {blocker['code']}")
    budget = summary["family"]["counts"]["budget"]
    if initial and budget["declared"] is not None and not state.exists_any(_id(cfg, "register")):
        # A sequence run can add at most one scored journal trial. The converse
        # need not hold, e.g. several folds may share one aggregate score.
        used = budget["used"]
        minimum = used["observed_lower_bound"] if isinstance(used, dict) else used
        require(
            minimum + cfg["budget"]["runs"] <= budget["declared"], "Journal trial budget too small"
        )
    for decision in state.of_kind("decision"):
        if decision["payload"].get("revision_id") == cfg["revision_id"]:
            require(frozen and decision["id"] == _id(cfg, "freeze"), "Revision already frozen")
    return view, binding


@_guard
def register(cfg, journal):
    """Use the researcher's existing declarations. Never create or reset history."""
    view, binding = _open(cfg, journal, initial=True)
    require(not view.state.exists_any(cfg["run_id"]), "Final run ID already used")
    note = _event(
        cfg,
        "register",
        "note",
        note_id=_id(cfg, "register"),
        target_id=cfg["revision_id"],
        text="Registered sequence " + cfg["execution_id"],
        extra=binding,
    )
    _append(journal, view, [note])
    return {**binding, "journal_id": view.state.journal["journal_id"], "freshness": "fresh"}


def _variations(cfg, state, events):
    """Classify equal parameter labels on distinct studies before journal selection."""
    variants = (
        ("rule_fingerprint", "rule_change"),
        ("data_period", "period_change"),
        ("data_fingerprint", "dataset_change"),
        ("seed", "seed_robustness"),
    )
    # Skip the original batch on retry, then reconstruct the same classifications
    # in import order. Identical repeats must produce the same journal event IDs.
    incoming = {e["payload"]["trial_id"] for e in events if e["type"] == "trial_registered"}
    seen = {}
    for trial in state.trials_of_family(cfg["family_id"]):
        if trial["id"] not in incoming:
            payload = trial["payload"]
            seen.setdefault(digest(payload["params"]), []).append(payload)
    for event in events:
        if event["type"] == "trial_registered":
            p = event["payload"]
            prior = seen.setdefault(digest(p["params"]), [])
            if not p.get("variation_kind"):
                for field, variation in variants:
                    if any(p.get(field) != row.get(field) for row in prior):
                        event = dict(event, payload=dict(p, variation_kind=variation))
                        break
            prior.append(p)
        yield event


def _imports(cfg, state, events):
    """Limit retrospective batches to the outputs of the approved development adapters."""
    trials = set()
    runs = {}
    batch = []
    for event in _variations(cfg, state, events):
        require(set(event) == {"type", "source", "payload"}, "Unexpected imported fields")
        p = event["payload"]
        kind = event["type"]
        span = p.get("period" if kind == "holdout_viewed" else "data_period")
        require(
            span
            and any(
                cfg["periods"][key]["start"]
                <= span["start"]
                <= span["end"]
                <= cfg["periods"][key]["end"]
                for key in ("development", "validation")
            ),
            "Imported evidence outside development or validation",
        )
        if kind == "trial_registered":
            require(p["revision_id"] == cfg["revision_id"], "Wrong imported revision")
            require(p["trial_id"] not in trials, "Repeated imported trial")
            trials.add(p["trial_id"])
        elif kind == "run_recorded":
            require(p["trial_id"] in trials, "Missing imported trial")
            require(p["run_id"] not in runs and p["run_id"] != cfg["run_id"], "Run ID conflict")
            runs[p["run_id"]] = p
        else:
            require(
                kind == "holdout_viewed"
                and p["hypothesis_id"] == cfg["hypothesis_id"]
                and p["purpose"] == "diagnostic"
                and not p.get("holdout_id"),
                "Unexpected imported journal event",
            )
        batch.append(event)
    return batch, runs


@_guard
def record(cfg, journal, stage, result):
    require(stage in ("explore", "validate"), "Unexpected retrospective stage")
    view, _ = _open(cfg, journal)
    batch, runs = _imports(cfg, view.state, result["events"])
    meta = {"result_sha256": digest(result), "runs": len(runs)}
    if view.state.exists_any(_id(cfg, stage)):
        recorded = _get(view.state, _id(cfg, stage), "note")
        require(
            recorded.get("extra", {}).get("result_sha256") == meta["result_sha256"],
            "Journal stage result changed",
        )
    else:
        require(not any(view.state.exists_any(rid) for rid in runs), "Previously recorded run ID")
    if stage == "validate":
        candidates = result["candidates"]
        selected = []
        for c in candidates:
            run = runs.get(c["run_id"])
            require(
                run
                and run["status"] == "scored"
                and run["strategy_version"] == cfg["strategy_version"]
                and all(
                    run["metrics"].get(key) == c["metrics"][key]
                    for key in ("total_return", "max_drawdown", "improvement")
                ),
                "Missing or mismatched scored validation run",
            )
            selected.append(run["trial_id"])
        meta.update(winner_sha256=digest(candidates[0]) if candidates else None, trials=selected)
    note = _event(
        cfg,
        stage,
        "note",
        note_id=_id(cfg, stage),
        target_id=cfg["revision_id"],
        text=f"Imported {stage} evidence",
        extra=meta,
    )
    # Bind the receipt to this exact result in the same journal batch.
    _append(journal, view, [*batch, note], retrospective=True)
    return meta


def _original(state, label, kind):
    entity = state.get(label, kind)
    require(entity and len(entity["versions"]) == 1, f"Missing or corrected {kind}: {label}")
    return entity["payload"]


@_guard
def freeze(cfg, journal, winner):
    view, binding = _open(cfg, journal, frozen=True)
    selection = _original(view.state, _id(cfg, "validate"), "note")["extra"]
    require(selection["winner_sha256"] == digest(winner), "Different validation winner")
    trial_id = selection["trials"][0]
    _original(view.state, trial_id, "trial")
    run = _original(view.state, winner["run_id"], "run")
    require(
        run["trial_id"] == trial_id
        and run["strategy_version"] == cfg["strategy_version"]
        and run["status"] == "scored"
        and all(
            run["metrics"].get(key) == winner["metrics"][key]
            for key in ("total_return", "max_drawdown", "improvement")
        ),
        "Changed validation run",
    )
    final = _id(cfg, "final")
    pins = {**binding, "winner_sha256": digest(winner), "run_id": cfg["run_id"]}
    events = [
        _event(
            cfg,
            "select",
            "selection_made",
            selection_id=_id(cfg, "select"),
            family_id=cfg["family_id"],
            hypothesis_id=cfg["hypothesis_id"],
            selected_trial_id=trial_id,
            selected_run_id=winner["run_id"],
            candidate_trial_ids=selection["trials"],
            selection_rule="First eligible validation candidate in frozen ranking",
        ),
        _event(
            cfg,
            "trial",
            "trial_registered",
            trial_id=final,
            revision_id=cfg["revision_id"],
            origin="optimizer",
            derived_from_trial_id=trial_id,
            variation_kind="period_change",
            data_period=cfg["periods"]["final"],
            seed=cfg["seed"],
            data_fingerprint={"kind": "sha256", "value": cfg["final_data_sha256"]},
            params={
                "candidate_id": winner["candidate_id"],
                "comparator": cfg["comparator"],
                "strategy_version": cfg["strategy_version"],
                "data_version": cfg["data_version"],
                "final_data_sha256": cfg["final_data_sha256"],
                "costs": cfg["costs"],
                "objective": cfg["objective"],
                "runner": cfg["runner"],
                "checks": cfg["final_checks"],
                "parameters_sha256": digest(winner["params"]),
            },
            extra=pins,
        ),
        _event(
            cfg,
            "freeze",
            "frozen",
            decision_id=_id(cfg, "freeze"),
            revision_id=cfg["revision_id"],
            reason="One claim frozen for final evaluation",
            extra=pins,
        ),
    ]
    _append(journal, view, events)
    return {"trial_id": final, **pins}


@_guard
def has_view(cfg, journal):
    """A superseded or retracted view still prevents an automatic release."""
    state = _read(journal).state
    return state.exists_any(_id(cfg, "view")) or _id(cfg, "event-view") in state.events


@_guard
def release(cfg, journal):
    """Never retry a view whose acknowledgement may have been lost."""
    view, binding = _open(cfg, journal, frozen=True)
    selection = _original(view.state, _id(cfg, "select"), "selection")
    _original(view.state, selection["selected_trial_id"], "trial")
    _original(view.state, selection["selected_run_id"], "run")
    trial = _original(view.state, _id(cfg, "final"), "trial")
    locked = _original(view.state, _id(cfg, "freeze"), "decision")
    require(
        trial["extra"] == locked["extra"]
        and binding.items() <= trial["extra"].items()
        and trial["extra"]["run_id"] == cfg["run_id"]
        and not view.state.exists_any(cfg["run_id"]),
        "Journal freeze changed or final run ID already used",
    )
    access = _event(
        cfg,
        "view",
        "holdout_viewed",
        view_id=_id(cfg, "view"),
        holdout_id=cfg["holdout_id"],
        hypothesis_id=cfg["hypothesis_id"],
        period=cfg["periods"]["final"],
        purpose="final_evaluation",
        extra=binding,
    )
    _append(journal, view, [access])
    return {"event_id": access["event_id"], "view_id": _id(cfg, "view")}


@_guard
def finish(cfg, journal, winner, result):
    view = _read(journal)
    access = _get(view.state, _id(cfg, "view"), "view")
    trial = _get(view.state, _id(cfg, "final"), "trial")
    require(
        access["extra"] == _binding(cfg, view.state)
        and digest(winner) == trial["extra"]["winner_sha256"]
        and result["run_id"] == trial["extra"]["run_id"] == cfg["run_id"]
        and result["strategy_version"] == cfg["strategy_version"]
        and result["candidate_id"] == winner["candidate_id"],
        "Mismatched final journal run",
    )
    status = result["status"]
    metrics = result.get("metrics")
    if status == "failed":
        outcome = {"status": "failed_pre_score", "failure_note": "Final evaluator failed"}
    elif not metrics:
        outcome = {"status": "invalid_after_score", "failure_note": "Missing final metrics"}
    else:
        outcome = {"status": "scored", "metrics": metrics}
        if result.get("sharpe") is not None:
            outcome["sharpe"] = {
                "value": result["sharpe"],
                "unit": "annualized",
                "periods_per_year": 252,
            }
    event = _event(
        cfg,
        "result",
        "run_recorded",
        run_id=cfg["run_id"],
        trial_id=trial["trial_id"],
        strategy_version=cfg["strategy_version"],
        data_period=trial["data_period"],
        data_fingerprint=trial["data_fingerprint"],
        extra={"result_sha256": digest(result)},
        **outcome,
    )
    _append(journal, view, [event])
    return {"run_id": cfg["run_id"], "status": outcome["status"], "event_id": event["event_id"]}


def _selection_prefix(cfg, journal):
    """Return the checked log through release when only the final reply follows."""
    view = _read(journal)
    access = _get(view.state, _id(cfg, "view"), "view")
    require(access.get("extra") == _binding(cfg, view.state), "Journal access differs from plan")
    log = view.journal
    # The final trial is registered before selection closes. Its later score
    # overlaps the final dates by construction. It never influenced selection.
    # Only omit that one terminal event. Any further access or correction
    # requires the full ledger with all of the journal's conservative findings.
    prior, last = log.events[-2:]
    if not (
        last["event_id"] == _id(cfg, "event-result")
        and last["type"] == "run_recorded"
        and last["payload"]["run_id"] == cfg["run_id"]
        and last["batch"]["size"] == 1
        and prior["event_id"] == _id(cfg, "event-view")
        and prior["type"] == "holdout_viewed"
    ):
        return log
    # Use an exact verified sequence prefix. A timestamp can include both events.
    store = sibling(JOURNAL, "journal_store")
    with store.journal_lock(journal, exclusive=False):
        raw = store.read_raw(journal)
    require(store.verify_log(raw).last_hash == log.last_hash, "Journal changed during export")
    prefix = store.verify_log(raw[:-1].rsplit(b"\n", 1)[0] + b"\n")
    require(not prefix.torn and prefix.last_hash == prior["line_sha256"], "Invalid release prefix")
    return prefix


@_guard
def ledger(cfg, journal):
    log = _selection_prefix(cfg, journal)
    export = sibling(JOURNAL, "journal_export")
    io = sibling(JOURNAL, "journal_io")
    try:
        data, _ = export.build_trial_ledger(
            log,
            run_id=cfg["run_id"],
            strategy_version=cfg["strategy_version"],
            family=cfg["family_id"],
            holdout_id=cfg["holdout_id"],
            selection_id=_id(cfg, "select"),
        )
    except io.Rejected:
        return None
    return data


@_guard
def demo(cfg, journal):
    """Initialize only a new fictional journal for an example or a test."""
    require(not journal.exists(), "Use a new journal directory for the example")
    store = sibling(JOURNAL, "journal_store")
    store.init_journal(journal, "sequence-demo", "Fictional research")
    fam = {"family_id": cfg["family_id"]}
    hyp = {"hypothesis_id": cfg["hypothesis_id"]}
    content = {
        "hypothesis": "The new rule improves net returns.",
        "mechanism": "Fictional persistence after a quiet session.",
        "falsifier": "No net improvement over the comparator on untouched dates.",
        "objective": {"primary_metric": cfg["objective"], "direction": "higher_is_better"},
        "comparator": cfg["comparator"],
        "search": {
            "trial_definition": "One rule, allocation, or robustness cell per evaluation period.",
            "trial_budget": cfg["budget"]["runs"],
        },
        "evaluation_protocol": {"holdout_id": cfg["holdout_id"]},
    }
    declarations = {
        "family_declared": {**fam, "name": "Example family", "mechanism": content["mechanism"]},
        "history_scope_declared": {
            **fam,
            "trials_completeness": "complete",
            "holdout_access_completeness": "complete",
            "covers_since": cfg["periods"]["development"]["start"],
        },
        "hypothesis_declared": {**hyp, **fam, "name": "Example hypothesis"},
        "holdout_declared": {
            **hyp,
            **fam,
            "holdout_id": cfg["holdout_id"],
            "role": "holdout",
            "period": cfg["periods"]["final"],
            "data_fingerprint": {"kind": "sha256", "value": cfg["final_data_sha256"]},
        },
        "revision_declared": {**hyp, "revision_id": cfg["revision_id"], "content": content},
    }
    store.write_events(
        journal,
        [{"type": k, "payload": v} for k, v in declarations.items()],
        capture="contemporaneous",
    )
    return {"journal_id": "sequence-demo"}
