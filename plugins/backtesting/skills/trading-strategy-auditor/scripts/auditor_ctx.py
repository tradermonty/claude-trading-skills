"""Evaluation context shared by the check evaluators."""

from __future__ import annotations

MIN_ALIGNED_DAYS = 126
MIN_STRESS_DAYS = 5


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
        self.fills_all = None
        self.fills_excluded = 0
        self.rows_excluded = {}
        self.episodes = None
        self.distributions = None
        self.imports = None
        self.cache = {}
        self.stopping_guidance = None
        self.improvement_ruled_out = False
        self.requested_mode = manifest["requested_mode"]
        self.achieved_mode = "quick_review"

    @property
    def cutoff_end(self):
        """Last date evidence may use: the claim period end, or the as_of cut-off if earlier."""
        end, as_of = self.claim["period"]["end"], self.m.get("as_of")
        return min(end, as_of) if as_of is not None else end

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

    def aligned(self, a, b):
        """Aligned daily return lists for two usable series, or None."""
        from auditor_series import window_returns

        if a is None or b is None or not a.usable or not b.usable:
            return None
        ok = self.pairs.get((a.id, b.id)) or self.pairs.get((b.id, a.id))
        if ok is None or not ok[0]:
            return None
        return a.window["dates"], window_returns(a.window), window_returns(b.window)
