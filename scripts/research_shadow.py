#!/usr/bin/env python3
"""Compare a cumulative local observation snapshot with one registered research plan."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

if __package__:
    from .shadow_sessions import reconcile, validate_timestamp
else:
    from shadow_sessions import reconcile, validate_timestamp

# The standalone skill uses sibling imports. Reuse its validators and decision rules.
sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/forward-test-designer/scripts")
)
try:
    from forward_inputs import SHA, check_design, check_plan, day, digest, load, require
    from forward_plan import journal_event
    from forward_review import make_review
finally:
    sys.path.pop(0)


def fields(data, names, where):
    require(isinstance(data, dict) and set(data) == set(names.split()), f"invalid {where} fields")


def _calendar(calendar, start, deadline):
    require(isinstance(calendar, list) and calendar, "expected the full nonempty calendar")
    last = None
    for row in calendar:
        fields(row, "date due_at", "calendar")
        session = day(row["date"], "calendar date")
        require(start <= session < deadline, "session outside the plan window")
        require(last is None or last < session, "calendar must be unique and ordered")
        validate_timestamp(row["due_at"])
        due = day(row["due_at"][:10], "due date")
        require((due - session).days in (0, 1), "due time must be on the session or following day")
        last = session


def _audit(audit, design):
    require(
        audit["schema"] == "trading_strategy_audit_report"
        and audit["schema_version"] == "1.0"
        and audit["trade_authorization"] == "NOT_AUTHORIZED"
        and audit["disposition"] == "SHADOW_REVIEW_CANDIDATE"
        and audit["blocking_reasons"] == []
        and not audit.get("manifest_errors"),
        "audit is blocked or ineligible for shadow review",
    )
    claims = audit["claims"]
    require(
        claims["rule_frozen"] is True
        and claims["strategy"]["version"] == design["strategy_version"]
        and day(claims["period"]["end"], "audit period") < day(design["observation_start"], "start")
        and SHA.fullmatch(audit["manifest"]["sha256"])
        and isinstance(audit["run_id"], str)
        and audit["run_id"].strip(),
        "audit identity, period or frozen strategy does not match",
    )


def _registration(plan, audit, registration):
    check_plan(plan)
    design = plan["design"]
    check_design(design)
    require(plan["design_sha256"] == digest(design), "design hash mismatch")
    require(plan["authorization"] == "RESEARCH_ONLY" and plan["looks"], "no research looks")
    require(
        plan["timing"]["label"] == "PROSPECTIVE"
        and not design["outcomes_seen"]
        and not any(
            p["used_for_selection"] and p["end"] >= design["observation_start"]
            for p in design["history"]["periods"]
        ),
        "retrospective or in-progress amendment requires separate human review",
    )
    _audit(audit, design)
    fields(registration, "calendar note approval", "registration")
    calendar, note, approval = (registration[k] for k in ("calendar", "note", "approval"))
    start = day(design["observation_start"], "start")
    deadline = start + timedelta(weeks=design["sampling"]["max_weeks"])
    _calendar(calendar, start, deadline)
    require(note["capture"] == "contemporaneous", "retrospective journal import")
    for key, value in journal_event(plan).items():
        require(note[key] == value, f"journal note {key} mismatch")
    fields(
        approval,
        "decision reviewer recorded_at audit_sha256 plan_sha256 calendar_sha256",
        "approval",
    )
    require(
        approval["decision"] == "observe_only"
        and isinstance(approval["reviewer"], str)
        and approval["reviewer"].strip(),
        "explicit human observation approval required",
    )
    require(
        approval["audit_sha256"] == digest(audit)
        and approval["calendar_sha256"] == digest(calendar)
        and approval["plan_sha256"] == plan["plan_sha256"],
        "approval does not bind these inputs",
    )
    registered, approved = note["recorded_at"], approval["recorded_at"]
    validate_timestamp(registered)
    validate_timestamp(approved)
    require(
        design["prepared_on"] <= registered[:10]
        and audit["claims"]["period"]["end"] <= approved[:10]
        and registered <= approved
        and approved[:10] < start.isoformat(),
        "retrospective or out-of-order registration",
    )
    return deadline


def _verify_reports(path, summary):
    """A retry must not return a missing or edited report as a successful run."""

    def verified_rows(name, key):
        rows = json.loads((path / f"{name}.json").read_text(encoding="utf-8"))
        require(digest(rows) == summary[key], f"damaged {name} report")
        return rows

    verified_rows("sessions", "session_log_sha256")
    incidents = verified_rows("exceptions", "exceptions_sha256")
    require(load(path / "journal-note.json") == _note(summary), "damaged journal note")
    require(
        (path / "summary.md").read_text(encoding="utf-8") == _render(summary),
        "damaged summary report",
    )
    return incidents


def _history(root):
    """Only complete, sequential directories participate in the chain."""
    require(not root.is_symlink(), "use a dedicated local directory")
    history, incidents = [], []
    if not root.exists():
        return history, incidents
    previous = None
    for path in sorted(root.iterdir()):
        if path.name.startswith(".staging-"):
            continue
        # Finder may write metadata alongside snapshots. Keep enforcing the
        # dedicated directory rule for links, directories and other files.
        if (
            (path.name == ".DS_Store" or path.name.startswith("._"))
            and not path.is_symlink()
            and path.is_file()
        ):
            continue
        require(
            path.name == f"{len(history) + 1:06d}" and path.is_dir() and not path.is_symlink(),
            f"expected an unbroken review history in a dedicated directory, found {path.name!r}",
        )
        summary = load(path / "summary.json")
        fingerprint = summary.pop("summary_sha256")
        require(
            digest(summary) == fingerprint and summary["previous_summary_sha256"] == previous,
            "damaged review history",
        )
        summary["summary_sha256"] = fingerprint
        incidents = _verify_reports(path, summary)
        history.append((path, summary))
        previous = fingerprint
    return history, incidents


def _snapshot(observations):
    # Fingerprint each session after duplicate validation. A retry has no new information.
    return {row["date"]: digest(row) for row in observations if row["mode"] == "formal"}


def _with_outcomes_pending(row, pending):
    # Only an open signal may acquire an outcome after its original look.
    result = row.copy()
    for key in ("expected", "observed"):
        rows = []
        for record in row[key]["records"]:
            if record[0] in pending[key] and record[3] == "closed":
                record = [*record[:3], "open", None]
            rows.append(record)
        result[key] = {**row[key], "records": rows}
    return digest(result)


def _before_repair(row, disputed, tested):
    """Undo only disputed closing values to check the entire prior session fingerprint."""
    original = row.copy()
    for side in ("expected", "observed"):
        records = []
        for record in row[side]["records"]:
            issue = disputed.get((row["date"], record[0]))
            if (
                issue
                and record[3] == "closed"
                and record[2] not in tested
                and issue[side] is not None
            ):
                record = [*record[:4], issue[side]]
            records.append(record)
        original[side] = {**row[side], "records": records}
    return original


def _prior(data, previous, fingerprints, prior_incidents):
    reason = data["correction_reason"]
    require(
        reason is None or (isinstance(reason, str) and 0 < len(reason.strip()) <= 500),
        "invalid correction reason",
    )
    if previous is None:
        require(data["previous_summary_sha256"] is None, "missing prior history")
        return 0
    require(data["previous_summary_sha256"] == previous["summary_sha256"], "stale review head")
    require(digest(data["registration"]) == previous["registration_sha256"], "registration changed")
    require(data["as_of"] >= previous["as_of"], "review cutoff moved backwards")
    require(
        previous["research_state"] in ("KEEP_COLLECTING", "REPAIR_DATA"),
        "test stopped, requires separate human review",
    )
    old = previous["session_sha256"]
    require(old.keys() <= fingerprints.keys(), "cannot remove recorded sessions")
    protected = previous["tested_through"]
    pending = {side: set(ids) for side, ids in previous["pending_signals"].items()}
    tested = set(previous["tested_events"])
    disputed = {
        (issue["date"], issue["signal_id"]): issue
        for issue in prior_incidents
        if issue["field"] == "outcome" and previous["research_state"] == "REPAIR_DATA"
    }
    for row in data["observations"]:
        date = row["date"]
        if row["mode"] != "formal" or old.get(date) == fingerprints[date]:
            continue
        if protected and date > protected:
            require(
                not any(r[2] in tested for r in row["observed"]["records"]),
                "cannot reopen an event already used at a statistical look",
            )
        if old.get(date) == _with_outcomes_pending(row, pending):
            require(data["as_of"] > previous["as_of"], "new outcomes require a later cutoff")
            continue
        if protected and date <= protected:
            # A signal open at the last look may have closed with conflicting
            # values since then. All other evidence must still match exactly.
            original = _before_repair(row, disputed, tested)
            if old.get(date) != digest(original):
                require(
                    old.get(date) == _with_outcomes_pending(original, pending),
                    "cannot revise evidence after a statistical look",
                )
                require(data["as_of"] > previous["as_of"], "new outcomes require a later cutoff")
        if date in old or row["recorded_at"] <= previous["as_of"]:
            require(reason, "provide a correction reason for changed or backfilled evidence")
    if data["as_of"] == previous["as_of"]:
        require(reason, "provide a correction reason at the same cutoff")
    return previous["looks_tested"]


def _summary(data, previous, fingerprint, prior_incidents):
    plan = data["plan"]
    design = plan["design"]
    registration = data["registration"]
    deadline = _registration(plan, data["audit"], registration)
    sessions, incidents, records = reconcile(
        registration["calendar"],
        data["observations"],
        data["as_of"],
        plan["plan_sha256"],
        design["revision_id"],
    )
    hashes = _snapshot(data["observations"])
    looks = _prior(data, previous, hashes, prior_incidents)
    # A next-day filing deadline can leave sessions awaiting evidence at the cutoff.
    waiting = [
        row["date"]
        for row in registration["calendar"]
        if row["date"] <= data["as_of"][:10]
        and row["due_at"] > data["as_of"]
        and row["date"] not in hashes
    ]
    review = make_review(
        plan,
        {
            "schema": "forward_test_review/1.0",
            "plan_sha256": plan["plan_sha256"],
            "as_of": data["as_of"][:10],
            "looks_tested": looks,
            "records": records,
            "metrics": data["metrics"],
        },
        incomplete_sessions=bool(incidents),
        pending_sessions=bool(waiting),
    )
    tested = (previous or {}).get("tested_events", [])
    if review["test"]:
        open_events = {r[2] for r in records if r[3] == "open"}
        tested = sorted({r[2] for r in records if r[3] == "closed"} - open_events)
    summary = {
        "schema": "research_shadow_summary/1.0",
        "as_of": data["as_of"],
        "input_sha256": fingerprint,
        "registration_sha256": digest(registration),
        "audit_run_id": data["audit"]["run_id"],
        "plan_sha256": plan["plan_sha256"],
        "revision_id": design["revision_id"],
        "strategy_version": design["strategy_version"],
        "data_version": design["data_version"],
        "amends": plan["amends"],
        "previous_summary_sha256": data["previous_summary_sha256"],
        "correction_reason": data["correction_reason"],
        "session_sha256": hashes,
        "session_log_sha256": digest(sessions),
        "tested_events": tested,
        "pending_signals": {
            side: sorted(
                {
                    r[0]
                    for row in data["observations"]
                    if row["mode"] == "formal"
                    for r in row[side]["records"]
                    if r[3] == "open"
                }
            )
            for side in ("expected", "observed")
        },
        "pending_sessions": waiting,
        "tested_through": data["as_of"][:10]
        if review["test"]
        else (previous or {}).get("tested_through"),
        "intended_start": design["observation_start"],
        "deadline_exclusive": deadline.isoformat(),
        "actual_start": next((s["date"] for s in sessions if s["recorded_at"]), None),
        "expected_sessions": len(sessions) + len(waiting),
        "complete_sessions": sum(s["status"] == "complete" for s in sessions),
        "eligible_signals": review["coverage"]["eligible_signals"],
        "independent_events": review["independent_events"],
        "first_discrepancy": incidents[0] if incidents else None,
        "incident_count": len(incidents),
        "exceptions_sha256": digest(incidents),
        "research_state": review["research_state"],
        "operating_state": review["operating_state"],
        "looks_tested": review["looks_tested"],
        "review": review,
        "trade_authorization": "NOT_AUTHORIZED",
    }
    summary["summary_sha256"] = digest(summary)
    return summary, sessions, incidents


def _note(summary):
    pin = summary["summary_sha256"]
    return {
        "type": "note",
        "source": {
            "kind": "manual_entry",
            "tool": "research-shadow-monitoring",
            "tool_version": "1.0",
        },
        "payload": {
            "note_id": f"shadow-{pin[:24]}",
            "target_id": summary["revision_id"],
            "text": f"Shadow review {summary['as_of']} {summary['research_state']}. "
            f"Operating objectives {summary['operating_state']}. "
            f"Unresolved incidents {summary['incident_count']}. Research only.",
            "extra": {
                key: summary[key]
                for key in (
                    "plan_sha256",
                    "summary_sha256",
                    "previous_summary_sha256",
                    "looks_tested",
                    "exceptions_sha256",
                    "incident_count",
                    "correction_reason",
                    "amends",
                )
            },
        },
    }


def _render(s):
    first = s["first_discrepancy"]
    message = f"{first['date']} ({first['field']}). {first['next_check']}" if first else "None"
    test = s["review"]["test"]
    result = f"Look {test['look']} returned {test['decision']}." if test else "No test performed."
    return "\n".join(
        [
            f"# Research shadow review · {s['as_of']}",
            "",
            "Research only. Paper and live trading are not authorized.",
            "",
            f"- Research decision **{s['research_state']}**. {result}",
            f"- Operating objectives **{s['operating_state']}**.",
            f"- Planned start {s['intended_start']}. First formal observation {s['actual_start'] or 'pending'}.",
            f"- Complete sessions {s['complete_sessions']} of {s['expected_sessions']}. "
            f"Signal records {s['eligible_signals']}. Independent events {s['independent_events']}.",
            f"- Awaiting the reporting deadline {len(s['pending_sessions'])}.",
            f"- Looks used {s['looks_tested']}. Exclusive deadline {s['deadline_exclusive']}.",
            f"- Unresolved incidents {s['incident_count']}. First discrepancy · {message}",
            "",
            "Review exceptions.json and summary.json before appending the journal note.",
            "",
        ]
    )


def run(data, root):
    """Write one immutable snapshot. Concurrent writers contend for the same next directory."""
    fields(
        data,
        "schema audit plan registration as_of metrics observations correction_reason "
        "previous_summary_sha256",
        "manifest",
    )
    require(data["schema"] == "research_shadow/1.0", "unknown research shadow schema")
    validate_timestamp(data["as_of"])
    require(data["as_of"].endswith("T23:59:59Z"), "use a completed UTC day at 23:59:59Z")
    fingerprint = digest(data)
    history, prior_incidents = _history(root)
    for path, old in history:
        if old["input_sha256"] == fingerprint:
            return path
    previous = history[-1][1] if history else None
    summary, sessions, incidents = _summary(data, previous, fingerprint, prior_incidents)
    destination = root / f"{len(history) + 1:06d}"
    root.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=root) as temp:
        stage = Path(temp)
        for name, value in (
            ("summary.json", summary),
            ("sessions.json", sessions),
            ("exceptions.json", incidents),
            ("journal-note.json", _note(summary)),
        ):
            (stage / name).write_text(
                json.dumps(value, allow_nan=False, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        (stage / "summary.md").write_text(_render(summary), encoding="utf-8", newline="\n")
        stage.rename(destination)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(run(load(args.manifest), args.output_dir.absolute()))
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        print(f"research-shadow: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
