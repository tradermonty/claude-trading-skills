# Upstream Adapters (next release)

This version hash-checks any file declared under `upstream_evidence`, lists it as `hash_checked_unprocessed`, and records the probe as `NOT_TESTED` with the reason "adapter not implemented in auditor 1.0.0-pr1" and the blocker `adapter_not_implemented` (floor HOLD). Nothing below is read yet. This page records the contract the adapters will follow so that you can prepare files now.

Rules for every adapter: validate every enum with `isinstance(value, str)` and an allowlist; an unknown value quarantines the artifact with `schema_invalid` and never maps to a passing state; echo only the listed fields.

| Producer | File | Fields read and mapping |
|---|---|---|
| `backtest-expert` | `backtest_eval_*.json` | `decision`, `blocking_reasons`, `verdict`, `quality_score`, `red_flags[*].id`, `inputs.*`. `small_sample` and `profit_factor_overflow` become INSUFFICIENT blockers; every other reason a HOLD blocker. `DEPLOY`, `REFINE`, `ABANDON`, the score and the verdict never change status. `inputs.max_drawdown_pct / 100` is compared with the recomputed maximum drawdown |
| `manifoldbt-backtester` | `run_backtest.py --json-out` | `spec.signal_delay`, `evaluation_inputs`; the eight keys shared with backtest-expert must agree. `signal_delay` feeds A2 `declared_clock`. The `command` string is never echoed |
| `data-quality-checker` | `research_panel_check` report | `schema`, `schema_version`, `status`, `blocking_reasons`, `checker_version` (allowlist `1.2.0`), `check_hash` (recomputed), `gate_flags`, `declarations`, `structural_checks`, `provider_verification`. Needs a pinned `check_hash` or `input_hash`. A stale hash quarantines; an unapproved gate flag is a HOLD blocker; `accepted_gate_flags` count only when predeclared |
| `residual-edge-analyzer` | residual edge JSON | `verdict.status`, `verdict.decision_eligibility`, `verdict.trade_authorization`, dates and observation count bound to the kept strategy returns. `REVIEW_REQUIRED` blocks even with `RESIDUAL_EDGE` |
| `edge-strategy-reviewer` | review JSON (`--format json`; YAML is `unsupported_format`) | `empirical_review.decision`, `draft_sha256`. `ready_for_backtest` only qualifies a draft for testing and satisfies no A-check |
| `quant-method-selector` | `quant-research-plan/v1` plan | `readiness`, `evidence_status`, `evaluation.*`, `search_control.history_completeness`. Can serve as a provenance `source_artifact` |
| `strategy-pivot-designer` | none | For HOLD or ARCHIVE with a redesign reason, the next action names the skill. The auditor writes no handoff file |
