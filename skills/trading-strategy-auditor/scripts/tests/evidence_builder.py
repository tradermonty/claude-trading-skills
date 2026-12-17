"""Valid evidence documents for the PR 2 imports and adapters (deterministic, synthetic)."""

from __future__ import annotations

import copy
import hashlib
import json

from fixture_builder import RUN_ID

CTX = {
    "run_id": RUN_ID,
    "strategy_version": "1.0.0",
    "execution_lag_sessions": 1,
    "calendar": None,
    "primary_metric": "cagr",
    "comparator_series_id": "benchmark",
}


def _head(schema):
    return {
        "schema": schema,
        "schema_version": "1.0",
        "run_id": RUN_ID,
        "strategy_version": "1.0.0",
    }


def ledger_doc(**over):
    doc = _head("strategy_trial_ledger")
    doc.update(
        {
            "history_completeness": "complete",
            "selection_rule": "highest in-sample sharpe",
            "sharpe_unit": "per_period",
            "periods_per_year": None,
            "effective_trials": None,
            "effective_trials_method": None,
            "trials": [
                {
                    "trial_id": f"t{i}",
                    "date": "2023-12-01",
                    "params": {"lookback": 10 + i},
                    "sharpe": 0.02 + 0.01 * i,
                    "selected": i == 5,
                    "discarded_reason": None if i == 5 else "lower sharpe",
                }
                for i in range(6)
            ],
            "holdout": {
                "period": {"start": "2023-01-02", "end": "2023-06-30"},
                "access_count": 1,
                "reused": False,
            },
        }
    )
    doc.update(over)
    return doc


def execution(kind="same_code_replay"):
    return {"kind": kind, "runner": "test-runner", "runner_version": "1.0", "seed": 7}


def perturbation_doc(**over):
    doc = _head("strategy_perturbation_evidence")
    doc.update(
        {
            "execution": execution(),
            "cutoff_date": "2024-07-01",
            "comparison_window": {"start": "2024-01-02", "end": "2024-06-14"},
            "execution_lag_sessions": 1,
            "perturbed_inputs": ["close_price"],
            "perturbation_method": "shuffle_future_rows",
            "untested_inputs": [],
            "result": {
                "decisions_changed": 0,
                "weights_changed": 0,
                "nav_changed": 0,
                "first_changed_date": None,
                "max_abs_weight_diff": 0.0,
                "max_abs_nav_rel_diff": 0.0,
            },
            "tolerance": {"weight_abs": 1e-9, "nav_rel": 1e-9},
        }
    )
    doc.update(over)
    return doc


def replay_doc(**over):
    doc = _head("strategy_replay_evidence")
    doc.update(
        {
            "replay_kind": "same_code_replay",
            "code_ref": {"repo": "example/strategy", "commit": "abcdef1"},
            "code_artifact_id": None,
            "data_artifact_ids": [],
            "environment_artifact_id": None,
            "seed": 7,
            "replayed_series_id": "replayed",
            "producer_claimed_result": {"first_divergence_date": None, "max_abs_nav_rel_diff": 0.0},
        }
    )
    doc.update(over)
    return doc


def sensitivity_doc(base=0.05, **over):
    doc = _head("strategy_sensitivity_evidence")
    doc.update(
        {
            "primary_metric": "cagr",
            "comparator_series_id": "benchmark",
            "base_improvement": base,
            "execution": execution(),
            "variants": [
                {
                    "variant_id": f"v{i}",
                    "kind": kind,
                    "description": "synthetic variant",
                    "improvement": base * f,
                }
                for i, (kind, f) in enumerate(
                    [
                        ("start_date", 0.9),
                        ("adjacent_parameter", 1.1),
                        ("execution_delay", 0.8),
                        ("ablation", 0.7),
                    ]
                )
            ],
            "predeclared_grid": True,
        }
    )
    doc.update(over)
    return doc


def dumps(doc):
    return json.dumps(doc, sort_keys=True, indent=1) + "\n"


def clone(doc):
    return copy.deepcopy(doc)


def sha256_hex(text):
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Upstream producers (shapes taken from the producer code paths)
# ---------------------------------------------------------------------------

EVAL_INPUT_KEYS = (
    "total_trades",
    "win_rate",
    "avg_win_pct",
    "avg_loss_pct",
    "max_drawdown_pct",
    "years_tested",
    "num_parameters",
    "slippage_tested",
    "max_acceptable_drawdown_pct",
)


def backtest_expert_doc(decision="REFINE", reasons=(), mdd_pct=12.0, **over):
    doc = {
        "decision": decision,
        "blocking_reasons": list(reasons),
        "verdict": "Refine",
        "quality_score": 71,
        "red_flags": [],
        "inputs": {
            "total_trades": 120,
            "win_rate": 55.0,
            "avg_win_pct": 1.5,
            "avg_loss_pct": 1.0,
            "max_drawdown_pct": mdd_pct,
            "years_tested": 8.0,
            "num_parameters": 3,
            "slippage_tested": True,
            "max_acceptable_drawdown_pct": 20.0,
        },
    }
    doc.update(over)
    return doc


def manifoldbt_doc(signal_delay=1, **over):
    doc = {
        "spec": {"signal_delay": signal_delay, "fees_bps": 1.0, "slippage_bps": 2.0},
        "evaluation_inputs": {k: v for k, v in backtest_expert_doc()["inputs"].items()}
        | {"warnings": []},
        "round_trips": [],
        "command": "run_backtest.py",
    }
    del doc["evaluation_inputs"]["max_acceptable_drawdown_pct"]
    doc.update(over)
    return doc


PANEL_THRESHOLDS = {
    "min_rows_per_symbol": 60,
    "max_missing_fraction": 0.1,
    "max_stale_fraction": 0.1,
    "max_gap_days": 5,
    "min_universe_size": 1,
    "max_return_abs": 0.5,
    "min_price": 0.01,
    "max_duplicate_fraction": 0.0,
    "min_history_days": 252,
}


def panel_check_hash(checker_version, gate_flags, input_hash, thresholds):
    payload = {
        "checker_version": checker_version,
        "gate_flags": gate_flags,
        "input_hash": input_hash,
        "report_schema": "research_panel_check",
        "report_schema_version": "1.0",
        "thresholds": {k: str(v) for k, v in thresholds.items()},
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def panel_doc(status="PASS", flags=(), findings=(), skipped=(), universe="SYNTH", **over):
    manifest_sha = "1" * 64
    files = {"prices.csv": {"sha256": "2" * 64}}
    input_hash = hashlib.sha256(
        "\n".join(sorted([manifest_sha] + [f["sha256"] for f in files.values()])).encode("utf-8")
    ).hexdigest()
    flags = list(flags)
    doc = {
        "schema": "research_panel_check",
        "schema_version": "1.0",
        "status": status,
        "blocking_reasons": [] if status != "INSUFFICIENT_DATA" else ["code: message (count=3)"],
        "inputs": {
            "manifest": {"sha256": manifest_sha},
            "files": files,
            "input_hash": input_hash,
        },
        "checker_version": "1.2.0",
        "gate_flags": flags,
        "thresholds": dict(PANEL_THRESHOLDS),
        "declarations": {
            "period": {"start": "2023-01-02", "end": "2025-01-31"},
            "universe": {"name": universe, "membership_kind": "static"},
        },
        "structural_checks": {"checks_skipped": list(skipped), "findings": list(findings)},
        "provider_verification": {"performed": False, "not_checked": ["provider accuracy"]},
    }
    doc["check_hash"] = panel_check_hash("1.2.0", flags, input_hash, PANEL_THRESHOLDS)
    doc.update(over)
    return doc


def residual_doc(
    status="RESIDUAL_EDGE",
    eligibility="ELIGIBLE",
    start="2024-01-03",
    end="2024-12-31",
    n=262,
    **over,
):
    doc = {
        "schema_version": "1.0",
        "analysis_type": "returns_based_residual_edge",
        "data": {"start_date": start, "end_date": end, "observation_count": n},
        "verdict": {
            "status": status,
            "reasons": ["synthetic reason"],
            "decision_eligibility": eligibility,
            "trade_authorization": "NOT_AUTHORIZED",
        },
        "warnings": [{"id": "SMALL_SAMPLE", "severity": "low"}],
        "models": [
            {"name": "capm", "diagnostic_status": "RESIDUAL_EDGE"},
            {"name": "ff3", "diagnostic_status": "BASELINE_EXPLAINED"},
        ],
        "regime_analysis": {
            "vol": [{"label": "high", "observation_count": 80, "evidence_status": "ADEQUATE"}]
        },
    }
    doc.update(over)
    return doc


def edge_review_doc(
    draft_id="draft-1", verdict="PASS", decision="ready_for_backtest", sha="d" * 64
):
    return {
        "generated_at_utc": "2025-01-01T00:00:00Z",
        "source": {"drafts": 1},
        "summary": {"pass": 1},
        "reviews": [
            {
                "draft_id": draft_id,
                "verdict": verdict,
                "confidence_score": 80,
                "export_eligible": True,
                "findings": [],
                "revision_instructions": [],
                "empirical_review": {
                    "draft_sha256": sha,
                    "decision": decision,
                    "reason": "synthetic",
                },
            }
        ],
    }


def quant_plan_doc(history="complete", readiness="ready_for_implementation", **over):
    doc = {
        "schema_version": "quant-research-plan/v1",
        "readiness": readiness,
        "evidence_status": "development_oos",
        "question": {"hypothesis": "synthetic hypothesis"},
        "evaluation": {
            "primary_economic_metric": "cagr",
            "meaningful_effect_threshold": 0.01,
            "advance_if": "interval above threshold",
            "stop_or_simplify_if": "interval below threshold",
        },
        "search_control": {"prior_trials": 6, "history_completeness": history},
        "validation": {"holdout_access_history": []},
    }
    doc.update(over)
    return doc
