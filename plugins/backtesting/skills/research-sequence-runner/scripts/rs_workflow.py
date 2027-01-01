"""A fixed six-stage workflow. No plan-supplied code or network services."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import rs_journal
from rs_audit import audit, build_manifest
from rs_common import read, require, save, write
from rs_explore import explore
from rs_final import DENIED, freeze, request, verify
from rs_plan import STAGES, check_inputs, journal_pin, plan
from rs_store import State, exclusive
from rs_validate import validate


def _empty(state):
    return any(
        s in state.done and not state.saved[s]["candidates"] for s in ("explore", "validate")
    )


def _failed(state):
    return "evaluate" in state.done and state.saved["evaluate"]["status"] == "failed"


def _blocked(state):
    return _empty(state) or _failed(state) or not state.stage


def _outcome(state):
    if _empty(state):
        return "NO_SURVIVORS", "Stop. Keep the final period sealed."
    if _failed(state):
        return "FINAL_FAILED", "Stop. Preserve the failed run. No replacement candidate."
    if not state.stage:
        if state.saved["audit"]["human_review"]:
            return "AUDITED", "Human review with forward-test-designer may be requested."
        return "AUDITED", "Review the auditor's blockers and missing evidence."
    if state.phase == "STARTED" and not (state.root / (state.stage + ".json")).exists():
        return "RECONCILIATION_REQUIRED", "Reconcile interrupted work. No automatic redispatch."
    if state.phase == "RELEASED" and (state.root / "evaluate.json").exists():
        return "IN_PROGRESS", "Resume to verify the saved final reply without another dispatch."
    if state.phase == "WAITING_FOR_INPUT":
        return "WAITING_FOR_INPUT", "Supply --replies for validation-requests.json."
    if state.stage == "evaluate" and state.phase != "READY":
        if state.phase == "RELEASED":
            return "WAITING_FOR_INPUT", "Supply --result for the existing request.json."
        if state.phase == "RELEASING" and rs_journal.has_view(state.cfg, state.journal):
            return (
                "RECONCILIATION_REQUIRED",
                "The view is recorded. Reconcile access without another release.",
            )
        return (
            "WAITING_FOR_RELEASE",
            "Review freeze.json. Explicitly release its claim_sha256 once.",
        )
    if not state.done and not state.events:
        return "PLANNED", "Run the sequence with the original inputs and journal."
    return "IN_PROGRESS", "Resume the same directory."


def report(state):
    status, action = _outcome(state)
    cfg, data = state.cfg, state.saved
    counts = {s: len(data[s]["candidates"]) for s in ("explore", "validate") if s in data}
    used = sum(data[s]["runs"] for s in counts)
    released = any(row["phase"] == "RELEASED" for row in state.events)
    viewed = released or (state.phase == "RELEASING" and rs_journal.has_view(cfg, state.journal))
    output = {
        "schema": "research_sequence_status",
        "schema_version": "1.0",
        "execution_id": cfg["execution_id"],
        "plan_sha256": cfg["plan_sha256"],
        "status": status,
        "completed": state.done,
        "stages": cfg["stages"],
        "route": cfg["route"],
        "periods": cfg["periods"],
        "next_stage": None if _blocked(state) else state.stage,
        "next_action": action,
        "decisions": {k: len(data[k]["decisions"]) for k in counts},
        "candidates": counts,
        "charged_runs": used + int(viewed),
        "budget": cfg["budget"],
        "holdout_viewed": viewed,
        "trade_authorization": DENIED,
    }
    if "freeze" in data:
        output.update(
            candidate_id=data["freeze"]["candidate_id"], claim_sha256=data["freeze"]["claim_sha256"]
        )
    if "audit" in data:
        output.update(data["audit"])
        if journal_pin(state.journal) != data["audit"]["audit_journal_pin"]:
            output.update(journal_advanced=True, human_review=False)
            action = "Journal advanced after this audit. Reconcile subsequent events before review."
            output["next_action"] = action
    lines = [
        "# Research sequence",
        "",
        f"**{status}** · {cfg['execution_id']}",
        "",
        action,
        "",
        f"Charged runs {output['charged_runs']} / {cfg['budget']['runs']}. Final access recorded here: {viewed}.",
        "",
        "| Stage | State | Candidates |",
        "|---|---|---:|",
    ]
    for step in STAGES:
        label = (
            "complete"
            if step in state.done
            else "pending"
            if step == output["next_stage"]
            else "not run"
        )
        lines.append(f"| {step} | {label} | {counts.get(step, '')} |")
    if "audit" in data:
        lines.extend(["", "## Audit", "", output["disposition"], ""])
        for item in output["blocking_reasons"] + output["missing_evidence"]:
            lines.append(
                "- " + str(item.get("code") or item.get("probe_id") or item.get("check_id"))
            )
        lines.extend(["", "See audit/audit.json for the complete findings."])
    lines.extend(
        [
            "",
            "See decisions.jsonl for exclusions, missing results and transition receipts.",
            "",
            DENIED,
            "",
        ]
    )
    save(state.root / "report.md", "\n".join(lines).encode())
    write(state.root / "status.json", output)
    return output


def _validation(state, replies):
    cfg, root = state.cfg, state.root
    out = root / "validate"
    if replies is None:
        return validate(cfg, root / "inputs", out, state.saved["explore"])
    with TemporaryDirectory(dir=root) as tmp:
        directory = Path(tmp)
        check_inputs(cfg, root / "inputs", directory)
        write(directory / "replies.json", replies)
        write(out / "replies.json", replies)
        return validate(cfg, directory, out, state.saved["explore"])


def _develop(state, replies):
    step, root, cfg = state.stage, state.root, state.cfg
    if state.phase == "WAITING_FOR_INPUT" and replies is None:
        return False
    if replies is not None:
        replies = read(replies)
        requests = read(root / "validation-requests.json")["requests"]
        require(
            isinstance(replies, dict)
            and replies.keys() == requests.keys()
            and all(isinstance(rows, list) for rows in replies.values()),
            "Supply validation arrays for the requested studies",
        )
    state.append("STARTED")
    if step == "explore":
        result = explore(cfg, root / "inputs", root / step)
    else:
        result = _validation(state, replies)
    if result.get("waiting"):
        path = root / "validation-requests.json"
        write(path, result["request"])
        state.append("WAITING_FOR_INPUT", path)
        return False
    total = result["runs"] + state.saved.get("explore", {}).get("runs", 0)
    require(total + 1 <= cfg["budget"]["runs"], "Run budget exhausted")
    require(len(result["candidates"]) <= cfg["budget"]["candidates"], "Candidate budget exhausted")
    state.save_result(result)
    return True


def _winner(state):
    return state.saved["validate"]["candidates"][0]


def _verified_final(state, raw):
    measured = verify(read(state.root / "request.json"), raw)
    if measured["evidence"]:
        # Validate the full bundle before publishing a receipt or scoring the
        # trial. The journal ledger is only available after acknowledgement.
        with TemporaryDirectory(dir=state.root) as tmp:
            build_manifest(state.cfg, _winner(state), measured, None, Path(tmp))
    return measured


def _evaluate(state, release, result):
    path = state.root / "request.json"
    if state.phase == "RELEASED":
        if result is None:
            return False
        state.save_result(_verified_final(state, read(result)))
        return True
    if release is None:
        return False
    frozen = state.saved["freeze"]
    require(frozen["claim_sha256"] == release, "Expected the exact frozen claim digest")
    require(not path.exists() and not path.is_symlink(), "Existing request requires reconciliation")
    require(
        not rs_journal.has_view(state.cfg, state.journal), "Reconcile the existing holdout view"
    )
    if state.phase != "RELEASING":
        state.append("RELEASING")
    view = rs_journal.release(state.cfg, state.journal)
    write(path, request(frozen, view))
    state.append("RELEASED", path)
    return False


def _acknowledge(state):
    stage, result = state.stage, state.saved[state.stage]
    ack = None
    if stage in ("explore", "validate"):
        ack = rs_journal.record(state.cfg, state.journal, stage, result)
    if stage == "evaluate":
        ack = rs_journal.finish(state.cfg, state.journal, _winner(state), result)
    state.complete(ack)


def _advance(state, release, result, replies):
    cfg, step, root = state.cfg, state.stage, state.root
    if state.phase == "READY":
        _acknowledge(state)
    elif (root / (step + ".json")).exists():
        # Atomic result published immediately before an interruption.
        if step == "evaluate":
            require(state.phase == "RELEASED", "No pending final request")
            pending = state._receipt(step)
            raw = dict(pending)
            if raw["status"] == "completed":
                raw.pop("sharpe")
                raw["metrics"] = raw.pop("reported_metrics")
                raw["result_sha256"] = raw.pop("source_sha256")
            require(pending == _verified_final(state, raw), "Invalid saved final reply")
        state.accept_pending()
    elif state.phase == "STARTED":
        return False
    elif step == "register":
        state.save_result(rs_journal.register(cfg, state.journal))
    elif step in ("explore", "validate"):
        return _develop(state, replies)
    elif step == "freeze":
        winner = _winner(state)
        trial = rs_journal.freeze(cfg, state.journal, winner)
        state.save_result(freeze(cfg, winner, trial))
    elif step == "evaluate":
        return _evaluate(state, release, result)
    else:
        # A journal append between the A6 read and a recovered DONE event must
        # still invalidate the human handoff for this exact audit.
        prefix = journal_pin(state.journal)
        ledger = rs_journal.ledger(cfg, state.journal)
        summary = audit(cfg, _winner(state), state.saved["evaluate"], ledger, root / "audit")
        state.save_result({**summary, "audit_journal_pin": prefix})
    return True


def _options(state, release, result, replies):
    require(sum(x is not None for x in (release, result, replies)) <= 1, "Supply only one handoff")
    if release is not None:
        require(
            state.stage == "evaluate" and state.phase in ("DONE", "RELEASING"),
            "Release is not permitted",
        )
    if result is not None:
        require(
            state.phase == "RELEASED" and not (state.root / "evaluate.json").exists(),
            "No pending final request",
        )
    if replies is not None:
        require(state.phase == "WAITING_FOR_INPUT", "No pending validation requests")


def dispatch(
    command, root, *, sequence=None, journal=None, release=None, result=None, replies=None
):
    require(not root.is_symlink(), "Unsafe work directory")
    root = root.resolve()
    if command == "plan":
        plan(sequence, journal, root)
    with exclusive(root):
        state = State(root)
        if command in ("plan", "status"):
            return report(state)
        require(command in ("run", "resume"), "Unknown command")
        if command == "run":
            require(not state.events, "Use resume for an existing execution")
        _options(state, release, result, replies)
        # Every iteration either commits a checkpoint or stops at a boundary.
        while not _blocked(state):
            if not _advance(state, release, result, replies):
                break
            # Never carry an option forward across a stage boundary.
            release = result = replies = None
        return report(state)
