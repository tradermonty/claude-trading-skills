"""Synthetic fixture builder. Hashes are computed at build time, never stored as literals."""

from __future__ import annotations

import copy
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path

RUN_ID = "run-unit-001"
START = date(2024, 1, 2)
END = date(2024, 12, 31)


def weekdays(start=START, end=END):
    out, cur = [], start
    while cur <= end:
        if cur.weekday() < 5:
            out.append(cur)
        cur += timedelta(days=1)
    return out


def nav_path(dates, seed, mu=0.0004, sigma=0.008, start_nav=100.0):
    rng = random.Random(seed)
    navs, nav = [], start_nav
    for i, _d in enumerate(dates):
        if i > 0:
            nav = nav * (1.0 + rng.gauss(mu, sigma))
        navs.append(nav)
    return navs


def nav_csv(dates, navs, header="date,nav", turnover=None):
    if turnover is not None:
        header = header + ",turnover"
        lines = [header] + [
            f"{d.isoformat()},{n!r},{t!r}" for d, n, t in zip(dates, navs, turnover)
        ]
    else:
        lines = [header] + [f"{d.isoformat()},{n!r}" for d, n in zip(dates, navs)]
    return "\n".join(lines) + "\n"


def returns_csv(dates, rets):
    lines = ["date,net_return"] + [f"{d.isoformat()},{r!r}" for d, r in zip(dates, rets)]
    return "\n".join(lines) + "\n"


def sha(text):
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()


def base_claim(**over):
    claim = {
        "strategy": {"name": "Demo Timing Model", "version": "1.0.0"},
        "ticket_id": None,
        "goal": "return",
        "claim_scope": "standalone",
        "primary_metric": {"name": "cagr", "direction": "higher_is_better"},
        "comparator_series_id": "benchmark",
        "benchmark": "Synthetic Index",
        "units": {"return_unit": "decimal", "currency": "USD"},
        "period": {"start": START.isoformat(), "end": END.isoformat()},
        "universe": {
            "kind": "single_instrument",
            "name": "SYNTH",
            "justification": "synthetic single instrument for tests",
        },
        "trading_clock": {
            "timezone": "America/New_York",
            "observation_time": "close",
            "decision_time": "close",
            "execution": "next_session_open",
            "execution_lag_sessions": 1,
        },
        "costs": {
            "basis": "net",
            "description": "fees included in net NAV",
            "commission_bps": 1,
            "slippage_bps": 2,
        },
        "risk_limits": {"max_drawdown": None},
        "decision_inputs": ["close_price"],
        "has_ml_component": False,
        "selection_adjusted": False,
        "rule_frozen": True,
        "decision_criteria": {
            "min_worthwhile_improvement": 0.01,
            "resamples": 500,
            "stop_rules": [],
        },
        "required_checks": [],
        "reported_metrics": [],
        "provenance": {
            "primary_metric": {"fixed_before_testing": True},
            "min_worthwhile_improvement": {"fixed_before_testing": True},
            "comparator_series_id": {"fixed_before_testing": True},
            "stop_rules": {"fixed_before_testing": True},
            "risk_limits": {"fixed_before_testing": True},
            "stress_windows": {"fixed_before_testing": True},
        },
    }
    claim.update(over)
    return claim


class Case:
    """A manifest plus the files it declares, written under a directory."""

    def __init__(self, root: Path, claim=None, mode="standard_audit"):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest = {
            "schema": "trading_strategy_audit_manifest",
            "schema_version": "1.0",
            "run_id": RUN_ID,
            "requested_mode": mode,
            "as_of": "2025-01-15",
            "claim": claim or base_claim(),
            "calendar": {"kind": "weekdays", "holidays": []},
            "artifacts": [],
            "series": [],
            "stress_windows": [],
            "trial_history": None,
            "fills": None,
            "episodes": None,
            "distributions": None,
            "upstream_evidence": [],
            "full_audit_evidence": None,
        }

    def add_file(self, art_id, role, name, text, scope=None, declared_sha=None, **kw):
        data = text.encode("utf-8") if isinstance(text, str) else text
        (self.root / name).write_bytes(data)
        self.manifest["artifacts"] = [a for a in self.manifest["artifacts"] if a["id"] != art_id]
        entry = {
            "id": art_id,
            "path": name,
            "sha256": declared_sha or sha(data),
            "producer": "unit-test",
            "producer_version": None,
            "role": role,
            "scope": scope if scope is not None else {"run_id": RUN_ID},
        }
        entry.update(kw)
        self.manifest["artifacts"].append(entry)
        return entry

    def add_series(self, sid, role, dates, navs, turnover=None, **kw):
        art_id = f"art-{sid}"
        self.manifest["series"] = [x for x in self.manifest["series"] if x["id"] != sid]
        self.add_file(art_id, "series_csv", f"{sid}.csv", nav_csv(dates, navs, turnover=turnover))
        meta = {
            "id": sid,
            "artifact_id": art_id,
            "role": role,
            "value_column": "nav",
            "currency": "USD",
            "flow_treatment": "none",
            "basis": "net",
            "total_return": True,
        }
        meta.update(kw)
        self.manifest["series"].append(meta)
        return meta

    def write(self):
        path = self.root / "manifest.json"
        path.write_text(json.dumps(self.manifest, indent=2, sort_keys=True) + "\n")
        return path


def standard_case(root, claim_over=None, mode="standard_audit", strat_seed=11, bench_seed=12):
    claim = base_claim()
    if claim_over:
        claim.update(claim_over)
    case = Case(root, claim, mode)
    dates = weekdays()
    case.add_series("strategy", "strategy", dates, nav_path(dates, strat_seed, mu=0.0006))
    case.add_series("benchmark", "benchmark", dates, nav_path(dates, bench_seed))
    return case


def clone(manifest):
    return copy.deepcopy(manifest)


def run_cli(manifest_path, out_dir):
    """Run the real CLI entry point. Returns (exit_code, report_dict_or_None, out_subdir)."""
    import audit

    code = audit.main(["--manifest", str(manifest_path), "--output-dir", str(out_dir)])
    subdirs = (
        sorted(Path(out_dir).glob("trading_strategy_audit_*")) if Path(out_dir).exists() else []
    )
    if code != 0 or not subdirs:
        return code, None, None
    report = json.loads((subdirs[0] / "audit.json").read_text(encoding="utf-8"))
    return code, report, subdirs[0]


def probe_of(report, check_id, probe_id):
    check = next(c for c in report["checks"] if c["id"] == check_id)
    return next(p for p in check["probes"] if p["id"] == probe_id)


def blocker_codes(report):
    return [b["code"] for b in report["blocking_reasons"]]
