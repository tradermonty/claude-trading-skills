# Plan: Issue #1066 — `trading-strategy-auditor` (first increment)

Status: implementation plan, revision 2 (after one independent review; see
section 13). Base: `origin/main` 5d1203e2. Branch:
`feat/1066-trading-strategy-auditor`.

All `file:line` citations were read on 5d1203e2. Upstream field names are quoted
from producer code, not from docs alone.

## 0. Scope

In scope (issue "First increment"):

- Quick Review and Standard Audit; Full Audit only as an evidence checklist plus
  import of recorded replay, perturbation and sensitivity JSON produced elsewhere.
- Versioned manifest schema `trading_strategy_audit_manifest` 1.0, report schema
  `trading_strategy_audit_report` 1.0, and import schemas (section 6).
- Deterministic CLI `skills/trading-strategy-auditor/scripts/audit.py
  --manifest PATH --output-dir reports/`, writing `audit.json`, then `audit.md`
  and static `audit.html` rendered from the JSON only.
- Adapters for five upstream producers (section 5).
- Python standard library only. `requirements.txt` is `# stdlib-only`. This is
  feasible because every adapter input can be read as JSON or CSV; the one YAML
  producer (edge-strategy-reviewer) can also write JSON (section 5.5).
- Full registration (section 10), in PR 1 of the split in section 11.

Out of scope: running submitted code, a backtest engine, network or API keys,
broker access, a replay runner, automated perturbation or sensitivity runs,
editing any workflow manifest or any producer's output contract.

Every probe that is not executed or imported is `NOT_TESTED`.

## 1. Skill layout

```
skills/trading-strategy-auditor/
  SKILL.md
  requirements.txt                  # "# stdlib-only: ..." sentinel only
  references/
    manifest-schema.md              # section 2
    daily-series-schema.md          # section 3
    audit-checklist.md              # A1-A10, requirement classes, goal matrix, Full Audit checklist
    upstream-adapters.md            # section 5
    evidence-import-schemas.md      # section 6
    report-schema.md                # section 7 + disposition rules
    quick-review.md                 # conversational Quick Review without Python
  assets/
    manifest-template.json
    examples/
      quick-review/                 # manifest.json, summary.txt, expected/audit.{json,md,html}
      illustrative-timing-hold/     # PR 2: issue's synthetic case, ends HOLD (needs the A8 bootstrap)
      standard-positive/            # PR 2: all evidence, ends SHADOW_REVIEW_CANDIDATE
  scripts/
    audit.py                        # CLI only (argparse, exit codes, file writes)
    auditor_io.py                   # safe paths, capped reads, sha256, strict JSON, CSV parsing
    auditor_manifest.py             # manifest validation -> typed records + findings
    auditor_series.py               # daily series validation, alignment, metrics
    auditor_stats.py                # stationary bootstrap, NormalDist helpers, DSR
    auditor_adapters.py             # five upstream adapters
    auditor_evidence.py             # section 6 imports
    auditor_checks.py               # A1-A10 evaluators
    auditor_disposition.py          # blockers + first-matching-rule disposition
    auditor_redact.py               # output field whitelist + redaction pass
    auditor_render.py               # md + html renderers (escape everything)
    tests/
      conftest.py                   # sys.path insert of scripts/
      fixture_builder.py            # builds synthetic fixture dirs into tmp_path
      test_*.py                     # section 9
```

Module names carry an `auditor_` prefix so they cannot shadow another skill's
module in a shared interpreter. Root pytest uses `--import-mode=importlib`
(`pyproject.toml:79`), so test basenames do not collide.

Every function stays at McCabe complexity 20 or below: CI runs
`scripts/check_complexity_ratchet.py` (`.github/workflows/ci.yml:44`), which
fails unbaselined functions above 20 (`scripts/check_complexity_ratchet.py:4-11`).
Evaluators are split per probe for this reason.

Floating-point rule: never use builtin `sum()` on floats. Python 3.12 changed
`sum()` of floats to compensated summation, so 3.11 (CI, `ci.yml:26`) and 3.12+
(allowed by `pyproject.toml:13`) can give different last bits. Use `math.fsum`
for all float totals and explicit index-order loops for products. A test asserts
no `sum(` call on float data in `scripts/` (AST scan, section 9.4).

## 2. Manifest schema v1 (JSON)

File is UTF-8 JSON (BOM tolerated, as `check_research_panel.py:190` does with
`utf-8-sig`). Duplicate keys are rejected with an `object_pairs_hook`, as
`cross-sectional-edge-miner/scripts/equity_inputs.py:18-22` and
`edge-strategy-reviewer/scripts/empirical_review.py:20-26` do.

### 2.1 Top level

| Field | Type | Rule |
|---|---|---|
| `schema` | str | must equal `trading_strategy_audit_manifest` (else exit 2) |
| `schema_version` | str | must equal `1.0` (else exit 2) |
| `run_id` | str | `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`; display only, never a filename |
| `requested_mode` | str | `quick_review` \| `standard_audit` \| `full_audit` |
| `as_of` | str | `YYYY-MM-DD`; the claim's evidence cut-off. Rows after it are never used for any metric, stop rule or evidence import. A claim period ending after `as_of` is the blocking reason `as_of_before_period_end` (INSUFFICIENT_EVIDENCE) |
| `claim` | object | 2.2 |
| `calendar` | object \| null | 2.4 |
| `artifacts` | array | 2.3 |
| `series` | array | 2.5 |
| `stress_windows` | array | 2.6 |
| `trial_history` | object \| null | `{"artifact_id": id}` (A6, schema 6.1) |
| `fills` | object \| null | `{"artifact_id": id}` (A4, schema 6.5) |
| `episodes` | object \| null | `{"artifact_id": id}` (rebound, schema 6.6) |
| `distributions` | object \| null | `{"artifact_id": id}` (income, schema 6.6) |
| `upstream_evidence` | array | 2.7 |
| `full_audit_evidence` | object \| null | 2.8 |

Unknown top-level keys produce a `manifest_unknown_field` note, not an error,
following the repo rule that new fields may be added within a version
(`data-quality-checker/references/research-panel-contract.md:256-257`).

### 2.2 `claim` (issue user-flow step 1)

| Field | Type / allowed values |
|---|---|
| `strategy` | `{"name": str, "version": str}` |
| `ticket_id` | str \| null (`^[A-Za-z0-9._:-]{1,128}$`) |
| `goal` | `return` \| `income` \| `hedge` \| `rebound` \| `risk_control` \| `diversifier` |
| `claim_scope` | `standalone` \| `portfolio` |
| `primary_metric` | `{"name": M, "direction": "higher_is_better" \| "lower_is_better"}`, M in `cagr`, `total_return`, `annualized_return`, `max_drawdown`, `sharpe`, `mean_excess_return` |
| `comparator_series_id` | id of a series with role `benchmark`, `control` or `exposure_matched_control` |
| `benchmark` | str \| null: name of the benchmark the claim is stated against |
| `units` | `{"return_unit": "decimal", "currency": "^[A-Z]{3}$"}` |
| `period` | `{"start": date, "end": date}` |
| `universe` | `{"kind": "single_instrument" \| "fixed_list" \| "point_in_time_panel", "name": str, "justification": str \| null}` |
| `trading_clock` | `{"timezone": str, "observation_time": str, "decision_time": str, "execution": "next_session_open" \| "next_session_close" \| "same_session_close" \| "other", "execution_lag_sessions": int >= 0}` |
| `costs` | `{"basis": "net", "description": str, "commission_bps": num \| null, "slippage_bps": num \| null}` |
| `risk_limits` | `{"max_drawdown": decimal in (0,1) \| null}` |
| `decision_inputs` | list of str: inputs whose post-cutoff perturbation A2 must cover |
| `has_ml_component` | bool |
| `selection_adjusted` | bool: the claim depends on a selection adjustment (A6) |
| `rule_frozen` | bool |
| `tolerances` | 3.4; every field optional with the stated default |
| `decision_criteria` | `{"min_worthwhile_improvement": decimal >= 0, "confidence_level": 0.90 \| 0.95, "resamples": int 500..10000 (default 2000), "seed": int (default 20261066), "stop_rules": [...], "min_dsr": decimal \| null}` |
| `required_checks` | list of A-ids promoted to advancement-required (cannot demote) |
| `reported_metrics` | list, 3.4 |
| `provenance` | maps each claim field name to `{"fixed_before_testing": bool, "source_artifact": id \| null, "note": str \| null}` |

`stop_rules` kinds in v1 (anything else is a claim error):

- `{"kind": "risk_limit_breached"}`: recomputed strategy max drawdown exceeds
  `risk_limits.max_drawdown` by more than an absolute 1e-12 (a drawdown equal to
  the limit up to float error is not a breach). Computed from the verified strategy series, but
  ARCHIVE still follows the strict rule order (7.3): every testability item,
  including the declared comparator and at least 126 aligned days, must be met
  first.
- `{"kind": "improvement_ruled_out"}`: for every bootstrap block length, the A5
  interval upper bound of improvement is below `min_worthwhile_improvement`.

Predeclared vs retrospective: `provenance[field].fixed_before_testing`. A missing
entry means `retrospective`. The auditor cannot verify when a field was fixed.
With a verified `source_artifact` (for example a quant-research plan, 5.6) the
label is `predeclared (artifact-hashed, timing not verified)`; otherwise
`predeclared (declared only)`.

A stop rule counts as predeclared only if `provenance.stop_rules` is predeclared
and so are its inputs: `risk_limits` for `risk_limit_breached`;
`min_worthwhile_improvement`, `primary_metric` and `comparator_series_id` for
`improvement_ruled_out`. A met stop rule that is not predeclared emits blocker
`stop_rule_met_retrospective`, floor HOLD, and cannot produce ARCHIVE.
Retrospective `primary_metric`, `min_worthwhile_improvement` or
`comparator_series_id` produce a HOLD blocker (7.3).

### 2.3 `artifacts`

| Field | Rule |
|---|---|
| `id` | `^[a-z0-9][a-z0-9_-]{0,63}$`, unique |
| `path` | relative POSIX path, regex `^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$`, no `.` or `..` component |
| `sha256` | 64 lowercase hex |
| `producer`, `producer_version` | str, str \| null |
| `role` | `series_csv`, `calendar_csv`, `fills_csv`, `episodes_csv`, `distributions_csv`, `trial_ledger`, `upstream_report`, `replay_evidence`, `perturbation_evidence`, `sensitivity_evidence`, `frozen_rules`, `code_snapshot`, `environment_record`, `report_document`, `screenshot`, `research_plan`, `strategy_draft`, `panel_file`, `other` |
| `scope` | `{"run_id", "strategy_version", "ticket_id", "period", "universe", "units", "cost_basis", "benchmark"}`; each optional, `null` means not stated |

Binding comparison rules. Strings are compared exactly after `strip()`, case
sensitive. Each stated key must match:

| Scope key | Compared with |
|---|---|
| `run_id` | manifest `run_id` |
| `strategy_version` | `claim.strategy.version` |
| `ticket_id` | `claim.ticket_id`; if the claim has none, a stated scope ticket is a mismatch |
| `period` | must cover `claim.period` (start <= claim start, end >= claim end) |
| `universe` | `claim.universe.name` |
| `units` | `"<return_unit>/<currency>"` built from `claim.units`, e.g. `decimal/USD` |
| `cost_basis` | `claim.costs.basis` |
| `benchmark` | `claim.benchmark` |

A stated mismatch quarantines the artifact (`scope_mismatch`).

Path and file safety (`auditor_io.safe_read`), in order:

1. Path string passes the regex (rejects absolute paths, drive letters, `..`,
   NUL, backslash, colon) before touching the filesystem.
2. Walk each parent component from the manifest directory with `os.lstat`; any
   symlink component is rejected. Stricter than `research_panel_io.py:311-342`,
   which resolves symlinks then checks containment.
3. Open the final component with `os.open(path, os.O_RDONLY | os.O_NOFOLLOW)`
   (plus `O_NONBLOCK` so a FIFO cannot hang), then `os.fstat` the descriptor:
   it must be `S_ISREG`. This closes the race between the `lstat` walk and the
   open for the final component.
4. Size cap from `fstat`: 16 MiB per artifact, 128 MiB in total.
5. Read `cap + 1` bytes from the descriptor; more than `cap` is rejected.
   Hash and parse the same bytes.
6. `sha256(raw)` must equal the declared `sha256`.

Failure reasons: `path_invalid`, `symlink_rejected`, `not_regular_file`,
`too_large`, `unreadable`, `sha256_mismatch`, `scope_mismatch`, `parse_error`,
`schema_invalid`, `binding_mismatch`, `unsupported_format`. The report states
that a hash establishes identity, not data accuracy.

Any quarantined declared artifact is a blocker with floor INSUFFICIENT_EVIDENCE.
A malformed upstream report that carried a blocker therefore cannot be dropped
to make a run look clean. If the quarantined file was readable JSON, its
upstream reason strings that pass the redaction pass (8.2) are echoed under
`unverified_upstream_reasons`, labelled `from quarantined artifact, not
trusted`, capped at 20 items of 500 characters each with a count of the rest.
Only reasons that are strings are echoed. To proceed, fix the artifact or remove it from the manifest; the
removal is visible in the manifest hash.

### 2.4 `calendar`

One of `{"kind": "sessions_artifact", "artifact_id": id}` (CSV with header
`date`), `{"kind": "weekdays", "holidays": [date]}`, `{"kind": "all_days"}`.
Optional `"explained_gaps": [{"date": date, "reason": str}]`. A missing calendar
makes gap probes NOT_TESTED, a testability failure (4.1), so it ends
INSUFFICIENT_EVIDENCE rather than passing silently.

### 2.5 `series`

| Field | Rule |
|---|---|
| `id` | unique id |
| `artifact_id` | a `series_csv` artifact |
| `role` | `strategy` (exactly one), `benchmark`, `control`, `exposure_matched_control`, `base_portfolio`, `portfolio_with_candidate`, `replayed_strategy` |
| `value_column` | `nav` \| `net_return` (must match the CSV) |
| `currency` | must equal `claim.units.currency` |
| `flow_treatment` | `none` \| `returns_are_flow_adjusted` |
| `basis` | `net` (only value accepted in v1) |
| `total_return` | bool |
| `initial_capital` | positive finite number; required for `net_return` series and A10. A10 `funded_identity` compares the declared capital of both portfolios (never NAV levels, which may be normalized) and treats a missing capital, `rebalance` or `cost_model` on either side as not tested |
| `start_date` | required for `net_return` series: date of `initial_capital` |
| `fitted_with_hindsight` | bool (controls only) |
| `match_basis` | str \| null (exposure-matched control: how exposure was matched) |
| `rebalance`, `cost_model` | str \| null (compared for A10 identity) |

### 2.6 `stress_windows`

`[{"id": str, "label": str, "start": date, "end": date}]`, non-overlapping.
Predeclaration from `claim.provenance.stress_windows`.

### 2.7 `upstream_evidence`

`[{"artifact_id": id, "kind": K, "expected": {...}, "accepted_gate_flags": [str]}]`,
K in `backtest_expert_assessment`, `manifoldbt_run`, `research_panel_check`,
`residual_edge_report`, `edge_strategy_review`, `quant_research_plan`.
`expected` pins: `check_hash`, `input_hash` (research panel), `draft_id`,
`draft_artifact_id` (edge review). `accepted_gate_flags` is honoured only when
`claim.provenance.accepted_gate_flags.fixed_before_testing` is true. This is
stricter than the data-quality-checker rule, which asks only for an explicit
user opt-in (`data-quality-checker/SKILL.md:203-204`): a retrospective opt-in
after seeing results is not accepted.

### 2.8 `full_audit_evidence`

`{"frozen_rules_artifact": id, "code_artifact": id | null, "code_ref":
{"repo": str, "commit": str} | null, "environment_artifact": id | null,
"data_artifacts": [id], "seeds": [int], "replay": [id], "perturbation": [id],
"sensitivity": [id]}`. `code_snapshot` artifacts are only hashed, never opened.

## 3. Daily CSV schema, alignment and formulas

### 3.1 Columns

UTF-8 (BOM tolerated), comma-separated, one header row, no duplicate names.

| Column | Required | Rule |
|---|---|---|
| `date` | yes | regex `^\d{4}-\d{2}-\d{2}$`, then `date.fromisoformat`. The regex runs first because Python 3.11 `fromisoformat` also accepts `20240102` |
| `nav` | exactly one of `nav` / `net_return` | positive finite decimal |
| `net_return` | exactly one of `nav` / `net_return` | finite decimal `> -1` (0.01 = 1%) |
| `turnover` | optional | finite decimal `>= 0`, one-way fraction of NAV traded that day |
| `net_exposure` | optional | finite decimal; reported as a diagnostic only, never used to change applicability |

Both `nav` and `net_return` in one file is ambiguous and rejected. A
`gross_return` column or a non-`net` basis is rejected: the auditor never mixes
gross and net and never subtracts costs itself, except the labelled incremental
cost stress in A4. Other columns are ignored and listed by name (names only).

Numbers pass a strict regex `^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$` before
`float()`, because `float()` alone accepts `nan`, `inf`, `1_000` and ` 1 `.
Then `math.isfinite` is required, which catches `1e309`. Row cap 200,000.

### 3.2 Validation probes (`series_validation`)

| Probe | FAIL condition |
|---|---|
| `order` | dates not strictly increasing |
| `duplicates` | the same date twice (dates listed) |
| `finite` | non-finite or non-decimal value |
| `gaps` | a session between first and last date absent and not in `explained_gaps` (explained gaps are notes) |
| `off_calendar` | a row dated on a non-session |
| `coverage` | 3.3 coverage rule not met |
| `initial_capital` | `net_return` series without positive `initial_capital` and `start_date` earlier than the first row |
| `flows` | `nav` series with `flow_treatment` other than `none` (v1 cannot adjust NAV for flows; supply a flow-adjusted `net_return` series) |
| `basis` | basis not `net` |

These are the series' own probes. Cross-series alignment is a separate probe
(`alignment`) recorded on the pair, never on the strategy series (item 10, 7.2).
Gaps are never zero-filled or forward-filled.

### 3.3 Return dates, truncation and alignment

- NAV series: row k > 0 yields a return dated `date_k`:
  `r_k = NAV_k / NAV_{k-1} - 1`. Row 0 is `NAV_0` and has no return.
- `net_return` series: each row is a return dated on that row. `NAV_0 =
  initial_capital` at `start_date`.
- Truncation to `claim.period`: `NAV_0` is the NAV at the last date on or before
  `claim.period.start` (the row itself for a NAV series; the compounded value for
  a returns series, with `start_date` itself allowed). Returns kept are those
  dated in `(anchor date, claim.period.end]`.
- Coverage: an anchor on or before `claim.period.start` exists, and the last
  kept return date is the last calendar session on or before `claim.period.end`.
- Alignment of two series: their kept return-date sets must be identical. Any
  difference is reported with the first 20 differing dates and fails the pair's
  `alignment` probe. No series is reindexed or filled.

### 3.4 Formulas, conventions, tolerances

Auditor conventions (stated in every metric's `criterion`):

- Cumulative return: `NAV_T / NAV_0 - 1`.
- CAGR: `(NAV_T / NAV_0) ** (365.25 / D) - 1`, D = calendar days from the
  anchor date to the last return date (ACT/365.25). When D < 365 the CAGR probe
  is NOT_TESTED (`period_under_one_year`); a reported CAGR is then not compared
  (`period under one year; CAGR not compared`, no blocker). The cumulative return is
  compared only when it is reported as `total_return`.
- Annualized return (bootstrap statistic): `prod(1 + r) ** (P / n) - 1`,
  P = 252 for `weekdays`/`sessions_artifact`, 365 for `all_days`; product by an
  index-order loop.
- Max drawdown: `max_t (1 - NAV_t / max_{s<=t} NAV_s)`, positive decimal,
  running peak includes `NAV_0`; peak, trough and recovery dates (recovery is
  the first later date with NAV >= peak, or null).
- Sharpe: annualized, risk-free rate zero, always:
  `mean(r) / stdev(r) * sqrt(P)`, sample stdev with `math.fsum`, null if stdev 0.
  The comparator is never used as a risk-free rate.
- Mean excess return: `mean(r_s - r_c) * P`.

`reported_metrics` entries:

```
{"metric": "cagr" | "total_return" | "annualized_return" | "max_drawdown" | "sharpe" | "trade_count" | "total_costs",
 "value": number, "decimals": int 0..6 | null, "source_artifact": id | null,
 "convention": {...} | null}
```

Required `convention` keys by metric (every key is required; `{}`, null or a
missing key never counts as a match):

| Metric | Keys and the auditor's value |
|---|---|
| `total_return` | `{"basis": "nav_end_over_anchor", "period": "claim_period"}` |
| `cagr` | `{"day_count": "act_365_25", "period": "claim_period"}` |
| `annualized_return` | `{"periods_per_year": P, "compounding": "geometric"}` |
| `sharpe` | `{"periods_per_year": P, "risk_free": "zero", "stdev": "sample"}` |
| `max_drawdown` | `{"basis": "nav_peak_to_trough", "peak_includes_anchor": true}` |
| `trade_count` | `{"unit": "round_trips" \| "fills"}` |
| `total_costs` | `{"currency": claim.units.currency, "includes": "fees_only" \| "fees_and_slippage"}` |

`convention_matches` is true only if all required keys are present and equal the
auditor's value. For `trade_count` the auditor computes both units from fills:
fills = rows; round trips = completed open/close pairs per symbol (a `buy`
opened by a later `sell`, a `short` by a later `cover`, quantities netted FIFO);
the reported `unit` selects which is compared. `total_costs` with
`fees_and_slippage` cannot be reconciled from fills in v1 (no slippage column),
so it is `convention_unsupported`.

A missing, incomplete or mismatching convention gives the comparison status
NOT_TESTED with reason `convention_undeclared` or `convention_mismatch` at the
probe's class floor; it is never FAIL. Convention fields that are not defined for the
metric, or whose value is not a short string, number or boolean, are dropped (names and
values are never kept or echoed; the report shows only the count in
`convention_fields_dropped`). That metric is then NOT_TESTED with reason
`convention_mismatch: unknown or invalid convention fields`; the other metrics and the
audit continue, and the manifest stays valid.

Tolerance and materiality, per unit (defaults overridable in
`claim.tolerances`, echoed in `criterion`):

| Unit | Metrics | Tolerance | Materiality |
|---|---|---|---|
| percent (decimal) | cagr, total_return, annualized_return, max_drawdown | `max(metric_abs=0.0005, 0.5 * 10 ** -(decimals + 2))` | `material_abs_pct = 0.01` (1 percentage point) |
| ratio | sharpe | `max(ratio_abs=0.005, 0.5 * 10 ** -decimals)` | `material_abs_ratio = 0.10` |
| count | trade_count | exact (0) | relative `material_count_rel = 0.02` (2% of the reported count, minimum 1 trade) |
| currency | total_costs | relative `0.005` | relative `0.05` |

Each comparison adds `1e-12` to absorb float noise.

Hand check of the issue example (run with Python on this branch): NAV 100, 120,
90, 108. Running peaks 100, 120, 120, 120; drawdowns 0, 0, 0.25, 0.10; max
drawdown 0.25. Cumulative 108 / 100 - 1 = 0.08 (float 0.08000000000000007).
Returns 0.2, -0.25, 0.2 compound back to 0.08. Tests assert within 1e-12.

## 4. Checks A1-A10

### 4.1 Requirement classes and status

Each probe has one class:

| Class | Meaning | Absent / non-PASS effect |
|---|---|---|
| `testability` | the declared claim cannot be evaluated without it | NOT_TESTED or FAIL, blocker floor INSUFFICIENT_EVIDENCE |
| `advancement` | needed before SHADOW_REVIEW_CANDIDATE, not to evaluate the claim | NOT_TESTED or WARN, blocker floor HOLD |
| `optional` | computed when inputs exist | absence never blocks; a FAIL with a defined floor (e.g. INVALID_BACKTEST) still blocks |
| `info` | context | recorded under the check's `notes`; never affects status |

Testability probes (complete list):

- Manifest and claim fields valid; calendar declared.
- Strategy series verified with no FAIL in its own probes (3.2), covering the period.
- Declared comparator series verified and aligned with the strategy (A5).
- A5 sample of at least 126 aligned return days for the declared comparison.
- Goal inputs the claim needs: `distributions` for income, `episodes` for rebound.
- A10 base and with-candidate portfolios when `claim_scope = portfolio` or goal is
  `hedge` or `diversifier` (the claim is a portfolio contribution).
- A6 trial count when `selection_adjusted` is true.
- A3 `panel_check` is advancement, not testability. Known gap: in v1 only a
  data-quality-checker `research_panel_check` report can satisfy it. Universe
  evidence from other tools has no import schema yet, so such a run stays
  NOT_TESTED (HOLD) on A3. A generic universe-evidence import is deferred to the
  follow-up and listed in SKILL.md limitations.

Check status aggregates its `testability` and `advancement` probes plus every
`optional` probe that emits a blocker (whatever its status), worst first:
FAIL > NOT_TESTED > WARN > PASS. Optional probes without a blocker and `info`
probes do not affect status; info probes are notes.
`NOT_APPLICABLE` is check-level, needs a rule from 4.2, and is never set because
data are missing.

Every non-PASS testability or advancement probe emits a blocker (floor from the
class unless a stronger floor is stated). So a WARN in an advancement-required
check always has a HOLD blocker, and disposition cannot fall through (7.3).

Evidence origin per probe: `reported`, `imported`, `independently_calculated`,
`replayed` (external replay re-compared by the auditor, labelled external).
`reported` evidence alone never makes a probe PASS, with one exception: a
`declared_consistency` probe checks only that the manifest's own declarations
are present and internally consistent. It may PASS on `reported` origin, and
its PASS record carries `pass_basis: "declared and internally consistent; not
independently verified"`, printed by both renderers. v1 has exactly two such
probes: A2 `declared_clock` and A3 `dividend_treatment`. No other probe may
PASS on reported evidence.

Verified import: an imported artifact is `verified` only if it is hash-checked
(2.3 steps 1-6), scope-bound, and schema-valid against its section 5 or 6
schema. Hash-checked but unparsed or schema-invalid evidence is not verified.

### 4.2 Check applicability by goal and scope

A = applicable (probes carry their own classes), NA = not applicable with reason.

| Check | return | income | hedge | rebound | risk_control | diversifier |
|---|---|---|---|---|---|---|
| A1-A8 | A | A | A | A | A | A |
| A3 | NA if `single_instrument` with non-empty `universe.justification` | same | same | same | same | same |
| A9 | probes optional | optional | advancement | advancement | advancement | optional |
| A10 | A if `claim_scope=portfolio`, else NA | same as return | A | same as return | same as return | A |

A10 NA reason: `standalone research claim; portfolio contribution out of scope`.
`claim.required_checks` promotes optional probes of the named checks to
advancement; it cannot demote.

### 4.3 Per-check probes

Constants used by a probe are always echoed in its `criterion`.

**A1 Does it reproduce?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `metrics_recomputed` | testability | cumulative, CAGR (or NOT_TESTED under one year), max drawdown, dates | independently_calculated | series not verified: NOT_TESTED |
| `reported_vs_recomputed` | testability when `reported_metrics` has a series metric, else optional | per 3.4 | independently_calculated vs reported | see rule below |
| `upstream_inputs_consistency` | optional | backtest-expert `inputs.max_drawdown_pct / 100` vs recomputed MDD, tolerance 0.0001 (manifoldbt rounds percent to 4 dp, `bridge.py:125`) | independently_calculated vs imported | mismatch: WARN floor INSUFFICIENT (`upstream_binding_doubt`). Never INVALID: the value can be hand-typed (`evaluate_backtest.py:613-614`) |
| `replay_divergence` | optional (advancement in full_audit) | 6.3 | replayed | `same_code_replay` beyond `nav_rel` 1e-9: FAIL floor INVALID_BACKTEST (the same code and data disagree with the frozen run). `independent_implementation`: within tolerance PASS; beyond tolerance but within materiality (3.4 percent thresholds on the final cumulative return): WARN floor HOLD; beyond materiality: FAIL floor INSUFFICIENT_EVIDENCE (`independent_replay_disagrees`), never INVALID, because either implementation may be wrong |

`reported_vs_recomputed` rule per metric:

- within tolerance: PASS.
- beyond tolerance, and all of: the reported `source_artifact` is bound to
  `run_id` (2.3), `convention_matches` is true, and the deviation exceeds the
  materiality threshold: FAIL, blocker `reproduction_contradiction`, floor
  INVALID_BACKTEST, `affected` names the metric.
- any other mismatch (unbound source, undeclared or different convention,
  deviation between tolerance and materiality): FAIL floor
  INSUFFICIENT_EVIDENCE (`reproduction_unresolved`).

**A2 Was the decision possible then?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `declared_clock` | advancement, `declared_consistency` | PASS: all `trading_clock` fields present and valid; `execution_lag_sessions >= 1`, or `execution` is `next_session_open`/`next_session_close`; and, when a manifoldbt run is supplied, `spec.signal_delay >= 1` and equal to `execution_lag_sessions`. WARN: `same_session_close` with `observation_time == close` and lag 0, or `spec.signal_delay == 0` (manifoldbt calls that look-ahead only "unless the fill price is genuinely knowable at signal time", `spec.py:162-167`, so not INVALID), or `execution == "other"`. FAIL: `signal_delay` differs from the declared lag (internal contradiction) | reported / imported | WARN floor HOLD (`same_bar_execution_declared` or `clock_unspecified`); FAIL floor INSUFFICIENT (`clock_contradiction`) |
| `future_perturbation` | advancement | perturbation evidence (6.2): any `decisions_changed`, `weights_changed` or `nav_changed` > 0 inside the comparison window | imported | change: FAIL floor INVALID_BACKTEST (affected from `first_changed_date`); absent: NOT_TESTED floor HOLD |
| `perturbation_coverage` | advancement | `claim.decision_inputs` minus `perturbed_inputs` | imported | non-empty: WARN floor HOLD naming untested inputs |
| `timestamp_trace` | optional | no source in v1 | - | NOT_TESTED, no blocker |

An unchanged perturbation PASS carries `scope.tested_inputs` and
`scope.untested_inputs`; both renderers print them.

**A3 Was the universe knowable?** NA for `single_instrument` with justification.

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `panel_check` | advancement | 5.3 | imported + independently_calculated | 5.3 |
| `provider_limits` | info | echo `provider_verification.not_checked` | imported | note only |
| `dividend_treatment` | advancement, `declared_consistency` | PASS: `total_return` declared (bool) on the strategy and every compared series, and all equal. WARN: declared on the strategy but missing on a compared series. FAIL: declared values differ | reported | WARN floor HOLD (`total_return_undeclared`); FAIL floor INSUFFICIENT (`total_return_mismatch`, the comparison is not like for like) |

When A3 is NA (single instrument), the same probe runs as a pair probe in
`series_validation`; a non-PASS still emits the blocker above, so it still
gates rule 5.

**A4 Could orders have filled?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `fills_sanity` | optional | fills (6.5): fill on a non-session, price <= 0, quantity 0, fill date before `decision_date` + `execution_lag_sessions` | independently_calculated | FAIL floor INVALID_BACKTEST (impossible fill); no fills: NOT_TESTED, no blocker |
| `trade_reconciliation` | advancement | fills count (both units, 3.4) and fee sum vs reported `trade_count` / `total_costs` with the 3.4 rules (the only place these two metrics are compared). With fills but no reported `trade_count`/`total_costs`: the auditor derives both from fills, records them as `independently_calculated`, and the probe PASSes (nothing to contradict), unless a closing fill has no matching opening fill on record: then NOT_TESTED, optional, no blocker | independently_calculated | no fills and the claim reports `trade_count` or `total_costs`: NOT_TESTED floor HOLD ("missing fills leave trade reconciliation untested"), which blocks SHADOW. No fills and no trade-level claim: NOT_TESTED with no blocker (class downgraded to optional for that run), so it does not block SHADOW. Mismatch: 3.4 rule (INVALID only when bound, convention matches and material; convention problems NOT_TESTED at HOLD) |
| `cost_stress` | advancement | with `turnover` on strategy and comparator: break-even extra cost `c*` (bps per unit one-way turnover) at which the primary improvement reaches zero, found by bisection on [0, 1000] bps (40 iterations). If the improvement at 1000 bps is still positive there is no root: `c* = inf`, recorded as `"not reached within 1000 bps"`, PASS. If the improvement at 0 bps is already <= 0: `c* = 0`. PASS if `c* >= cost_stress_min_bps` (default 10, echoed) | independently_calculated | below: WARN floor HOLD; no turnover: NOT_TESTED floor HOLD |
| `price_availability`, `capacity`, `borrow`, `financing` | optional | no source in v1 | - | NOT_TESTED, no blocker |

**A5 How uncertain is the benefit?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `paired_interval` | testability (inputs), advancement (outcome) | bootstrap below vs `comparator_series_id` | independently_calculated | n < 126: NOT_TESTED floor INSUFFICIENT; inconclusive: WARN floor HOLD |
| `goal_measure` | testability for income and rebound inputs; else advancement | table below | independently_calculated | inputs missing: NOT_TESTED with the class floor |

Bootstrap:

- Stationary bootstrap (Politis-Romano) on aligned daily pairs (r_s, r_c), the
  same index sequence for both, circular wrap (index `(i + 1) % n`).
- Block length: L0 = ceil(n ** (1/3)), a rule of thumb stated as such in the
  report, with 0.5 x L0 (min 1) and 2 x L0 as sensitivity.
- Statistic: improvement = metric(strategy) - metric(comparator) for
  `higher_is_better`, metric(comparator) - metric(strategy) for
  `lower_is_better`; positive always means better.
- Percentile interval at `confidence_level`; `resamples` and `seed` recorded.
- For `max_drawdown`, the record labels the interval `distorted: resampled
  paths break drawdown sequencing; indicative only`. A distorted interval can
  produce PASS or HOLD but never sets `improvement_ruled_out`, so it cannot
  lead to ARCHIVE; an upper bound below the minimum gives WARN floor HOLD
  (`improvement_unlikely_indicative`).
- `random.Random(seed)` with only `rng.random()` draws (start `int(rng.random()
  * n)`, continue with probability `1 - 1/L`), sums with `math.fsum`.
- Outcome over all block lengths: lower bound > `min_worthwhile_improvement`
  PASS; upper bound < it WARN and sets `improvement_ruled_out`; otherwise WARN
  `inconclusive`. A span over zero is "not established", never "no effect".
- Effective sample reported as `n / L0` approximate independent blocks.

Goal measures: return, net annualized excess vs comparator; income,
trailing-12-month distribution growth, cut count and total return; hedge, from
A9/A10; rebound, non-overlapping episode count and median recovery days;
risk_control, drawdown reduction and upside forgone (strategy return on
comparator up-days divided by comparator return on those days); diversifier,
from A10.

**A6 How much was searched?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `trial_count` | testability if `selection_adjusted`, else advancement | ledger (6.1); `history_completeness == "complete"` gives a count, else `unknown` | imported | unknown: NOT_TESTED with the class floor; no ledger counts as unknown |
| `holdout_reuse` | advancement | `holdout.reused` true or `access_count > 1`: disclosed; the period is never called fresh | imported | WARN floor HOLD; next action: further tuning consumes the remaining validation data, freeze or stop |
| `deflated_sharpe` | optional (advancement when `min_dsr` set) | below | independently_calculated | inputs insufficient: NOT_TESTED listing missing items; below `min_dsr`: WARN floor HOLD |

DSR (Bailey and Lopez de Prado 2014, as framed in
`quant-method-selector/references/method-cards.md:156-164`):

- Requires a complete ledger, N >= 2 trials, every trial Sharpe finite, T >= 30
  strategy returns.
- Units: trial Sharpe in `sharpe_unit` (6.1); annualized values are converted
  to per-period by dividing by `sqrt(periods_per_year)`. The strategy Sharpe is
  per-period.
- Trials: the ledger's `effective_trials` with `effective_trials_method` when
  given (M14 asks to explain how effective independent trials are estimated);
  otherwise raw N, labelled `raw trial count (conservative: overstates
  independent trials)`. A given `effective_trials` must satisfy
  `2 <= effective_trials <= raw trial count`; otherwise the probe is NOT_TESTED
  (`effective_trials_out_of_range`). Tests:
  `test_stats.py::test_dsr_effective_trials_below_two_not_tested`,
  `::test_dsr_effective_trials_above_raw_not_tested`.
- SR0 = sqrt(V[SR_n]) x ((1 - g) Phi^-1(1 - 1/N) + g Phi^-1(1 - 1/(N e))),
  g = 0.5772156649; V from trial Sharpes (sample variance, `math.fsum`).
- DSR = Phi((SR - SR0) sqrt(T - 1) / sqrt(den)), den = 1 - skew SR +
  (kurt - 1)/4 SR^2, non-excess kurtosis. If den <= 0 or non-finite: NOT_TESTED
  (`dsr_denominator_nonpositive`).
- `statistics.NormalDist` for Phi and its inverse. Never a fabricated trial count.

**A7 Does it survive small changes?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `sensitivity_variants` | advancement | evidence 6.4: min, max, share meeting `min_worthwhile_improvement`; never picks a new winner. Cross-check: `base_improvement` must equal the auditor's A5 point estimate within the 3.4 tolerance for the metric's unit, else WARN floor INSUFFICIENT (`sensitivity_base_mismatch`: the variants were not run on this series). `predeclared_grid: false` (or `provenance` not predeclared) means the grid may have been chosen after seeing results: the probe cannot PASS, it is WARN floor HOLD (`sensitivity_grid_retrospective`) with the full range still shown | imported | absent: NOT_TESTED floor HOLD; sign flip or share < `fragility_share_min` (0.8): WARN floor HOLD |
| `concentration` | advancement | share of total paired excess from the top 5 days and from the top calendar month | independently_calculated | either share > `concentration_max` (0.5): WARN floor HOLD |
| `ml_ablation` | advancement if `has_ml_component` | sensitivity variant `kind == "ablation"` | imported | absent: NOT_TESTED floor HOLD |
| `residual_sensitivity` | info (PR 2) | residual-edge `models[1:]` `diagnostic_status` (`analyze_residual_edge.py:1028-1086`) echoed | imported | note |

**A8 What explains the gain?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `exposure_matched_control` | advancement | paired improvement vs a non-hindsight `exposure_matched_control`, A5 bootstrap; identical returns (max abs daily diff <= 1e-12) flagged `identical_to_control` | independently_calculated | absent: NOT_TESTED floor HOLD; identical or lower bound <= minimum: WARN floor HOLD (`explained_by_simpler_control`) |
| `hindsight_controls` | info | controls with `fitted_with_hindsight: true` computed and labelled diagnostic | independently_calculated | note |
| `factor_tilts` | optional (advancement if listed in `required_checks`) | residual-edge import 5.4 | imported | 5.4 |

The illustrative case is reported as two comparisons: A5 against the declared
comparator (full equity, 32% vs 18% drawdown) and A8 against the 70% control
(19% vs 18%). It ends HOLD with blocker `explained_by_simpler_control`.

**A9 When does it work?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `stress_windows` | per 4.2 | per window strategy, comparator and difference cumulative returns; window count; outside-window annualized difference; largest window's share of total excess | independently_calculated | a window or the normal period with fewer than 5 observed sessions (a window outside the data, or every session inside a window): NOT_TESTED with blocker `stress_window_unobserved`, floor INSUFFICIENT for a hedge goal and HOLD otherwise; no windows: NOT_TESTED with class floor; retrospective windows: WARN floor HOLD; share > 0.5: WARN floor HOLD (`single_crisis_dependence`) |
| `residual_regimes` | info (PR 2) | residual-edge `regime_analysis` (`:948-973`) echoed | imported | note |

**A10 Does it improve the portfolio?**

| Probe | Class | v1 | Origin | Non-PASS |
|---|---|---|---|---|
| `funded_identity` | testability | base and with-candidate portfolios exist, aligned, same `initial_capital`, `currency`, `rebalance`, `cost_model` | independently_calculated | base missing: NOT_TESTED ("contribution unverified"); `initial_capital`, `rebalance` or `cost_model` undeclared on either side: NOT_TESTED (identity unverified, never PASS); differences between declared values: FAIL; floor INSUFFICIENT |
| `incremental` | advancement | incremental CAGR, MDD change, recovery change, return correlation (overlap), bootstrap interval of incremental annualized return | independently_calculated | as A5 outcome |
| `hedge_split` | testability for hedge | stress benefit inside windows, annualized normal-period drag outside | independently_calculated | windows missing, a window or the normal period with fewer than 5 observed sessions: NOT_TESTED floor INSUFFICIENT (`stress_window_unobserved`) |

## 5. Upstream adapters

Every enum read from an untrusted file is checked with `isinstance(value, str)`
first, then a frozenset allowlist. An unknown value quarantines the artifact with
`schema_invalid`. Unknown values never map to a passing state. Fields echoed to
the report are exactly the ones listed per adapter (8.1).

An adapter that exists in the manifest but is not implemented in the running
version (PR 1, section 11) records the evidence as hash-verified, with probe
status NOT_TESTED, reason `adapter not implemented in auditor 1.0.0-pr1`, floor
HOLD.

### 5.1 backtest-expert assessment

Producer `skills/backtest-expert/scripts/evaluate_backtest.py`; `evaluate` returns
the dict at `:471-499`; `write_outputs` (`:571-586`) writes
`backtest_eval_<timestamp>.json` with `allow_nan=False` (`:581`). No schema or
version field, so the adapter validates shape.

Fields read: `decision`, `blocking_reasons`, `verdict`, `quality_score`,
`red_flags[*].id`, `inputs.*` (nine keys, `:488-498`).

Allowlists from code: `decision` in {`NOT_EVALUABLE`, `REJECT`,
`RISK_LIMIT_EXCEEDED`, `VALIDATION_REQUIRED`, `DEPLOY`, `REFINE`, `ABANDON`}
(`:432-447`, `:208-214`); `blocking_reasons` items in {`profit_factor_overflow`,
`small_sample`, `negative_expectancy`, `zero_expectancy`, `excessive_drawdown`,
`risk_limit_exceeded`, `no_slippage_test`, `short_test_period`, `too_good`}
(`:411-430`). Consistency per `:432-445`: the first four decisions need non-empty
`blocking_reasons`, the last three need it empty; otherwise `schema_invalid`.

Mapping (the `decision` string is preserved verbatim in the record):

| Upstream | Effect |
|---|---|
| `small_sample`, `profit_factor_overflow` (the `NOT_EVALUABLE` reasons, `:432-433`) | blocker `upstream_not_evaluable:<reason>`, floor INSUFFICIENT_EVIDENCE |
| every other reason | blocker `upstream_blocker:backtest-expert:<reason>`, floor HOLD |
| `DEPLOY`, `REFINE`, `ABANDON`, `quality_score`, `verdict` | `upstream_score_only` note; never changes status; report says a score or `DEPLOY` is not approval |
| `inputs.max_drawdown_pct` | A1 `upstream_inputs_consistency` |

### 5.2 manifoldbt-backtester run

Producer `run_backtest.py` `--json-out` (`:209-221`): `spec`,
`evaluation_inputs`, `round_trips`, `command`. No `decision`,
`blocking_reasons` or `DEPLOY`; those come only from backtest-expert.
`evaluation_inputs` keys from `bridge.py:120-129`; values rounded to 4 dp
(`:122-125`). `spec` is normalized by `spec.py:125-135` (`signal_delay`,
`fees_bps`, `slippage_bps`).

Matching run and assessment: the eight shared keys of `evaluation_inputs` and
backtest-expert `inputs` must agree (ints and bools exactly, floats within
1e-9 after both are read as given). Mismatch quarantines both
(`binding_mismatch`). `spec.signal_delay == 0` feeds A2 `declared_clock` (WARN,
HOLD). `evaluation_inputs.warnings` become notes after redaction.

### 5.3 data-quality-checker research panel

Producer `check_research_panel.py` `run_check` (`:198-270`, report dict
`:243-270`); contract `references/research-panel-contract.md:191-257`.

Fields read: `schema`, `schema_version`, `status`, `blocking_reasons`,
`inputs.manifest.sha256`, `inputs.files.*.sha256`, `inputs.input_hash`,
`checker_version`, `gate_flags`, `check_hash`, `thresholds`,
`declarations.period`, `declarations.universe.name`,
`structural_checks.checks_skipped`, `structural_checks.findings[*]`
(`code`, `severity`, `message`, `count`), `provider_verification.performed`,
`provider_verification.not_checked`.

Rules:

1. `schema == "research_panel_check"`, `schema_version == "1.0"` (`:29-30`).
2. `checker_version` allowlist {`1.2.0`} (`:32`; the consumer precedent also
   requires it, `equity_inputs.py:36-37`). Other versions: `schema_invalid`.
3. Recompute `check_hash` as `compute_check_hash` (`:167-181`) and the contract
   (`:241-250`); it must equal `check_hash`.
4. Identity, needed for PASS (contract `:230-233`: consumers require the
   `check_hash` they expect; precedent `equity_inputs.py:25-55`). At least one:
   - `expected.check_hash` pinned and equal;
   - `expected.input_hash` pinned and equal to `inputs.input_hash`;
   - panel manifest and files supplied as `panel_file` artifacts whose sha256
     values equal `inputs.manifest.sha256` / `inputs.files.*.sha256`, and the
     recomputed `input_hash` (sorted hashes joined by newline,
     `check_research_panel.py:119-132`) equals `inputs.input_hash`.
   None available: `panel_check` NOT_TESTED (`panel_identity_unpinned`),
   floor HOLD. A pinned value that differs: blocker `stale_panel_hash`,
   quarantine, floor INSUFFICIENT_EVIDENCE.
5. Scope: `declarations.period` covers `claim.period`;
   `declarations.universe.name` equals `claim.universe.name`.
6. Status mapping: `PASS` gives PASS. `WARN` (only warning findings,
   `:135-139`) gives PASS with every warning finding retained as a note, as the
   contract allows WARN for consumers. `INSUFFICIENT_DATA` gives FAIL floor
   INSUFFICIENT_EVIDENCE with every `blocking_reasons` string kept.
7. `gate_flags` (`look_ahead_unchecked`, `survivorship_unchecked`; contract
   `:235-239`): a flag not in an approved `accepted_gate_flags` is blocker
   `unapproved_gate_flag:<flag>`, floor HOLD (`look_ahead_unchecked` on A2,
   `survivorship_unchecked` on A3). An accepted flag is a note showing the
   predeclared opt-in. Unknown flag: `schema_invalid`.
8. Non-empty `checks_skipped`: WARN floor HOLD listing them.
9. `provider_verification.performed` must be bool; `not_checked` goes to the A3
   info probe.

### 5.4 residual-edge-analyzer

Producer `analyze_residual_edge.py` `analyze` (`:976-1149`, report dict
`:1095-1135`), written without `allow_nan=False` (`:1268-1270`), so a NaN can
appear; the strict loader quarantines it.

Fields read: `schema_version` (`"1.0"`, `:24`), `analysis_type`
(`returns_based_residual_edge`, `:1097`), `data.start_date`, `data.end_date`,
`data.observation_count`, `verdict.status`, `verdict.reasons`,
`verdict.decision_eligibility`, `verdict.trade_authorization`, `warnings[*].id`,
`warnings[*].severity`; in PR 2 also `models[*].name`,
`models[*].diagnostic_status`, `regime_analysis`.

Allowlists: `verdict.status` in {`RESIDUAL_EDGE`, `BASELINE_EXPLAINED`,
`RESIDUAL_FRAGILE`, `INSUFFICIENT_EVIDENCE`} (`:845-881`, `:1090`);
`decision_eligibility` in {`ELIGIBLE`, `REVIEW_REQUIRED`} (`:1125`);
`trade_authorization == "NOT_AUTHORIZED"` (`:1127`).

Binding on return dates: the analyzer's input is a returns CSV, so
`data.start_date` and `data.end_date` must equal the first and last kept
strategy return dates (3.3), not the NAV anchor date; `observation_count` must
equal the number of kept returns.

| status, eligibility | A8 `factor_tilts` |
|---|---|
| `RESIDUAL_EDGE`, `ELIGIBLE` | PASS (imported) |
| any status, `REVIEW_REQUIRED` | WARN, blocker `residual_review_required`, floor HOLD, even with `RESIDUAL_EDGE` |
| `BASELINE_EXPLAINED` | WARN floor HOLD (`explained_by_declared_baselines`) |
| `RESIDUAL_FRAGILE` | WARN floor HOLD |
| `INSUFFICIENT_EVIDENCE` | NOT_TESTED floor HOLD |

### 5.5 edge-strategy-reviewer

Producer `review_strategy_drafts.py` `build_output` (`:714-748`):
`generated_at_utc`, `source`, `summary`, `reviews`. Each review is
`asdict(DraftReview)` (`:101-108`), optionally with `bias_review` and
`empirical_review` (`:942`). Default format is YAML (`--format`, `:849-854`;
written at `:948-955`). The auditor reads JSON only; YAML is quarantined
`unsupported_format: re-run with --format json`.

`empirical_review` (`empirical_review.py:96-156`): `draft_sha256`, `decision` in
{`insufficient_data`, `insufficient_events`, `concentration`,
`no_predictive_edge`, `factor_exposure`, `cost_erosion`, `outlier_driven`,
`design_blocked`, `ready_for_backtest`}, `reason`.

Binding: review with `draft_id == expected.draft_id`; with
`expected.draft_artifact_id`, that artifact's sha256 must equal
`empirical_review.draft_sha256`.

Mapping: claim context. `ready_for_backtest` only qualifies the draft for
testing (`edge-strategy-reviewer/SKILL.md:165-167`) and satisfies no A-check.
`verdict != "PASS"` or another empirical decision: blocker
`upstream_design_review_not_passed`, floor HOLD.

### 5.6 quant-method-selector plan

`assets/research-plan-template.json`, `"schema_version":
"quant-research-plan/v1"`; no bundled validator, not a CTS engine contract
(`references/plan-contract.md:3-5`); no script writes it.

Fields read: `schema_version`, `readiness`, `evidence_status`,
`question.hypothesis`, `evaluation.primary_economic_metric`,
`evaluation.meaningful_effect_threshold`, `evaluation.advance_if`,
`evaluation.stop_or_simplify_if`, `search_control.prior_trials`,
`search_control.history_completeness`, `validation.holdout_access_history`.

Allowlists from `plan-contract.md:9-17`: `readiness` in {`provisional`,
`ready_for_implementation`, `blocked`}; `evidence_status` in {`design_only`,
`exploratory`, `development_oos`, `untouched_oos`, `paper_forward`, `live`}.
`history_completeness` has no enumerated values in the repo (template default
`unknown`, `research-plan-template.json:81`); only `complete` counts.

Use: a verified plan can be a provenance `source_artifact` (2.2). If its
`history_completeness` is not `complete`, A6 treats trials as unknown and
reports the conflict with the ledger.

### 5.7 strategy-pivot-designer handoff

No adapter. For HOLD or ARCHIVE with a redesign reason, `next_actions` names
`strategy-pivot-designer` and the reason. Its CLI reads its own `--history`
JSON (`detect_stagnation.py:393`); the auditor does not write it.

## 6. Import schemas (Full Audit and Standard inputs)

All JSON imports: strict loader (8.3), `schema` and `schema_version` required,
`run_id` and `strategy_version` must equal the manifest's, unknown keys are
notes. Dates are `YYYY-MM-DD`. Numbers are finite, never bool.

### 6.1 Trial ledger (`strategy_trial_ledger` 1.0)

| Field | Type / allowlist |
|---|---|
| `history_completeness` | `complete` \| `partial` \| `unknown` |
| `selection_rule` | str |
| `sharpe_unit` | `per_period` \| `annualized` |
| `periods_per_year` | int > 0 (required when `annualized`) |
| `effective_trials` | number >= 1 \| null |
| `effective_trials_method` | str \| null (required when `effective_trials` set) |
| `trials` | list of `{"trial_id": str, "date": date, "params": object, "sharpe": number \| null, "selected": bool, "discarded_reason": str \| null}`; exactly one `selected: true` |
| `holdout` | `{"period": {"start","end"} \| null, "access_count": int >= 0, "reused": bool}` |

`params` is never echoed (may hold anything); only counts are reported.

### 6.2 Perturbation evidence (`strategy_perturbation_evidence` 1.0)

| Field | Type / allowlist |
|---|---|
| `execution` | `{"kind": "same_code_replay" \| "independent_implementation", "runner": str, "runner_version": str, "seed": int \| null}` |
| `cutoff_date` | date |
| `comparison_window` | `{"start": date, "end": date}`; `end` must be before `cutoff_date` minus `execution_lag_sessions` sessions, else `schema_invalid` |
| `execution_lag_sessions` | int >= 0; must equal `claim.trading_clock.execution_lag_sessions` |
| `perturbed_inputs` | non-empty list of str |
| `perturbation_method` | `shuffle_future_rows` \| `replace_future_with_noise` \| `truncate_future` |
| `untested_inputs` | list of str |
| `result` | `{"decisions_changed": int >= 0, "weights_changed": int >= 0, "nav_changed": int >= 0, "first_changed_date": date \| null, "max_abs_weight_diff": number >= 0, "max_abs_nav_rel_diff": number >= 0}` |
| `tolerance` | `{"weight_abs": number >= 0, "nav_rel": number >= 0}` |

Consistency: all counts zero iff `first_changed_date` is null.

Producer tolerance: `tolerance.weight_abs` and `tolerance.nav_rel` are echoed in
the probe's `criterion`. A tolerance above the auditor cap (`weight_abs` 1e-6,
`nav_rel` 1e-6, echoed) means a real change could be hidden: the unchanged
result is WARN floor HOLD (`perturbation_tolerance_too_loose`) instead of PASS.

### 6.3 Replay evidence (`strategy_replay_evidence` 1.0)

| Field | Type / allowlist |
|---|---|
| `replay_kind` | `same_code_replay` \| `independent_implementation` |
| `code_ref` | `{"repo": str, "commit": str}` \| null |
| `code_artifact_id` | id \| null (hashed only) |
| `data_artifact_ids` | list of ids |
| `environment_artifact_id` | id \| null |
| `seed` | int \| null |
| `replayed_series_id` | id of a series with role `replayed_strategy` |
| `producer_claimed_result` | `{"first_divergence_date": date \| null, "max_abs_nav_rel_diff": number}` (reported, not trusted) |

The auditor recomputes divergence itself from the replayed series (origin
`replayed`). Tolerance by kind, echoed in `criterion`:

- `same_code_replay`: `nav_rel` 1e-9 (deterministic rerun should match to
  float noise).
- `independent_implementation`: PASS when daily `nav_rel` stays within 1e-4
  and the final cumulative return is within the 3.4 percent tolerance. Beyond
  that but within the 3.4 percent materiality threshold (1 pp): WARN floor HOLD.
  Beyond materiality: FAIL floor INSUFFICIENT_EVIDENCE. Never INVALID; only a
  `same_code_replay` divergence is INVALID (A1 table). The first divergence
  date is always listed.

A disagreement between `producer_claimed_result` and the recomputation is a
WARN floor INSUFFICIENT (`replay_claim_mismatch`).

### 6.4 Sensitivity evidence (`strategy_sensitivity_evidence` 1.0)

| Field | Type / allowlist |
|---|---|
| `primary_metric` | must equal `claim.primary_metric.name` |
| `comparator_series_id` | must equal the claim's |
| `base_improvement` | number |
| `execution` | as 6.2 |
| `variants` | list (>= 1) of `{"variant_id": str, "kind": "start_date" \| "rebalance_month" \| "adjacent_parameter" \| "execution_delay" \| "ablation", "description": str, "improvement": number}` |
| `predeclared_grid` | bool |

### 6.5 Fills CSV

Header: `date,symbol,side,quantity,price,fees,decision_date`.
`date`, `decision_date`: dates; `symbol`: `^[A-Za-z0-9._:-]{1,32}$`; `side`:
`buy` \| `sell` \| `short` \| `cover`; `quantity`: finite > 0; `price`: finite
> 0; `fees`: finite >= 0 in `claim.units.currency`. One row per fill. Symbols are
never echoed except as a count of distinct symbols.

### 6.6 Episodes and distributions CSV

Episodes: `entry_date,exit_date` with `exit_date >= entry_date`.
Distributions: `date,amount_per_unit` with finite `amount_per_unit >= 0`.

## 7. Report schema v1 and disposition

### 7.1 `audit.json`

`json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False,
allow_nan=False) + "\n"`, as `check_research_panel.py:152-164`. No wall-clock
field; optional `--generated-at` echoed under `generated_by`
(`research-panel-contract.md:227-228`).

| Key | Content |
|---|---|
| `schema`, `schema_version` | `trading_strategy_audit_report`, `1.0` |
| `run_id` | from manifest |
| `requested_mode`, `achieved_mode` | 7.2 |
| `claims` | claim echo (whitelisted fields, 8.1) with provenance labels; `reported_metrics` with origin `reported` |
| `checks` | ten records, 7.4 |
| `disposition` | one of five |
| `blocking_reasons` | every blocker, 7.3 |
| `next_actions` | `[{action, check_id, detail}]`, including the smallest test that could change the disposition |
| `generated_by` | `{"tool": "audit.py", "auditor_version": str, "generated_at"?: str}` |
| `manifest` | `{"name": basename, "sha256": hex}` |
| `artifacts` | `{id, role, producer, producer_version, path, sha256_declared, sha256_actual, status: verified \| hash_checked_unprocessed \| quarantined, reasons, unverified_upstream_reasons?}` |
| `series_validation` | per series probes (3.2) plus pair `alignment` probes |
| `missing_evidence` | `{check_id, probe_id, class, artifact_role, description}` per NOT_TESTED testability or advancement probe |
| `stopping_guidance` | text when holdout reuse or repeated tuning was found |
| `redactions` | count of redacted substrings (never the content) |
| `trade_authorization` | always `NOT_AUTHORIZED` (as residual-edge-analyzer, `:1127`) |

### 7.2 Mode

- `standard_audit`: the strategy series is hash- and scope-verified, its own
  3.2 probes have no FAIL, and it covers `claim.period`. Problems in control or
  portfolio series, or in their alignment with the strategy, do not affect this.
- "Verified" in this section means hash-checked, scope-bound and schema-valid
  (4.1). In PR 1 no replay or perturbation schema validator exists, so
  `achieved_mode` is capped at `standard_audit` there; a `full_audit` request is
  reported as requested `full_audit`, achieved `standard_audit`, reason
  `full audit importers not implemented in this version`.
- `full_audit`: standard achieved, plus verified `frozen_rules_artifact`,
  `code_artifact` or `code_ref`, `environment_artifact`, at least one data
  artifact, at least one seed, one verified replay and one verified perturbation.
- Otherwise `quick_review`, which always adds blocker `quick_review_only`, floor
  INSUFFICIENT_EVIDENCE (Quick Review alone cannot advance).

### 7.3 Blockers and disposition

Blocker: `{"code", "check_id" | null, "probe_id" | null, "floor", "message",
"artifact_id" | null, "affected": [...]}`.

First matching rule; `blocking_reasons` always lists every blocker:

1. INVALID_BACKTEST: any INVALID floor blocker (A1 material contradiction, A1
   replay divergence, A2 perturbation change, A4 impossible fill). Next actions
   name affected results and require a corrected run.
2. INSUFFICIENT_EVIDENCE: any INSUFFICIENT floor blocker (testability failures,
   quarantined declared artifacts, `quick_review_only`, unresolved reproduction,
   upstream not-evaluable). Next actions copy `missing_evidence`.
3. ARCHIVE: a predeclared stop rule (2.2 definition) is met from verified
   evidence (`risk_limit_breached` from A1 recomputed MDD,
   `improvement_ruled_out` from A5). The issue's order is kept strictly: rule 2
   runs first, so every testability item (claim fields, calendar, verified
   strategy series, declared comparator, at least 126 aligned days, goal inputs)
   must be met. Advancement imports are not needed: with those testability
   items met, a verified NAV breaching a predeclared limit archives even with
   A2/A4/A7 NOT_TESTED. A max-drawdown interval labelled `distorted` (A5) never
   sets `improvement_ruled_out`, so it cannot trigger ARCHIVE.
4. HOLD: any HOLD floor blocker (including `stop_rule_met_retrospective`), or
   `rule_frozen` false (blocker `rule_not_frozen`), or a retrospective
   `primary_metric`,
   `min_worthwhile_improvement` or `comparator_series_id` (blocker
   `criteria_retrospective`).
5. SHADOW_REVIEW_CANDIDATE: no blockers at all, and every applicable check has
   no probe in FAIL or NOT_TESTED among its testability and advancement probes.
   Next actions recommend human review for prospective paper observation only.
6. Fallback HOLD with blocker `disposition_fallback` and an internal-consistency
   note. Section 4.1 guarantees it should not trigger; a test proves that for
   every combination class (9.4), and the fallback keeps the output safe if a
   future edit breaks the guarantee.

No score is an input. A test asserts disposition is invariant to
`quality_score` and `DEPLOY`.

### 7.4 Per-check record

`{"id", "title", "applicability": "applicable" | "not_applicable",
"applicability_reason", "status", "evidence_origin": [sorted],
"artifact_refs": [{"artifact_id", "sha256"}], "observed", "criterion",
"severity": "blocker" | "warning" | "info" | "none", "disposition_floor",
"reason", "next_action", "notes": [str], "probes": [{"id", "class", "status",
"evidence_origin", "observed", "criterion", "reason", "scope"?}]}`.
The check's `required` flag in the issue maps to `class` per probe; a check-level
`advancement_required` bool is true if any probe is testability or advancement.

## 8. Output safety

### 8.1 Whitelist

Only these reach `audit.json`: manifest claim fields from 2.2, artifact
metadata from 2.3, series metadata from 2.5, computed aggregates and dates,
and the upstream fields listed per adapter in section 5. Never: CSV data rows,
trial `params`, fill symbols, upstream `declarations` blobs, `command` strings
(manifoldbt `command` is not echoed), file contents of `report_document`,
`screenshot`, `code_snapshot` or `environment_record`.

Dates listed as examples (gaps, misalignment) are capped at 20.

### 8.2 Redaction pass

Before writing, every string in the report passes `auditor_redact.redact`,
except sha256 hashes, parsed dates and allowlisted enum values. Regex-validated
user strings are included: artifact `path`, `run_id`, `ticket_id`, strategy
name and version, series and artifact ids, producer names. Redaction cannot
change a hash, so ids keep their identity in `audit.json` only through the
manifest sha256; a redacted id is shown as `[REDACTED]` with a stable suffix
(first 8 hex of sha256 of the original) so rows stay distinguishable. Patterns:

- `(?i)\b(api[_-]?key|apikey|secret|token|password|passwd|authorization|bearer|access[_-]?key)\b\s*[:=]?\s*\S+`
- query parameters `(?i)([?&](apikey|api_key|token|key|secret)=)[^&\s]+`
- account-like digit runs `(?<![0-9])\d{8,}(?![0-9])` and
  `(?<![A-Za-z0-9])[A-Z]{2,4}-?\d{6,}(?![0-9])` (lookarounds, not `\b`, so runs
  inside `abc12345678` are caught). Dates are emitted from parsed values, so
  `2024-01-02` is never mistaken for an account number.
- e-mail addresses
- strings over 2,000 characters are truncated with a marker

Replacement `[REDACTED]`; `redactions` counts them. Tests:
`test_redaction.py::test_api_key_in_claim_note_redacted`,
`::test_account_number_in_upstream_reason_redacted`,
`::test_csv_rows_never_echoed` (a sentinel value in a CSV row is absent from all
three outputs), `::test_trial_params_never_echoed`,
`::test_account_number_in_path_run_id_ticket_redacted`,
`::test_digit_run_inside_token_redacted`, `::test_dates_not_redacted`,
`::test_unverified_upstream_reasons_capped`.

### 8.3 Strict JSON loader

`json.loads(text, parse_constant=reject, object_pairs_hook=unique)`, catching
`ValueError` (includes the int-digit limit `int` raises above 4,300 digits),
`RecursionError` and `UnicodeError`. Then a recursive scan: every `float` must be
finite; every `int` is converted with `float(x)` inside `try/except
(OverflowError, ValueError)` and must be finite, so `1e309` and huge integers
are both rejected. `bool` is never accepted where a number is expected.

### 8.4 Renderers

`audit.md` and `audit.html` are rendered from the parsed `audit.json` dict only.

- Markdown: untrusted strings HTML-escaped (`& < > " '`), then `| \` * _ [ ] ( ) #`
  escaped, newlines replaced by spaces.
- HTML: `html.escape(s, quote=True)` everywhere; no `<script>`, no event
  handlers, no external URLs, inline `<style>`; CSP meta `default-src 'none';
  style-src 'unsafe-inline'`. Rows carry `data-check-id`, `data-status`,
  `data-probe-id`, blockers `data-blocker-code`, so tests parse with
  `html.parser`.
- Both show disposition, every blocker, every check and probe with status and
  origin (including optional probes that FAIL, so the three formats agree),
  A2 tested/untested inputs, missing evidence, next actions, and the fixed line
  "research only; not approval to trade".
- Hashes: md and html show the first 12 hex characters; full hashes stay in
  `audit.json`. detect-secrets excludes `.json`, `.csv` and `.md` but not `.html`
  (`.pre-commit-config.yaml:44-51`); 12 characters are below the entropy
  plugins' practical trigger. The implementation verifies this by running
  `pre-commit run detect-secrets --files <expected html>`; if it still flags,
  add `.html` under `assets/examples/` to the hook's `exclude` and say so in the
  PR (see Q9).

Output location: `<output-dir>/trading_strategy_audit_<manifest_sha256[:12]>/`
with `audit.json`, `audit.md`, `audit.html`, written to temporary names and
`os.replace`d. No untrusted string reaches a filename.

## 9. Tests and fixtures

`fixture_builder.py` writes synthetic fixtures into `tmp_path` with fixed seeds;
hashes are computed at build time, never written as hex literals in `.py`
(detect-secrets scans Python). Committed examples live under `assets/examples/`,
never `reports/` (`scripts/check_private_data_paths.py:11-14` treats `reports`
as private).

### 9.1 Acceptance checkbox mapping (issue text verbatim)

| # | Acceptance checkbox (verbatim) | Tests | Fixture | PR |
|---|---|---|---|---|
| 1 | A screenshot with exceptional results yields `INSUFFICIENT_EVIDENCE`. The report lists exactly which files would enable independent checks. | `test_acceptance.py::test_screenshot_only_insufficient_evidence`, `::test_screenshot_only_lists_exact_missing_files` (asserts `missing_evidence` equals an expected list) | `screenshot_only`; `assets/examples/quick-review/` | 1 |
| 2 | Known NAV 100 → 120 → 90 → 108 gives a 25% peak-to-trough loss and 8% cumulative gain. Missing fills leave trade reconciliation untested. Duplicate dates, unexplained gaps and mismatched runs cannot silently pass. | `test_series.py::test_known_nav_path_drawdown_and_cumulative`, `::test_returns_series_matches_nav_path`; `test_acceptance.py::test_missing_fills_leaves_reconciliation_not_tested` (claim reports `trade_count`; probe NOT_TESTED, HOLD blocker, not INSUFFICIENT), `::test_no_fills_no_trade_claim_not_blocking`, `::test_fills_without_reported_counts_derived`, `::test_trade_count_round_trips_vs_fills`, `::test_convention_missing_not_tested`, `::test_duplicate_dates_block`, `::test_unexplained_gap_blocks_and_explained_gap_is_note`, `::test_mismatched_run_id_quarantined`, `::test_mismatched_period_quarantined`, `::test_mismatched_ticket_quarantined` | `nav_known_path`, `duplicate_dates`, `unexplained_gap`, `mismatched_run` | 1 |
| 3 | A future-row perturbation that changes an earlier decision yields `INVALID_BACKTEST` despite an excellent upstream score. An unchanged control only passes for the tested inputs. | `test_acceptance.py::test_perturbation_change_invalid_despite_deploy`, `::test_unchanged_perturbation_passes_only_tested_inputs`, `::test_untested_decision_input_holds` | `perturbation_leak`, `perturbation_clean` | 2 |
| 4 | Returns identical to the exposure-matched control do not support a timing claim. Unknown trials yield no fabricated adjustment. Reused holdouts are disclosed. | `::test_identical_to_control_not_supported`, `::test_illustrative_timing_case_holds` (issue's 70% control), `::test_hindsight_control_is_diagnostic_only`, `::test_unknown_trials_no_dsr`, `::test_unknown_trials_selection_adjusted_insufficient`, `::test_reused_holdout_disclosed_never_fresh` | `control_identical`, `illustrative_timing`, `unknown_trials`, `reused_holdout` | 2 |
| 5 | A stale panel hash, an unapproved gate flag, an upstream blocker or `REVIEW_REQUIRED` prevents advancement. All reasons survive rendering. | `test_adapters.py::test_stale_panel_input_hash_blocks`, `::test_unpinned_panel_not_tested`, `::test_check_hash_recompute_mismatch_blocks`, `::test_unknown_checker_version_quarantined`, `::test_panel_warn_status_retains_findings`, `::test_unapproved_gate_flag_holds`, `::test_retrospective_gate_flag_opt_in_rejected`, `::test_backtest_expert_blockers_all_preserved`, `::test_not_evaluable_floor_insufficient`, `::test_residual_review_required_blocks_even_with_residual_edge`; `test_render.py::test_all_blocking_reasons_in_md_and_html` | `stale_panel_hash`, `unapproved_gate_flag`, `upstream_blocker`, `residual_review_required` | 2 |
| 6 | A costly hedge is assessed on funded stress benefit and normal-period drag. Removing the base portfolio leaves that contribution unverified. | `::test_hedge_funded_stress_benefit_and_drag_computed`, `::test_hedge_without_base_portfolio_unverified` | `hedge_funded`, `hedge_no_base` | 2 |
| 7 | Include positive, inconclusive and stopping-rule fixtures reaching `SHADOW_REVIEW_CANDIDATE`, `HOLD` and `ARCHIVE` respectively. JSON, Markdown and HTML agree. Escape untrusted text and verify submissions cannot execute code. | `::test_positive_shadow_review_candidate`, `::test_inconclusive_hold`, `::test_stopping_rule_archive_without_advancement_imports`, `::test_retrospective_stop_rule_cannot_archive`; `test_render.py::test_json_md_html_agree`, `::test_injection_strings_escaped`; `test_no_code_execution.py::test_audit_never_spawns_or_imports`, `::test_scripts_have_no_dangerous_imports` | `standard_positive`, `inconclusive`, `stopping_rule`, `injection_text` | 1 (risk-limit ARCHIVE, render, no-exec), 2 (SHADOW, interval HOLD, improvement ARCHIVE) |
| 8 | Add `skills/trading-strategy-auditor/` with English instructions, references, sample inputs/outputs, scripts, tests and `requirements.txt`. Register as a research-only beta under `strategy-research`. Document the optional workflow handoff. | `test_skill_contract.py::test_layout_files_exist`, `::test_skill_md_frontmatter`, `::test_examples_regenerate_byte_identical`, `::test_skills_index_entry`, `::test_handoff_documented_workflows_unchanged` | repo files | 1 |
| 9 | Update EN/JA docs, indexes, catalogs, API matrices and READMEs. Refresh generated metadata and Navigator, package the skill, sync the backtesting plugin and pass repository validation, docs, packaging and offline tests. | repository gates (10.2) | - | 1 (and re-run in 2) |

### 9.2 Untrusted-input failure matrix (`test_io_failure_modes.py`)

"Manifest" rows exit 2 without a report. Other rows write a report, exit 0.

| Input | Case | Expected |
|---|---|---|
| manifest | missing, directory, FIFO | exit 2 |
| manifest | non-UTF-8 | exit 2 (`except (OSError, UnicodeError)`) |
| manifest | JSON syntax error, top-level list/string | exit 2 |
| manifest | wrong `schema`/`schema_version`, incl. non-string | exit 2 |
| manifest | `NaN`, `Infinity`, `1e309`, a 5,000-digit integer | exit 2 |
| manifest | 100,000-deep nesting, duplicate keys, > 16 MiB | exit 2 |
| claim enum | each enum as list / dict / number / bool / null / unknown string | `manifest_invalid` blocker, INSUFFICIENT, no exception |
| claim number | bool where number expected | `manifest_invalid` |
| artifact path | `../x`, `/etc/passwd`, `C:x`, `a\\b`, `a/./b`, empty | `path_invalid` |
| artifact | symlinked file (inside or outside), symlinked parent dir | `symlink_rejected` |
| artifact | missing; FIFO | `unreadable` / `not_regular_file`, no hang |
| artifact | hash mismatch; uppercase or 63-char hash | `sha256_mismatch` / `manifest_invalid` |
| artifact | > 16 MiB; grows after `fstat` (patched reader) | `too_large` |
| upstream JSON | non-UTF-8, syntax error, NaN, 1e309, huge int, wrong top type, YAML | `parse_error` / `schema_invalid` / `unsupported_format` |
| upstream enum | `decision`, `status`, `checker_version`, `decision_eligibility`, `verdict.status`, `gate_flags[i]`, `blocking_reasons[i]`, `empirical_review.decision`, import enums of section 6, each as list / dict / number / bool / null / unknown string | `schema_invalid`, quarantine, blocker, no `TypeError` |
| upstream | backtest-expert `DEPLOY` with reasons; `REJECT` without | `schema_invalid` |
| CSV | non-UTF-8, duplicate header, both/neither value column, `gross_return` | series probe FAIL |
| CSV value | `nan`, `inf`, `1e309`, `1_000`, ` 1 `, empty, `0` nav, negative nav, `net_return <= -1` | `finite` FAIL |
| CSV date | `20240102`, `2024-1-2`, `2024-02-30`, unsorted, duplicate | FAIL |
| CSV size | 200,001 rows | `too_large` |
| control series | misaligned with strategy | pair `alignment` FAIL; strategy still verified; `achieved_mode` stays `standard_audit` |
| output dir | not writable | exit 1, no partial files |

### 9.3 CLI exit codes

| Code | When | Basis |
|---|---|---|
| 0 | report written, any disposition | issue: continue with useful checks |
| 1 | output not writable, or unexpected internal error (stderr) | CLAUDE.md:960-961 |
| 2 | argparse usage error; manifest unusable | argparse default; `check_research_panel.py:13` precedent |

No `except ImportError` exists (stdlib only), so the `import-error-exit1` rule
(`scripts/check_cli_error_conventions.py:11-17`) does not apply. Every error
print goes to `sys.stderr` (`:7-10`).

### 9.4 Other unit tests

- `test_disposition.py::test_exactly_one_disposition_per_class`: table-driven
  over the cross product of {no blockers, HOLD only, INSUFFICIENT only,
  INVALID only, mixed} x {stop rule met predeclared, met retrospective, not met}
  x {all applicable checks PASS, an advancement probe NOT_TESTED, an
  advancement probe WARN, an optional probe FAIL with INVALID floor, an info
  note only} x {achieved quick, standard, full} x {rule_frozen true, false}.
  Asserts exactly one disposition from the expected table, that `disposition_fallback`
  never fires, and that all blockers are listed. Additional dimension
  {declared_consistency probes: both PASS, `declared_clock` WARN,
  `dividend_treatment` FAIL}, so the PASS path of A2 `declared_clock` and A3
  `dividend_treatment` is covered.

  Expected results for the "met retrospective" stop-rule rows (no other
  blockers unless stated): blocker `stop_rule_met_retrospective` (HOLD) is
  present and the disposition is HOLD; with an added INSUFFICIENT blocker,
  INSUFFICIENT_EVIDENCE; with an added INVALID blocker, INVALID_BACKTEST; it is
  never ARCHIVE or SHADOW_REVIEW_CANDIDATE. "Met predeclared" with an
  INSUFFICIENT blocker gives INSUFFICIENT_EVIDENCE (strict order), with only HOLD
  blockers gives ARCHIVE.
- `test_acceptance.py::test_stopping_rule_archive_without_advancement_imports`:
  fixture has a verified strategy NAV breaching a predeclared `risk_limits`, a
  verified aligned comparator with at least 126 return days, all claim fields
  and calendar, and no fills, perturbation, sensitivity, ledger or control.
  Expects ARCHIVE and lists the HOLD blockers from the missing advancement
  evidence. Companion `::test_stopping_rule_without_comparator_insufficient`
  expects INSUFFICIENT_EVIDENCE.
- `::test_stop_rule_requires_predeclared_inputs`: predeclared stop rule with
  retrospective `risk_limits` gives `stop_rule_met_retrospective` and HOLD.
- `::test_info_notes_do_not_degrade_status` (provider limits, accepted gate flag).
- `test_stats.py`: same seed same output, different seed differs, block length 1
  equals iid sampling, circular wrap covers the last index, sign follows
  direction, interval contains the true mean on a constant-difference series,
  DSR worked example in the docstring, DSR denominator guard.
- `test_floats.py::test_no_builtin_sum_on_floats` (AST scan of `scripts/`
  for `sum(` calls) and `::test_fsum_results_stable` (fixed vectors whose
  builtin-sum result differs between 3.11 and 3.12 algorithms).
- `test_checks_goal_matrix.py`: probe classes for every goal x scope.
- `test_series.py::test_nav_anchor_and_return_date_alignment`,
  `::test_period_truncation_anchor`, `::test_short_period_cagr_not_tested`.

Coverage floor 70% (`config/ci-test-policy.yaml:9-10`); target 90%+. Bootstrap
fixtures use n about 260 and 1,000 resamples; suite under 60 s locally.

## 10. Registration

### 10.1 Checklist

Counts move 84 to 85 skills (`skills/trading-skills-navigator/SKILL.md:21`,
`docs/en/skill-catalog.md:13`, `docs/ja/skill-catalog.md:13`).

| Step | File(s) | Command or edit | Enforced by |
|---|---|---|---|
| 1 | `skills-index.yaml` | entry after `trading-skills-navigator`: `display_name: Trading Strategy Auditor`, `category: strategy-research`, `status: beta`, `operational_role: {type: research_only}`, `summary`, `timeframe: research`, `difficulty: advanced`, integrations `local_calculation` (calculation, not_required) and `csv_input` (local_file, required), `inputs`, `outputs`, `workflows: []`; no `verification` block (production only) | `validate_skills_index.py` (enums `:42-73`), `--strict-metadata`, `--strict-workflows` (ci.yml:212-229) |
| 2 | `scripts/generate_skill_docs.py` | add to `HAND_WRITTEN` (`:34-53`), keeping it out of `_compute_nav_orders` (`:1229-1245`) so later-alphabet generated pages do not shift; same as PR #1056 for `failed-rally-screener` | `generate_skill_docs.py --check` (ci.yml:248) |
| 3 | `docs/{en,ja}/skills/trading-strategy-auditor.md` | hand-written ★ guides, `generated: false`, `nav_order: 105` (current max 104) | `docs-completeness` hook |
| 4 | `docs/{en,ja}/skills/index.md`, EN catalog matrix | `python3 scripts/generate_skill_docs.py` (no flags), then revert unrelated refreshed rows | review |
| 5 | `docs/en/skill-catalog.md`, `docs/ja/skill-catalog.md` | row in `## 6. Edge Research Pipeline` / `## 6. エッジリサーチパイプライン` (`:235`); API matrix rows (both list No-API skills, e.g. EN `:384`, JA `:382`); 84 to 85 (`:13`) | `check_skill_catalog.py` (`:51`, `:67`) |
| 6 | README.md, README.ja.md, CLAUDE.md, catalog role matrix | `python3 scripts/generate_catalog_from_index.py` | `--check` (ci.yml:260) |
| 7 | quality dashboards | `python3 scripts/generate_quality_dashboard.py` | `--check` (ci.yml:267) |
| 8 | navigator SKILL.md | 84 to 85 (`:21`) | `test_recommend.py::test_skill_md_advertised_counts_match_metadata` (`:1013-1022`) |
| 9 | navigator snapshot | `python3 skills/trading-skills-navigator/scripts/build_snapshot.py` | `--check` (ci.yml:274) |
| 10 | `plugins/backtesting/.codex-plugin/plugin.json` | add `./skills/trading-strategy-auditor` | `sync_plugin_skills.py --check` (ci.yml:304) |
| 11 | plugin descriptions | `plugins/backtesting/.claude-plugin/plugin.json:4`, `.codex-plugin/plugin.json:4`, `.claude-plugin/marketplace.json:47` say 14 while the list has 15; set 16 and note the old off-by-one | review |
| 12 | plugin copies | `python3 scripts/sync_plugin_skills.py` | `--check` |
| 13 | packages | `python3 scripts/package_skills.py --skill trading-strategy-auditor`, `--skill trading-skills-navigator` | `package_skills.py --check` (ci.yml:301), `check_package_drift_for_changed_skills.py` (ci.yml:298) |
| 14 | `pyproject.toml` testpaths | add the tests dir (cosmetic) | - |
| 15 | deps | `# stdlib-only: packaged scripts use the Python standard library only.` | `check_skill_deps.py check` (`:55`, `:866-884`); add a `--help` smoke contract although stdlib skills are not required to (`:549-559`) |
| 16 | skillsets, workflows | none (Q4); `workflows/strategy-research-pipeline.yaml` unchanged | - |

### 10.2 Verification commands

```bash
python3 scripts/validate_skills_index.py --strict-metadata --strict-workflows
python3 scripts/generate_skill_docs.py --check
python3 scripts/generate_catalog_from_index.py --check
python3 scripts/check_skill_catalog.py
python3 scripts/generate_quality_dashboard.py --check
python3 skills/trading-skills-navigator/scripts/build_snapshot.py --check
python3 scripts/package_skills.py --check
python3 scripts/sync_plugin_skills.py --check
python3 scripts/check_skill_deps.py check
python3 scripts/check_cli_error_conventions.py
python3 scripts/check_complexity_ratchet.py
python3 scripts/check_doc_cli_examples.py validate
python3 scripts/check_skill_doc_parity.py --check
python3 -m pytest skills/trading-strategy-auditor/scripts/tests skills/trading-skills-navigator/scripts/tests -q
pre-commit run --all-files
git fetch origin main && git merge-tree --write-tree origin/main HEAD
```

## 11. PR split

Estimate after this revision: engine 2,800-3,300, tests 2,400-2,900, SKILL.md
and references 1,100-1,300, examples 1,500-2,000 (mostly data), guides 500-700,
registration 100-150; about 7,000-8,500 reviewable lines plus about 5,000
generated. Too large for one review.

**PR 1, core and registration (`Refs #1066`).** Manifest, I/O safety, strict
JSON, redaction, series validation and metrics, A1 (without replay), A2
`declared_clock` (without the manifoldbt cross-check), A3 info and
`dividend_treatment` probes, A4 `fills_sanity` and `trade_reconciliation`, A9 and A10
computations from supplied series (no bootstrap), stop rule
`risk_limit_breached`, requirement classes, disposition with fallback, report
schema, renderers, CLI, all registration. Everything that needs PR 2 code
(bootstrap, DSR, section 6 imports except fills, five adapters) records
NOT_TESTED with reason `not implemented in auditor 1.0.0-pr1` and the probe's
class floor. Declared upstream and Full Audit artifacts are hash-checked and
listed with artifact status `hash_checked_unprocessed` (not `verified`, not
quarantined); their probes are NOT_TESTED with that reason, floor HOLD.
`achieved_mode` is capped at `standard_audit`. Acceptance rows 1, 2, 8, 9 and the
risk-limit ARCHIVE, rendering and no-execution parts of row 7. The A5 paired
interval is a testability probe for inputs only: PR 1 checks the comparator and
sample size (testability) and leaves the interval outcome NOT_TESTED with a HOLD
floor, so a well-formed Standard run ends HOLD, not INSUFFICIENT. PR 1 SKILL.md
and both guides say plainly: most real runs end INSUFFICIENT_EVIDENCE or HOLD
in this version; SHADOW_REVIEW_CANDIDATE is not reachable until the evidence
importers ship. About 3,500 reviewable lines. Green on its own: every gate in
10.2 passes and the disposition table test covers the PR 1 classes.

**PR 2, evidence (`Closes #1066`).** Bootstrap and DSR, perturbation, replay,
sensitivity and trial-ledger imports, five adapters, A5-A8 outcomes,
`improvement_ruled_out`, acceptance rows 3-7, examples
`illustrative-timing-hold` and `standard-positive`, guides updated to remove
the PR 1 limitation note. Every checkbox matched before `Closes`.

If the owner keeps one PR, commit in these two halves.

## 12. Open questions (recommended default first)

- **Q2. Output naming.** Default `<output-dir>/trading_strategy_audit_<manifest
  sha12>/audit.{json,md,html}`. The issue names `audit.json`; CLAUDE.md:52 asks
  for `<skill>_<analysis-type>_<date>`.
- **Q3. Unapproved gate flag floor.** Default HOLD. Alternative
  INSUFFICIENT_EVIDENCE. Stale hash is INSUFFICIENT either way.
- **Q4. Skillset.** Default: do not add to `skillsets/strategy-research.yaml`.
- **Q5. Thresholds.** Defaults: fragility share 0.8, concentration 0.5,
  single-window share 0.5, 126 aligned days, `cost_stress_min_bps` 10,
  materiality 1 pp / 0.10 Sharpe / 1 trade / 5% costs. All echoed in
  `criterion`.
- **Q7. Income measures** inside A5 `goal_measure`.
- **Q8. Upstream design review** non-PASS as a HOLD blocker.
Resolved by coordinator decisions: Q1 and Q6 (sections 3.4 and 4.1); Q9 keeps
the default (12-character hash prefixes in md/html, verified with the hook,
example-HTML exclusion only as fallback); Q10 keeps the default (panel WARN
maps to PASS with warning findings as notes); Q11 keeps the bootstrap in PR 2.

## 13. Review responses

All P0, P1, P2 and nit items were checked against the code and adopted.
Notes where the adoption needed a choice:

- **P0-1/P0-2.** Implemented as the `info` class (notes) and rule 5 "no blockers
  and no FAIL/NOT_TESTED in testability or advancement probes". Because every
  non-PASS testability/advancement probe emits a blocker, rule 5 and the
  fallback are consistent; the fallback still exists as a safety net.
- **P1-3.** Testability is limited to section 4.1's list. I kept two items the
  reviewer did not name explicitly: the base portfolio for portfolio, hedge and
  diversifier claims, and goal inputs for income and rebound claims. Those
  claims cannot be evaluated without them, which fits the decision's own test;
  acceptance row 6 also says the contribution is "unverified".
- **P1-4.** A1 `upstream_inputs_consistency` mismatch floors at INSUFFICIENT,
  not HOLD: a disagreement between a declared run's inputs and its series is a
  binding doubt, which rule 2 covers.
- **P1-5.** Verified: contract `research-panel-contract.md:230-233` and
  `equity_inputs.py:25-55`; `checker_version` allowlist is {`1.2.0`}
  (`check_research_panel.py:32`, `equity_inputs.py:36-37`).
- **P1-7.** Verified: CI runs 3.11 (`ci.yml:26`) while `pyproject.toml:13`
  allows up to 3.13, and 3.12 changed float `sum()`.
- **P2 detect-secrets.** Verified the exclude regex covers `.json/.csv/.md`
  only (`.pre-commit-config.yaml:51`). Chosen approach and fallback in Q9.
- **Nits.** Fixed: `--format json` (`review_strategy_drafts.py:849-854`);
  `analyze` is `:976-1149` and `run_check` `:198-270`, with the report dicts
  cited separately; short-period CAGR is NOT_TESTED; Sharpe uses zero risk-free
  only; trade count and costs are compared only in A4; the predeclared gate-flag
  opt-in is called out as stricter than data-quality-checker's rule (2.7).

No item was rejected.

### 13.2 Second review

All items were checked against the plan text (line numbers in the review
matched revision 2) and adopted. None rejected.

- **P0-A.** New `declared_consistency` subclass (4.1): the only probes that may
  PASS on `reported` origin, with `pass_basis` printed. A2 `declared_clock` and
  A3 `dividend_treatment` now have explicit PASS, WARN and FAIL conditions
  (4.3). `dividend_treatment` also runs as a pair probe when A3 is NA. The
  disposition table test gains a dimension covering their PASS path (9.4).
- **P1-B.** 2.2 and 7.3 rule 3 now state the strict order: ARCHIVE still needs
  every testability item, including the comparator and 126 aligned days.
  `test_stopping_rule_archive_without_advancement_imports` includes a
  comparator and no advancement imports; a companion test without the
  comparator expects INSUFFICIENT_EVIDENCE.
- **P1-C.** A met stop rule that is not predeclared, or whose inputs
  (`risk_limits`; `min_worthwhile_improvement`, `primary_metric`,
  `comparator_series_id`) are not predeclared, emits
  `stop_rule_met_retrospective` (HOLD). Expected results for the "met
  retrospective" rows are written in 9.4.
- **P2-8.** "Verified" import is defined as hash-checked, scope-bound and
  schema-valid (4.1, 7.2). PR 1 caps `achieved_mode` at `standard_audit` and
  lists unparsed artifacts as `hash_checked_unprocessed`.
- **P1-D.** `2 <= effective_trials <= raw trial count`, else NOT_TESTED; two tests.
- **P1-E.** Independent-implementation replay uses tolerance, then the
  materiality threshold with INSUFFICIENT floor; INVALID only for
  `same_code_replay` (A1 table and 6.3).
- **P2-1.** Any optional probe that emits a blocker now aggregates into the
  check status (4.1).
- **P2-2.** Every convention key is required, with a key table for all seven
  metrics including `total_return`. A missing or mismatching convention is
  NOT_TESTED at the class floor. Trade-count materiality is relative (2% of the
  reported count, minimum 1 trade). Fills yield both units; round trips are
  FIFO open/close pairs per symbol.
- **P2-3.** Redaction now covers path, `run_id`, `ticket_id` and other
  regex-validated strings, with a stable suffix so rows stay distinguishable.
  The digit regex uses lookarounds, and `unverified_upstream_reasons` is capped
  at 20 items. Four tests added.
- **P2-4.** Producer perturbation tolerances are echoed. Above the 1e-6 cap,
  an unchanged result is WARN/HOLD.
- **P2-5.** Sensitivity `base_improvement` is cross-checked against A5
  (mismatch WARN/INSUFFICIENT). `predeclared_grid: false` cannot PASS
  (WARN/HOLD).
- **P2-6.** No root within 1000 bps gives `c* = inf` and PASS.
- **P2-7.** A distorted drawdown interval never sets `improvement_ruled_out`,
  so it cannot ARCHIVE.
- **P2-9.** A3 relying on data-quality-checker reports only is documented as a
  known gap in 4.1, and in SKILL.md limitations. The generic import is
  deferred.
- **P2-10.** `trade_reconciliation` is defined for three cases:
  - fills present but no reported counts: derive from fills, PASS.
  - no fills but a trade-level claim: NOT_TESTED, HOLD, blocks SHADOW.
  - no fills and no trade-level claim: NOT_TESTED with no blocker.
- **P2-11.** `illustrative-timing-hold` is marked PR 2 in section 1.
