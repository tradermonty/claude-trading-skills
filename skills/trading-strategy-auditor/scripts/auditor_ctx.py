"""Evaluation context shared by the check evaluators."""

from __future__ import annotations

from auditor_probe import CLASS_FLOOR, GATING, NOT_IMPLEMENTED, B, make_probe

MIN_ALIGNED_DAYS = 126


class SeriesRes:
    """A processed series: metadata, artifact result, probes, window and metrics."""

    def __init__(self, meta, artifact):
        self.meta = meta
        self.artifact = artifact
        self.probes = []
        self.rows = None
        self.window = None
        self.metrics = None
        self.data = None

    @property
    def id(self):
        return self.meta["id"]

    @property
    def own_failures(self):
        return [p["id"] for p in self.probes if p["status"] == "FAIL"]

    @property
    def artifact_ok(self):
        return self.artifact is not None and self.artifact["status"] != "quarantined"

    @property
    def covered(self):
        return any(p["id"] == "coverage" and p["status"] == "PASS" for p in self.probes)

    @property
    def usable(self):
        return (
            self.artifact_ok
            and self.window is not None
            and not self.own_failures
            and self.covered
            and self.metrics is not None
        )

    def why_unusable(self):
        if self.artifact is None:
            return "artifact missing"
        if not self.artifact_ok:
            return "artifact quarantined: " + ",".join(self.artifact["reasons"])
        if self.own_failures:
            return "series probes failed: " + ",".join(self.own_failures)
        if not self.covered:
            return "series does not cover the claim period (or no calendar)"
        return "series window unavailable"


class Ctx:
    """Everything the evaluators need; populated by the pipeline."""

    def __init__(self, manifest):
        self.m = manifest
        self.claim = manifest["claim"]
        self.valid = not manifest["errors"]
        self.tol = self.claim["tolerances"] if self.claim else {}
        self.cal = None
        self.cal_state = "missing"
        self.cal_artifact = None
        self.explained = set()
        self.artifacts = {}
        self.series = {}
        self.strategy = None
        self.comparator = None
        self.pairs = {}
        self.fills = None
        self.episodes = None
        self.distributions = None
        self.requested_mode = manifest["requested_mode"]
        self.achieved_mode = "quick_review"

    @property
    def P(self):
        return self.cal.periods_per_year if self.cal else 252

    @property
    def currency(self):
        units = self.claim.get("units") if self.claim else None
        return units["currency"] if units else None

    def cls(self, check_id, base):
        """Promote optional probes of checks named in required_checks (never demote)."""
        if base == "optional" and check_id in (self.claim or {}).get("required_checks", []):
            return "advancement"
        return base

    def ids_with_role(self, *roles):
        return sorted(a["id"] for a in self.m["artifacts"] if a["role"] in roles)

    def pending(self, cid, pid, base_cls, *, ids, label, needs, absent, action="", adapter=False):
        """A probe that depends on an importer not shipped in this version."""
        cls = self.cls(cid, base_cls)
        floor = CLASS_FLOOR[cls] if cls in GATING else "HOLD"
        if ids:
            what = "adapter" if adapter else "importer"
            reason = f"{label} {what} {NOT_IMPLEMENTED}; artifact hash-checked only"
            blockers = [
                B(
                    "adapter_not_implemented" if adapter else "importer_not_implemented",
                    floor,
                    reason,
                    (),
                    i,
                    True,
                )
                for i in ids
            ]
            return make_probe(
                pid, cls, "NOT_TESTED", reason=reason, blockers=blockers, action=action
            )
        return make_probe(
            pid,
            cls,
            "NOT_TESTED",
            reason=f"no {absent} supplied; its importer is {NOT_IMPLEMENTED}",
            needs=needs,
            action=action,
        )

    def aligned(self, a, b):
        """Aligned daily return lists for two usable series, or None."""
        from auditor_series import window_returns

        if a is None or b is None or not a.usable or not b.usable:
            return None
        ok = self.pairs.get((a.id, b.id)) or self.pairs.get((b.id, a.id))
        if ok is None or not ok[0]:
            return None
        return a.window["dates"], window_returns(a.window), window_returns(b.window)
