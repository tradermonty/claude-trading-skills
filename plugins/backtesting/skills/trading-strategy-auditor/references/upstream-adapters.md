# Upstream Adapters

Declare each producer file under `upstream_evidence` with its `kind`, an `expected` pin and an optional `accepted_gate_flags` list. The auditor hash-checks the file, parses it with a strict JSON loader (duplicate keys, `NaN`, `Infinity` and out-of-range numbers are parse errors), type-checks every enum before comparing it with an allowlist, and echoes only the listed fields.

An adapter never crashes the run. A missing, non-UTF-8, malformed, wrongly shaped, wrongly typed, hash-mismatched or scope-mismatched file is quarantined with a reason (`parse_error`, `schema_invalid`, `unsupported_format`, `binding_mismatch`, `scope_mismatch`) and a blocker. The producer's own reasons, when readable, are listed on the artifact as untrusted text. The imported value holds only for what the file names; nothing here proves the upstream numbers are correct.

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
