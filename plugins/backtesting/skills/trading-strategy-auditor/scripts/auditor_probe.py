"""Probe and check record builders shared by all A1-A10 evaluators."""

from __future__ import annotations

from collections import namedtuple

VERSION_TAG = "auditor 1.0.0-pr1"
NOT_IMPLEMENTED = "not implemented in " + VERSION_TAG
AUTO = "auto"

GATING = ("testability", "advancement")
CLASS_FLOOR = {"testability": "INSUFFICIENT_EVIDENCE", "advancement": "HOLD"}
FLOOR_RANK = {"HOLD": 1, "INSUFFICIENT_EVIDENCE": 2, "INVALID_BACKTEST": 3}
STATUS_RANK = {"PASS": 0, "WARN": 1, "NOT_TESTED": 2, "FAIL": 3}  # nosec B105 - status labels, not a password

# always: keep the blocker even on an optional probe that is not FAIL.
B = namedtuple(
    "B", "code floor message affected artifact_id always", defaults=("", (), None, False)
)


def make_probe(
    pid,
    cls,
    status,
    origin=None,
    *,
    observed=None,
    criterion="",
    reason="",
    blockers=AUTO,
    scope=None,
    pass_basis=None,
    needs=None,
    action="",
):
    """Build a probe record with its blockers held under the private key ``_blockers``."""
    if status not in STATUS_RANK:
        raise ValueError("bad status " + status)
    probe = {
        "id": pid,
        "class": cls,
        "status": status,
        "evidence_origin": origin,
        "observed": observed,
        "criterion": criterion,
        "reason": reason,
    }
    if scope is not None:
        probe["scope"] = scope
    if pass_basis is not None and status == "PASS":
        probe["pass_basis"] = pass_basis
    probe["_needs"] = needs
    probe["_action"] = action
    probe["_blockers"] = _resolve_blockers(pid, cls, status, reason, blockers)
    return probe


def _resolve_blockers(pid, cls, status, reason, blockers):
    if status == "PASS" or cls == "info":
        return []
    if blockers == AUTO:
        if cls not in GATING:
            return []
        return [B(f"{pid}_{status.lower()}", CLASS_FLOOR[cls], reason)]
    if blockers is None:
        return []
    items = (
        [blockers]
        if isinstance(blockers, tuple) and not isinstance(blockers[0], tuple)
        else blockers
    )
    out = []
    for item in items:
        b = item if isinstance(item, B) else B(*item)
        if cls in GATING or status == "FAIL" or b.always:
            out.append(b._replace(message=b.message or reason))
    return out


def public_probe(probe):
    return {k: v for k, v in probe.items() if not k.startswith("_")}


def _worst(probes):
    return max((p["status"] for p in probes), key=lambda s: STATUS_RANK[s])


def _aggregate_status(probes):
    """Plan 4.1: testability and advancement probes plus optional probes that emit a blocker.

    Optional probes without a blocker and info probes never change the status. With nothing
    left to aggregate the status is PASS when some probe ran, else NOT_TESTED.
    """
    counted = [p for p in probes if p["class"] in GATING or p["_blockers"]]
    if counted:
        return _worst(counted)
    ran = [p for p in probes if p["class"] != "info" and p["status"] != "NOT_TESTED"]
    return "PASS" if ran else "NOT_TESTED"


def build_check(cid, title, probes, *, artifact_refs=()):
    """Return (record, blockers, missing_evidence) for an applicable check."""
    status = _aggregate_status(probes)
    blockers = []
    for p in probes:
        for b in p["_blockers"]:
            blockers.append(blocker_record(b, cid, p["id"]))
    origins = sorted({p["evidence_origin"] for p in probes if p["evidence_origin"]})
    first_bad = next((p for p in probes if p["class"] in GATING and p["status"] != "PASS"), None)
    floor = max((b["floor"] for b in blockers), key=lambda f: FLOOR_RANK[f], default=None)
    notes = [f"{p['id']}: {p['reason']}" for p in probes if p["class"] == "info" and p["reason"]]
    if blockers:
        severity = "blocker"
    elif status in ("FAIL", "WARN", "NOT_TESTED") or any(
        p["class"] == "optional" and p["status"] in ("FAIL", "WARN") for p in probes
    ):
        severity = "warning"
    else:
        severity = "info" if notes else "none"
    record = {
        "id": cid,
        "title": title,
        "applicability": "applicable",
        "applicability_reason": "",
        "status": status,
        "evidence_origin": origins,
        "artifact_refs": list(artifact_refs),
        "observed": {p["id"]: p["observed"] for p in probes if p["observed"] is not None},
        "criterion": {p["id"]: p["criterion"] for p in probes if p["criterion"]},
        "severity": severity,
        "disposition_floor": floor,
        "reason": _check_reason(probes, first_bad, status),
        "next_action": first_bad["_action"] if first_bad else "",
        "advancement_required": any(p["class"] in GATING for p in probes),
        "notes": notes,
        "probes": [public_probe(p) for p in probes],
    }
    missing = [
        {
            "check_id": cid,
            "probe_id": p["id"],
            "class": p["class"],
            "artifact_role": p["_needs"],
            "description": p["reason"],
        }
        for p in probes
        if p["class"] in GATING and p["status"] == "NOT_TESTED"
    ]
    return record, blockers, missing


def _check_reason(probes, first_bad, status):
    if first_bad:
        return first_bad["reason"]
    if status == "PASS":
        return "all required probes passed"
    other = next((p for p in probes if p["class"] != "info" and p["status"] == status), None)
    return other["reason"] if other else "no probe could be evaluated"


def not_applicable_check(cid, title, reason):
    return {
        "id": cid,
        "title": title,
        "applicability": "not_applicable",
        "applicability_reason": reason,
        "status": "NOT_APPLICABLE",
        "evidence_origin": [],
        "artifact_refs": [],
        "observed": {},
        "criterion": {},
        "severity": "none",
        "disposition_floor": None,
        "reason": reason,
        "next_action": "",
        "advancement_required": False,
        "notes": [],
        "probes": [],
    }


def blocker_record(b, check_id=None, probe_id=None):
    return {
        "code": b.code,
        "check_id": check_id,
        "probe_id": probe_id,
        "floor": b.floor,
        "message": b.message,
        "artifact_id": b.artifact_id,
        "affected": list(b.affected),
    }
