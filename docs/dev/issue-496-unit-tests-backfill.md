# Production unit-test evidence for issue #496

## Assessment on 2027-01-01

The production index has 64 skills. The 61 with executable helpers now have
18 unit-test passes and 43 documented gaps. The three knowledge skills have
no executable helpers. The earlier inventory predates the promotion of
`trade-performance-coach` and the reset of `edge-candidate-agent`.

The two reviews used the fixtures at `e81bdfc7` and the matrix rows on
Python 3.12.16. The [baseline](production-verification-baseline.yaml) records
the full commit and fingerprints.

| Skill | Tests passed | Evidence in the skill's own tests |
|---|---:|---|
| kanchi-dividend-review-monitor | 51 | `test_saved_queue_matches_schema_and_preserves_gaps` reads the actual queue. It checks all four statuses, the bundled schema, the missing period and the sign of the payout. Invalid ticker identities and an overflowing ratio leave both previous files intact. |
| kanchi-dividend-us-tax-accounting | 42 | `test_cli_writes_boundary_classifications_and_unknown_days` reads all seven columns from disk, checks the stock and REIT mappings and distinguishes missing holding days. An invalid later holding leaves the previous sheet intact. |

Run both commands for each ID above to reproduce the tests offline.

```bash
python scripts/ci_test_matrix.py install --check SKILL_ID
python scripts/ci_test_matrix.py run SKILL_ID
```

The separate instruction review covered both Kanchi commands, all four
documented `drawdown-circuit-breaker` examples and the `scenario-analyzer`
agent handoff. The scenario checks use local instructions and fixtures only.
Seven of the 38 production skills referenced by workflows now have an
instruction pass. The review also covered the Kanchi monitor's security
checklist after the CLI changes. Of the 26 skills that read API keys,
13 still lack a security pass. The collector tracks two more skills with
declared integrations and no credential reader. The monitor passed and
`edge-candidate-agent` remains unverified.

## Historical assessment on 2026-12-19

At `f081990fb2c65bd2a823ad5dc7addb09e3fd2f86`, 60 of 63 production skills had
executable helpers. Four additional skills met the unit-test criteria. The index
then recorded **16 passed, 44 not verified and 3 not applicable**. The twelve prior
passes retain their original assessment history. The input fingerprints introduced
here track future changes from this revision. They do not renew past assessments.

Run each row with the locked dev and CI environment. Replace `SKILL_ID` with a
skill below. Both commands exited 0 on Python 3.12.14, with 560 passes and no skips.

```bash
python3 scripts/ci_test_matrix.py install --check SKILL_ID
python3 scripts/ci_test_matrix.py run SKILL_ID
```

| Skill | Passed | Reviewed evidence under the skill's scripts/tests directory |
|---|---:|---|
| contrarian-setup-gate | 312 | `test_inputs_block_shape_for_all_three_steps`, `test_cli_full_trio_ready_for_plan`, `test_normalize_crowding_stale_beyond_max_age`, `test_cli_extreme_nesting_beyond_decoder_limit_produces_parse_error_report` |
| drawdown-circuit-breaker | 130 | `test_json_only_cli_creates_json_without_markdown`, `test_review_inclusive_loss_limits`, `test_out_of_range_derived_threshold_fails_without_report`, `test_count_session_boundaries`, `test_provider_failure_is_not_treated_as_a_holiday` |
| edge-strategy-designer | 76 | `test_main_generates_drafts_tickets_and_manifest`, `test_resolve_variants_limit_one_and_clamped_to_one`, `test_main_missing_concepts_file` |
| weekly-performance-digest | 42 | `test_full_digest`, `test_sections`, `test_same_day_range_is_accepted`, `test_inverted_date_range_exits_nonzero`, `test_invalid_date_exits_nonzero` |

The [baseline](production-verification-baseline.yaml) maps the tests to each helper.
The other seven verification axes are unchanged. The three script-free skills are
market-news-analyst, scenario-analyzer and us-stock-analysis.

### Review of the twelve earlier passes

The original evidence, including script counts and assertions, describes each
assessment at its recorded revision. The following checks explain which tests
support retaining those declarations at `f081990f`. Run the same commands above
for each ID and for `repo-scripts` to include shared contract tests. File names
refer to the skill's `scripts/tests/` directory unless a repository path is given.

| Skill | Evidence reviewed on 2026-12-19 |
|---|---|
| backtest-expert | `test_evaluate_backtest.py` now checks exact output keys, zero expectancy, gate boundaries and refusal to publish invalid inputs. |
| breakout-trade-planner | `test_plan_breakout_trades.py` checks schema 1.0 and order templates. Calendar, order builder and risk tests cover missing dependencies, early closes, invalid brackets and tick boundaries. |
| earnings-trade-analyzer | `test_cli_reports.py` checks the produced report, budget limits, unavailable history and measured zero. The coverage validator also has shared tests in `scripts/tests/test_evaluation_coverage.py`. |
| edge-candidate-agent | `test_auto_detect_main.py` checks emitted artifacts. Candidate and export tests reject invalid payloads and accidental overwrite. `test_price_bars_contract.py` covers the added bar helper. |
| exit-manager | `test_decision_contract.py` checks precedence and batch rejection. `test_input_validation.py` checks persisted JSON against stdout and fractional-cent stops. |
| futures-position-sizer | `test_futures_sizing.py` covers tick and geometry boundaries. `test_futures_position_sizer.py` checks output for sized and rejected trades, strict JSON and refusal to publish invalid geometry. |
| macro-regime-detector | `test_main_cli.py` checks JSON metadata and no publication for zero available components. Calculator, scorer and price-gap tests cover missing data, fallback prices and classification boundaries. |
| market-breadth-analyzer | `test_main_provenance.py` checks complete and partial row accounting and invalid dates. The added coverage helper is exercised through those reports and `scripts/tests/test_evaluation_coverage.py`. |
| pead-screener | `test_mode_b_input_errors.py` covers read, parse and validation failures. `test_price_gaps.py` compares healthy output with a fixture and distinguishes zero volume from unusable bars. |
| position-sizer | `test_position_sizer.py` checks the JSON schema, nonfinite CLI input, exact Kelly budgets, fractional floors and file collisions. |
| technical-analyst | `test_check_weekly_price_action.py` checks required fields and lookbacks. `test_generated_transport.py` and `test_price_bars_contract.py` cover retry exhaustion, redaction, missing prices and ordering. |
| trader-memory-core | `test_export_memory_positions.py` and `test_issue847_index_consistency.py` check snapshot contents, remaining quantities after trims and rejection of inconsistent records. |

## Remaining unit-test evidence

Run `python3 scripts/backfill_unit_tests_evidence.py --skip-run` to inspect the
candidate mappings. A missing name match can mean indirect coverage, and a missing
schema signal can mean the assertion uses different wording. The table lists what
still needs verification. It makes no claim that those tests failed or are absent.

| Skill | Evidence still needed |
|---|---|
| breadth-chart-analyst | Verify the CSV fetch and chart extraction paths alongside the ratio detector. The schema signal comes from test_detect_uptrend_ratio.py. |
| canslim-screener | Confirm the produced output schema in local fixtures. |
| cot-contrarian-detector | Confirm the produced output schema in local fixtures. |
| data-quality-checker | Map tests to `research_panel_checks.py`, `research_panel_io.py`. Confirm the produced output schema in local fixtures. |
| dividend-growth-pullback-screener | Confirm the produced output schema in local fixtures. |
| downtrend-duration-analyzer | Map tests to `downtrend_fmp_client.py`. Confirm the produced output schema in local fixtures. |
| dual-axis-skill-reviewer | Confirm the produced output schema in local fixtures. |
| earnings-calendar | Confirm the produced output schema in local fixtures. |
| economic-calendar-fetcher | Confirm the produced output schema in local fixtures. |
| edge-candidate-agent | Reassess the ticket writer and selection coverage audit together. Confirm distinct same-symbol exports and reconcile file counts with the daily report. |
| edge-concept-synthesizer | Confirm the produced output schema in local fixtures. Confirm failure handling on invalid input. |
| edge-hint-extractor | Confirm the produced output schema in local fixtures. |
| edge-pipeline-orchestrator | Confirm the produced output schema in local fixtures. |
| edge-signal-aggregator | Confirm the produced output schema in local fixtures. |
| edge-strategy-reviewer | Confirm the produced output schema in local fixtures. |
| exposure-coach | Confirm the produced output schema in local fixtures. |
| finviz-screener | Confirm the produced output schema in local fixtures. |
| ftd-detector | Confirm the produced output schema in local fixtures. |
| ibd-distribution-day-monitor | Confirm the produced output schema in local fixtures. |
| institutional-flow-tracker | Confirm coverage of track_institution_portfolio.py. A name match cannot establish the behavior of a placeholder. |
| kanchi-dividend-sop | Map tests to `thresholds.py`. Confirm the produced output schema in local fixtures. |
| market-environment-analysis | Confirm the produced output schema in local fixtures. |
| market-top-detector | Map tests to `price_bar_utils.py`. Confirm the produced output schema in local fixtures. |
| news-reaction-failure-analyzer | Reassess the generated transport and provenance helper after the #495 migration. The prior unit evidence predates that work. |
| options-strategy-advisor | Confirm the produced output schema in local fixtures. |
| pair-trade-screener | Map tests to `pair_fmp_client.py`. Confirm the produced output schema in local fixtures. |
| parabolic-short-trade-planner | Map tests to `market_data_adapter.py`, `atr_calculator.py`, `vwap.py`. |
| portfolio-manager | Confirm the output contracts of the CSV, normalization and reconciliation helpers. The schema signal comes from test_review_alpaca.py. |
| pre-trade-discipline-gate | Confirm the produced output schema in local fixtures. |
| sector-analyst | Confirm the produced output schema in local fixtures. |
| signal-postmortem | Confirm the produced output schema in local fixtures. |
| skill-designer | Confirm the produced output schema in local fixtures. |
| skill-idea-miner | Confirm the produced output schema in local fixtures. |
| skill-integration-tester | Confirm failure handling on invalid input. |
| stanley-druckenmiller-investment | Confirm the produced output schema in local fixtures. |
| strategy-pivot-designer | Confirm the produced output schema in local fixtures. |
| theme-detector | Confirm the CLI output contract and provider fallback paths across the full helper set. Individual ranking tests alone do not cover them. |
| trade-hypothesis-ideator | Map tests to `ideator_blueprint.py`, `ideator_provenance.py`, `ideator_review.py`. |
| trading-skills-navigator | Confirm the produced output schema in local fixtures. |
| uptrend-analyzer | `test_main_provenance.py` now checks the emitted JSON contract with full and partial sector coverage and refusal to publish without primary rows. Review the remaining helper mappings and run the full matrix row before promoting this axis. |
| us-market-bubble-detector | Check the full CLI score report shape. A single JSON key assertion does not cover the output contract. |
| value-dividend-screener | Confirm the produced output schema in local fixtures. |
| vcp-screener | Map tests to `price_bar_utils.py`. Confirm the produced output schema in local fixtures. |

## Historical assessment on 2026-10-26

Assessed commit convention: `assessed_commit` pins `52c93232...`, the last revision common
to origin/main and this PR branch (an ancestor of the PR head, reachable after squash-merge;
a commit cannot contain its own final SHA). The recorded evidence command and the cited
skill-local test files are byte-identical on the PR head revision.
CI is green on origin/main at `52c93232` for all test-matrix
rows covered by this assessment (GitHub Actions run 40103302803; the only failing CI job on that
run is `Supply chain`, a pre-existing dependency-audit failure that also fails on #587, unrelated
to skill tests).

Evidence was collected by `scripts/backfill_unit_tests_evidence.py`
(report `reports/unit_tests_evidence.json` at assessment time; regenerate to reproduce).
Method: only skill-local tests under `skills/<id>/scripts/tests` that assert the skill's own
produced output keys / schema file can source the `output-schema conformance` and
`error/fail-closed` signals; repo-level suites (scripts/tests/*) count for coverage mapping
only and are never cited as schema evidence.
`passed` is claimed for exactly the skills whose mapped test set demonstrates, per skill
(individually recorded rationale in the baseline override): the skill's own produced-output
key/schema assertions, a real error-path/fail-closed test, and happy-path/boundary coverage
whose per-skill evidence is individually recorded in each override rationale. Watch-outs:
- the collector's raw output never stamps reviewer confirmation: the
`schema_conformance_confirmed_by_reviewer` flag is False by default and the per-skill deep
review that confirms each schema claim is recorded in the override rationale instead.
- Recorded commands preserve the actual install/run status (`install && run`), without
an unconditional `exit 0`. The collector stops before running a row if installation fails.
A `passed` proposal requires successful installation and execution for the skill row and,
when repo-level tests are mapped, the repo-scripts row. Missing exit evidence yields a gap.

Outcome: **12 skills marked `passed`** (index + same-commit baseline override with
per-skill rationale), **47 skills remain `not_verified` with a documented gap**, and 3 skills
with no executable helper scripts are already `not_applicable`.

This table documents the per-skill state required by issue #496 acceptance criterion #1.
| Skill | Proposed value | Gap reasons / notes |
|---|---|---|
| backtest-expert | passed | - |
| breadth-chart-analyst | gap | Local install/run could not execute: `uv pip install` of opencv/pillow refused into the ambient Homebrew interpreter. CI `Test (breadth-chart-analyst)` green at 52c93232. Kept `not_verified` (environment drift, not ambient flake). |
| breakout-trade-planner | passed | - |
| canslim-screener | gap | no assertion-shaped output-schema conformance test among mapped tests |
| contrarian-setup-gate | gap | no assertion-shaped output-schema conformance test among mapped tests |
| cot-contrarian-detector | gap | no assertion-shaped output-schema conformance test among mapped tests |
| data-quality-checker | gap | no assertion-shaped output-schema conformance test among mapped tests |
| dividend-growth-pullback-screener | gap | no assertion-shaped output-schema conformance test among mapped tests |
| downtrend-duration-analyzer | gap | no assertion-shaped output-schema conformance test among mapped tests |
| drawdown-circuit-breaker | gap | no assertion-shaped output-schema conformance test among mapped tests |
| dual-axis-skill-reviewer | gap | no assertion-shaped output-schema conformance test among mapped tests |
| earnings-calendar | gap | no assertion-shaped output-schema conformance test among mapped tests |
| earnings-trade-analyzer | passed | - |
| economic-calendar-fetcher | gap | no assertion-shaped output-schema conformance test among mapped tests |
| edge-candidate-agent | passed | - |
| edge-concept-synthesizer | gap | no assertion-shaped error-path/fail-closed test among mapped tests; no assertion-shaped output-schema conformance test among mapped tests |
| edge-hint-extractor | gap | no assertion-shaped output-schema conformance test among mapped tests |
| edge-pipeline-orchestrator | gap | no assertion-shaped output-schema conformance test among mapped tests |
| edge-signal-aggregator | gap | no assertion-shaped output-schema conformance test among mapped tests |
| edge-strategy-designer | gap | no assertion-shaped output-schema conformance test among mapped tests |
| edge-strategy-reviewer | gap | no assertion-shaped error-path/fail-closed test among mapped tests; no assertion-shaped output-schema conformance test among mapped tests |
| exposure-coach | gap | no assertion-shaped output-schema conformance test among mapped tests |
| finviz-screener | gap | no assertion-shaped output-schema conformance test among mapped tests |
| ftd-detector | gap | no assertion-shaped output-schema conformance test among mapped tests |
| futures-position-sizer | passed | - |
| ibd-distribution-day-monitor | gap | no assertion-shaped output-schema conformance test among mapped tests |
| institutional-flow-tracker | gap | Track/place-holder script track_institution_portfolio.py is unmatched (no test module references it; it is an unimplemented placeholder). Kept `not_verified`. |
| kanchi-dividend-review-monitor | gap | no assertion-shaped output-schema conformance test among mapped tests |
| kanchi-dividend-sop | gap | 1 unmatched script (thresholds.py) is transitively exercised via tested importers; that alone is judged insufficient for `passed`, and no skill-local output-schema assertion exists in mapped tests. Kept `not_verified`. |
| kanchi-dividend-us-tax-accounting | gap | no assertion-shaped error-path/fail-closed test among mapped tests; no assertion-shaped output-schema conformance test among mapped tests |
| macro-regime-detector | passed | - |
| market-breadth-analyzer | passed | - |
| market-environment-analysis | gap | no assertion-shaped output-schema conformance test among mapped tests |
| market-news-analyst | not_applicable (out of scope) | no executable helper scripts (out of scope for #496 step 1) |
| market-top-detector | gap | no assertion-shaped output-schema conformance test among mapped tests |
| news-reaction-failure-analyzer | passed | - |
| options-strategy-advisor | gap | Local install/run could not execute (same uv/pillow ambient-interpreter cause). CI row green at 52c93232. Kept `not_verified` (environment drift). |
| pair-trade-screener | gap | Local install/run could not execute (same uv/pandas ambient cause). CI row green at 52c93232. Kept `not_verified` (environment drift). |
| parabolic-short-trade-planner | gap | 3 executable script(s) without a mapped test module |
| pead-screener | passed | - |
| portfolio-manager | gap | Local row exit 1 in the assessment environment (message-text drift vs the locked CI env). The CI `Test (portfolio-manager)` row is green at assessed commit 52c93232 (GitHub Actions run 40103302803). Kept `not_verified` because the local recorded run could not establish exit-0 evidence. |
| position-sizer | passed | - |
| pre-trade-discipline-gate | gap | no assertion-shaped output-schema conformance test among mapped tests |
| scenario-analyzer | not_applicable (out of scope) | no executable helper scripts (out of scope for #496 step 1) |
| sector-analyst | gap | no assertion-shaped output-schema conformance test among mapped tests |
| signal-postmortem | gap | no assertion-shaped output-schema conformance test among mapped tests |
| skill-designer | gap | no assertion-shaped output-schema conformance test among mapped tests |
| skill-idea-miner | gap | no assertion-shaped output-schema conformance test among mapped tests |
| skill-integration-tester | gap | no assertion-shaped error-path/fail-closed test among mapped tests |
| stanley-druckenmiller-investment | gap | no assertion-shaped output-schema conformance test among mapped tests |
| strategy-pivot-designer | gap | no assertion-shaped output-schema conformance test among mapped tests |
| technical-analyst | passed | - |
| theme-detector | gap | Local row exit 1 (yfinance provider-fallback tests against ambient package versions). CI row green at 52c93232. Kept `not_verified`. (Corrected: the earlier explanation blaming an ambient interpreter flake was wrong; cause was environment drift.) |
| trade-hypothesis-ideator | gap | run_hypothesis_ideator.py is unmatched; its only coverage is transitive via scripts/workflow_replay.py, judged insufficient for `passed`. Kept `not_verified`. |
| trader-memory-core | passed | - |
| trading-skills-navigator | gap | no assertion-shaped output-schema conformance test among mapped tests |
| uptrend-analyzer | gap | no assertion-shaped output-schema conformance test among mapped tests |
| us-market-bubble-detector | gap | no assertion-shaped output-schema conformance test among mapped tests |
| us-stock-analysis | not_applicable (out of scope) | no executable helper scripts (out of scope for #496 step 1) |
| value-dividend-screener | gap | no assertion-shaped output-schema conformance test among mapped tests |
| vcp-screener | gap | no assertion-shaped output-schema conformance test among mapped tests |
| weekly-performance-digest | gap | no assertion-shaped output-schema conformance test among mapped tests |
