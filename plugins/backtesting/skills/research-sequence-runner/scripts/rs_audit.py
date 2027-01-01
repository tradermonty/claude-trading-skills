"""Build the final audit from one frozen claim. Never import discovery artifacts as final evidence."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import date

from rs_common import base_versions, digest, parse, read, require, save, sha, sibling, write

DISPOSITIONS = (
    "INVALID_BACKTEST",
    "INSUFFICIENT_EVIDENCE",
    "ARCHIVE",
    "HOLD",
    "SHADOW_REVIEW_CANDIDATE",
)
EVIDENCE = {"replay", "replayed", "perturbation", "fills", "sensitivity", "portfolio"}


def _scope(cfg):
    return {
        "run_id": cfg["run_id"],
        "strategy_version": cfg["strategy_version"],
        "period": cfg["periods"]["final"],
        "units": "decimal/" + cfg["currency"],
        "cost_basis": "net",
    }


def _claim(cfg, winner):
    checks = cfg["checks"]
    standalone = cfg["scope"] == "standalone"
    fixed = (
        "primary_metric",
        "comparator_series_id",
        "min_worthwhile_improvement",
        "risk_limits",
        "stop_rules",
        "tolerances",
    )
    return {
        "strategy": {"name": winner["candidate_id"], "version": cfg["strategy_version"]},
        "claim_scope": cfg["scope"],
        "goal": "return",
        "primary_metric": {"name": cfg["objective"], "direction": "higher_is_better"},
        "comparator_series_id": cfg["comparator"],
        "benchmark": cfg["comparator"],
        "period": cfg["periods"]["final"],
        "units": {"currency": cfg["currency"], "return_unit": "decimal"},
        "universe": {
            "kind": "single_instrument" if standalone else "fixed_list",
            "name": winner["candidate_id"],
            "justification": "v1 single-instrument rule" if standalone else None,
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
            "commission_bps": cfg["costs"]["fee_bps"],
            "slippage_bps": cfg["costs"]["slippage_bps"],
        },
        "decision_inputs": cfg["decision_inputs"],
        "risk_limits": {"max_drawdown": checks["max_drawdown"]},
        "rule_frozen": True,
        "selection_adjusted": False,
        "has_ml_component": False,
        "tolerances": {"metric_abs": checks["tolerance"]},
        "decision_criteria": {
            "min_worthwhile_improvement": checks["min_improvement"],
            "resamples": 500,
            "seed": cfg["seed"],
            "stop_rules": [{"kind": "risk_limit_breached"}],
        },
        "required_checks": cfg["final_checks"],
        "provenance": {key: {"fixed_before_testing": True} for key in fixed},
    }


def _artifact(manifest, out, key, role, data, producer="research-sequence-runner"):
    name = key + (".csv" if role.endswith("_csv") else ".json")
    save(out / name, data)
    claim = manifest["claim"]
    item = {
        "id": key,
        "role": role,
        "path": name,
        "sha256": sha(out / name),
        "producer": producer,
        "producer_version": "1.0",
        "scope": {
            "run_id": manifest["run_id"],
            "strategy_version": claim["strategy"]["version"],
            "period": claim["period"],
            "units": "decimal/" + claim["units"]["currency"],
            "cost_basis": "net",
        },
    }
    manifest["artifacts"].append(item)
    return item


def _encoded(obj):
    # Keep the exact JSON byte convention used by the robustness tester.
    return (json.dumps(obj, sort_keys=True, allow_nan=False) + "\n").encode()


def _series(cfg, out, manifest, rows, role, sid):
    if not rows:
        return
    period = cfg["periods"]["final"]
    last = period["start"]
    lines = ["date,net_return\n"]
    for row in rows:
        require(isinstance(row, list) and len(row) == 2, "Invalid final series row")
        day, value = row
        require(
            isinstance(day, str)
            and last < day <= period["end"]
            and date.fromisoformat(day).isoformat() == day
            and type(value) in (int, float)
            and -1 < value <= 10,
            "Invalid final observation",
        )
        lines.append(f"{day},{value}\n")
        last = day
    key = "series-" + role
    _artifact(manifest, out, key, "series_csv", "".join(lines).encode())
    manifest["series"].append(
        {
            "id": sid,
            "role": role,
            "artifact_id": key,
            "value_column": "net_return",
            "currency": cfg["currency"],
            "basis": "net",
            "total_return": True,
            "flow_treatment": "none",
            "initial_capital": cfg["capital"],
            "start_date": period["start"],
        }
    )


def _json_evidence(cfg, out, manifest, key, role, obj, producer):
    require(
        isinstance(obj, dict)
        and obj.get("run_id") == cfg["run_id"]
        and obj.get("strategy_version") == cfg["strategy_version"],
        f"{key}: evidence from another run or version",
    )
    return _artifact(manifest, out, key, role, _encoded(obj), producer)


def _sensitivity(cfg, out, manifest, bundle):
    artifact, obj = bundle["artifact"], bundle["sensitivity"]
    require(
        artifact["producer"] == "strategy-robustness-tester"
        and artifact["producer_version"] == "1.0"
        and artifact["id"] == "robustness-sensitivity"
        and artifact["path"] == "sensitivity.json"
        and artifact["role"] == "sensitivity_evidence"
        and artifact["scope"] == _scope(cfg)
        and obj["comparator_series_id"] == cfg["comparator"]
        and obj["primary_metric"] == cfg["objective"]
        and obj["variants"]
        and all(
            row["kind"] in ("adjacent_parameter", "execution_delay") for row in obj["variants"]
        ),
        "A7: expected a scoped final robustness export",
    )
    item = _json_evidence(
        cfg, out, manifest, "sensitivity", artifact["role"], obj, artifact["producer"]
    )
    require(artifact["sha256"] == item["sha256"], "A7: sensitivity hash mismatch")


def _funding(cfg, winner, export, source, strategy_hash):
    # The analyzer fragment alone omits weights and transfers. Require its actual source
    # manifest, verify the byte hash, then check the frozen combination. Never open its paths.
    require(
        hashlib.sha256(source.encode()).hexdigest() == export["analysis_sha256"],
        "A10: analysis hash mismatch",
    )
    study = parse(source)
    ids = export["scenario_ids"]
    scenarios = {s["id"]: s for s in study["scenarios"]}
    base, cell = scenarios[ids["base_portfolio"]], scenarios[ids["portfolio_with_candidate"]]
    params, candidate = winner["params"], export["candidate"]
    inputs = [row for row in study["strategies"] if row["id"] == winner["candidate_id"]]
    require(
        study["schema"] == "strategy_portfolio_analysis_manifest"
        and study["schema_version"] == "1.0"
        and study["calendar"] == cfg["calendar"]
        and study["initial_capital"] == cfg["capital"]
        and study["currency"] == cfg["currency"]
        and study["window"] == cfg["periods"]["final"]
        and study["costs"] == params["costs"]
        and study["rebalance"] == params["rebalance"],
        "A10: incompatible funding assumptions",
    )
    require(
        len(scenarios) == len(study["scenarios"])
        and base["kind"] == "base"
        and cell["kind"] == "funded_candidate"
        and base["selection"] == cell["selection"] == export["selection_status"] == "predeclared"
        and digest(base["weights"]) == digest(params["base_weights"])
        and base_versions(study, base["weights"]) == params["base_versions"]
        and cell["parent"] == base["id"]
        and cell["id"] == params["scenario_id"]
        and digest(cell["moves"]) == digest(params["moves"])
        and cell["candidate"] == winner["candidate_id"] == candidate["id"]
        and candidate["version"] == cfg["strategy_version"]
        and len(inputs) == 1
        and inputs[0]["version"] == candidate["version"]
        and inputs[0]["sha256"] == candidate["input_sha256"] == strategy_hash,
        "A10: wrong frozen scenario or candidate",
    )
    return study.get("stress_windows", [])


def _source_hash(out, bundle, result):
    # The candidate CSV can use a different decimal precision from the final JSON.
    if "candidate_csv" not in bundle:
        return sha(out / "series-strategy.csv")
    source = bundle["candidate_csv"]
    rows = list(csv.reader(io.StringIO(source), strict=True))
    require(
        rows[0] == ["date", "net_return"]
        and [[day, float(value)] for day, value in rows[1:]] == result["net"],
        "A10: candidate series differs from the final result",
    )
    return hashlib.sha256(source.encode()).hexdigest()


def _pair_identity(winner):
    exporter = sibling("strategy-portfolio-analyzer", "spa_export_auditor")
    costs = winner["params"]["costs"]
    schedule = costs["incremental_turnover_bps"]
    normalized = {
        "default": float(schedule["default"]),
        "by_strategy": {k: float(v) for k, v in schedule.get("by_strategy", {}).items()},
    }
    return {
        "rebalance": exporter.rebalance_text(winner["params"]["rebalance"]),
        "cost_model": exporter.cost_model_text(
            {"digest_source": normalized, "initial_funding": costs["initial_funding"]}
        ),
    }


def _portfolio(cfg, out, manifest, winner, result, bundle):
    fragment = bundle["manifest_fragment"]
    export = fragment["spa_export"]
    require(
        cfg["scope"] == "portfolio"
        and result["net"]
        and export["schema"] == "strategy_portfolio_auditor_export"
        and export["schema_version"] == "1.0"
        and export["claim_period"] == cfg["periods"]["final"]
        and export["as_of"] == export["claim_period"]["end"]
        and export["aligned_return_days"] == len(result["net"])
        and fragment["calendar"]
        == {**cfg["calendar"], "holidays": sorted(cfg["calendar"]["holidays"])}
        and len(fragment["series"]) == len(fragment["artifacts"]) == 2,
        "A10: expected final analyzer pair",
    )
    windows = _funding(
        cfg, winner, export, bundle["analysis_manifest"], _source_hash(out, bundle, result)
    )
    # Labels can be redacted. The sequence did not pin these windows as final tests.
    fields = ("id", "start", "end")
    require(
        [[w[k] for k in fields] for w in windows]
        == [[w[k] for k in fields] for w in fragment["stress_windows"]],
        "A10: changed stress windows",
    )
    manifest["stress_windows"] = fragment["stress_windows"]
    identity = _pair_identity(winner)
    dates = [export["claim_period"]["start"]] + [row[0] for row in result["net"]]
    for role, sid in (
        ("base_portfolio", "spa-base"),
        ("portfolio_with_candidate", "spa-with-candidate"),
    ):
        entry = next(row for row in fragment["series"] if row["role"] == role)
        artifact = next(row for row in fragment["artifacts"] if row["id"] == entry["artifact_id"])
        name = role + ".csv"
        text = bundle[name]
        scope = _scope(cfg)
        require(
            {**artifact["scope"], "strategy_version": cfg["strategy_version"]} == scope
            and artifact["scope"].get("strategy_version", cfg["strategy_version"])
            == cfg["strategy_version"]
            and artifact["producer"] == "strategy-portfolio-analyzer"
            and artifact["path"] == name
            and artifact["role"] == "series_csv"
            and artifact["sha256"] == hashlib.sha256(text.encode()).hexdigest()
            and entry["id"] == sid
            and entry["artifact_id"] == sid + "-nav"
            and entry["currency"] == cfg["currency"]
            and entry["initial_capital"] == cfg["capital"]
            and entry["basis"] == "net"
            and entry["flow_treatment"] == "none"
            and entry["total_return"] is True
            and entry["rebalance"] == identity["rebalance"]
            and entry["cost_model"] == identity["cost_model"]
            and entry["value_column"] == "nav",
            "A10: inconsistent pair or digest",
        )
        rows = list(csv.reader(io.StringIO(text), strict=True))
        require(
            rows[0] == ["date", "nav"]
            and all(len(row) == 2 for row in rows)
            and [row[0] for row in rows[1:]] == dates
            and float(rows[1][1]) == cfg["capital"],
            "A10: expected the final strategy dates and capital",
        )
        save(out / name, text.encode())
        manifest["artifacts"].append({**artifact, "scope": scope})
        manifest["series"].append(entry)


def _assemble(cfg, out, manifest, winner, result, ledger):
    evidence = result.get("evidence", {})
    require(isinstance(evidence, dict) and set(evidence) <= EVIDENCE, "Unsupported final evidence")
    _series(cfg, out, manifest, result["net"], "strategy", "strategy")
    _series(cfg, out, manifest, result["comparator"], "benchmark", cfg["comparator"])
    if ledger is not None:
        require(ledger["holdout"]["period"] == cfg["periods"]["final"], "A6: wrong holdout period")
        _json_evidence(
            cfg, out, manifest, "ledger", "trial_ledger", ledger, "strategy-research-journal"
        )
        manifest["trial_history"] = {"artifact_id": "ledger"}
    if "fills" in evidence:
        _artifact(manifest, out, "fills", "fills_csv", evidence["fills"].encode())
        manifest["fills"] = {"artifact_id": "fills"}
    for key in ("replay", "perturbation"):
        if key in evidence:
            _json_evidence(cfg, out, manifest, key, key + "_evidence", evidence[key], cfg["runner"])
    if "replayed" in evidence:
        _series(cfg, out, manifest, evidence["replayed"], "replayed_strategy", "replayed")
    if "sensitivity" in evidence:
        _sensitivity(cfg, out, manifest, evidence["sensitivity"])
    if "portfolio" in evidence:
        _portfolio(cfg, out, manifest, winner, result, evidence["portfolio"])
    # Only external figures are reported. The sequence's independently derived metrics
    # must never be recycled as a successful reproduction of the runner's report.
    metrics = result.get("reported_metrics")
    if metrics:
        _artifact(manifest, out, "reported", "report_document", _encoded(metrics))
        manifest["claim"]["reported_metrics"] = [
            {
                "metric": key,
                "value": metrics[key],
                "decimals": 6,
                "source_artifact": "reported",
                "convention": convention,
            }
            for key, convention in (
                ("total_return", {"basis": "nav_end_over_anchor", "period": "claim_period"}),
                ("max_drawdown", {"basis": "nav_peak_to_trough", "peak_includes_anchor": True}),
            )
            if key in metrics
        ]


def _summary(report, manifest, manifest_sha):
    # The auditor masks account-like digits, even inside valid run/version identifiers.
    expected, _ = sibling("trading-strategy-auditor", "auditor_redact").redact_report(
        {"run_id": manifest["run_id"], "strategy": manifest["claim"]["strategy"]}
    )
    claim = report["claims"]
    require(
        report["schema"] == "trading_strategy_audit_report"
        and report["schema_version"] == "1.0"
        and report["run_id"] == expected["run_id"]
        and report["manifest"]["sha256"] == manifest_sha
        and claim["strategy"] == expected["strategy"]
        and claim["period"] == manifest["claim"]["period"]
        and claim["claim_scope"] == manifest["claim"]["claim_scope"]
        and claim["primary_metric"] == manifest["claim"]["primary_metric"]
        and report["disposition"] in DISPOSITIONS
        and claim["required_checks"] == manifest["claim"]["required_checks"]
        and report["trade_authorization"] == "NOT_AUTHORIZED",
        "Invalid audit report or mismatched frozen claim",
    )
    checks = {c["id"]: c["status"] for c in report["checks"]}
    require(
        len(report["checks"]) == 10
        and set(checks) == {f"A{i}" for i in range(1, 11)}
        and isinstance(report["blocking_reasons"], list)
        and isinstance(report["missing_evidence"], list),
        "Incomplete audit report",
    )
    originals = {a["id"]: a["sha256"] for a in manifest["artifacts"]}
    require(
        len(report["artifacts"]) == len(originals)
        and {a["id"]: a["sha256_actual"] for a in report["artifacts"]} == originals,
        "Mismatched audit artifacts",
    )
    human = (
        report["disposition"] == "SHADOW_REVIEW_CANDIDATE"
        and not report["blocking_reasons"]
        and not report["missing_evidence"]
        and all(checks[key] == "PASS" for key in manifest["claim"]["required_checks"])
    )
    return {
        "disposition": report["disposition"],
        "checks": checks,
        "blocking_reasons": report["blocking_reasons"],
        "missing_evidence": report["missing_evidence"],
        "next_actions": report["next_actions"],
        "stopping_guidance": report["stopping_guidance"],
        "human_review": human,
        "trade_authorization": "NOT_AUTHORIZED",
        "manifest_sha256": manifest_sha,
    }


def build_manifest(cfg, winner, result, ledger, out):
    """Bind the evaluator's evidence to the winner before recording a score."""
    require(not out.is_symlink(), "Unsafe audit output")
    require(
        result["status"] == "completed"
        and result["candidate_id"] == winner["candidate_id"]
        and result["run_id"] == cfg["run_id"]
        and result["strategy_version"] == cfg["strategy_version"],
        "Expected the frozen final result",
    )
    manifest = {
        "schema": "trading_strategy_audit_manifest",
        "schema_version": "1.0",
        "run_id": cfg["run_id"],
        "as_of": cfg["periods"]["final"]["end"],
        "requested_mode": "standard_audit",
        "calendar": cfg["calendar"],
        "claim": _claim(cfg, winner),
        "artifacts": [],
        "series": [],
    }
    try:
        _assemble(cfg, out, manifest, winner, result, ledger)
    except (KeyError, AttributeError, IndexError, TypeError, StopIteration, csv.Error) as exc:
        raise ValueError("Malformed final evidence or audit response") from exc
    return manifest


def audit(cfg, winner, result, ledger, out):
    """Run the installed auditor. Its exit status only indicates report production."""
    manifest = build_manifest(cfg, winner, result, ledger, out)
    try:
        write(out / "manifest.json", manifest)
        auditor = sibling("trading-strategy-auditor", "audit")
        text, _, _, _ = auditor.build_outputs(str(out / "manifest.json"))
        save(out / "audit.json", text.encode())
        summary = _summary(read(out / "audit.json"), manifest, sha(out / "manifest.json"))
        return {**summary, "audit_sha256": sha(out / "audit.json")}
    except (KeyError, AttributeError, IndexError, TypeError, StopIteration, csv.Error) as exc:
        raise ValueError("Malformed final evidence or audit response") from exc
