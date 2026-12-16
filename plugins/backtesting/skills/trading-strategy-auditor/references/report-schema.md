# Report Schema: `trading_strategy_audit_report` 1.0

`audit.json` is written with sorted keys, two-space indentation, `allow_nan=False` and floats rounded to ten decimals. It holds no wall-clock field; an optional `--generated-at` value is echoed under `generated_by`. The same manifest and inputs give byte-identical output. `audit.md` and `audit.html` are rendered from the parsed JSON only.

| Key | Content |
|---|---|
| `schema`, `schema_version` | `trading_strategy_audit_report`, `1.0` |
| `run_id` | from the manifest |
| `requested_mode`, `achieved_mode`, `mode_notes` | achieved mode never exceeds the requested mode; `standard_audit` needs a hash- and scope-verified strategy series with no failed probe that covers the claim period. This version never reports `full_audit` |
| `claims` | whitelisted claim echo, `reported_metrics` with origin `reported`, `provenance` and `provenance_labels` |
| `checks` | ten records: `id`, `title`, `applicability`, `applicability_reason`, `status`, `evidence_origin`, `artifact_refs`, `observed`, `criterion`, `severity`, `disposition_floor`, `reason`, `next_action`, `advancement_required`, `notes`, `probes` |
| `disposition` | one of five |
| `blocking_reasons` | every blocker: `code`, `check_id`, `probe_id`, `floor`, `message`, `artifact_id`, `affected` |
| `next_actions` | `[{action, check_id, detail}]` |
| `generated_by` | `{tool, auditor_version}` |
| `manifest` | `{name, sha256}` |
| `manifest_errors`, `manifest_unknown_fields` | validation findings |
| `artifacts` | `id`, `role`, `producer`, `producer_version`, `path`, `sha256_declared`, `sha256_actual`, `status`, `reasons`, optional `scope_mismatch_keys`, optional `unverified_upstream_reasons` |
| `series_validation` | per-series probes and metrics, plus pair `alignment` probes |
| `stop_rules` | each rule with `met`, `predeclared`, `note` |
| `missing_evidence` | one row per NOT_TESTED testability or advancement probe |
| `stopping_guidance` | text when holdout reuse or repeated tuning is found (null in this version) |
| `redactions` | count of redacted substrings |
| `trade_authorization` | always `NOT_AUTHORIZED` |

Status values: `PASS`, `WARN`, `FAIL`, `NOT_TESTED`, and `NOT_APPLICABLE` at check level only.

## Disposition, first matching rule

1. `INVALID_BACKTEST`: any blocker with the INVALID floor (a material run-bound reproduction contradiction, an impossible fill).
2. `INSUFFICIENT_EVIDENCE`: any INSUFFICIENT floor blocker (testability failures, quarantined artifacts, `quick_review_only`, unresolved reproduction, `manifest_invalid`).
3. `ARCHIVE`: a predeclared stop rule is met from verified evidence. Rule 2 runs first, so every testability item must be met, including a verified aligned comparator with at least 126 return days.
4. `HOLD`: any HOLD floor blocker, `rule_frozen` false (`rule_not_frozen`), or a retrospective `primary_metric`, `min_worthwhile_improvement` or `comparator_series_id` (`criteria_retrospective`). A met stop rule that is not predeclared gives `stop_rule_met_retrospective`.
5. `SHADOW_REVIEW_CANDIDATE`: no blocker at all and no FAIL or NOT_TESTED testability or advancement probe in any applicable check. Not reachable in this version.
6. Fallback: HOLD with blocker `disposition_fallback`. Tests prove it never fires for the defined classes.

`blocking_reasons` always lists every blocker. No score is an input: disposition is invariant to `quality_score` and `DEPLOY` from any tool.

## Blocker codes seen in this version

`manifest_invalid`, `quick_review_only`, `rule_not_frozen`, `criteria_retrospective`, `stop_rule_met_retrospective`, `artifact_quarantined:<reason>`, `series_probe_failed:<probe>`, `alignment_failed`, `sample_below_minimum`, `reproduction_contradiction`, `reproduction_unresolved`, `impossible_fill`, `same_bar_execution_declared`, `clock_unspecified`, `total_return_undeclared`, `total_return_mismatch`, `funded_identity_mismatch`, `clock_contradiction`, `stress_windows_retrospective`, `single_crisis_dependence`, `adapter_not_implemented`, `importer_not_implemented`, `<probe>_not_tested`, `disposition_fallback`.

## Output safety

Only whitelisted fields reach the report. CSV rows, trial parameters, fill symbols, command strings and file contents are never echoed. Every string value and every object key passes a redaction pass (id-valued strings such as series ids, pair members and comparators get the same stable `~sha8` suffix as keys, and a rejected invalid artifact path is shown as `[invalid path]`) (secrets, query-string keys, account-like digit runs, e-mail addresses, truncation at 2,000 characters). Markdown escapes `& < >`, markdown syntax and bare URLs (so no autolink is created) and leaves quotes as typed; HTML escapes every string, carries no script or external URL and sets a restrictive Content-Security-Policy.
