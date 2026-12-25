# Weekly live skill sample

Issue #506 publishes a small weekly sample of live, keyless skill runs. This
repository holds the reviewed contract, sanitizer checks, page renderer and the
public CI guard. The private runner, GitHub App and scheduled pull-request
workflow are separate follow-up work.

## Files

- `config/weekly-sample-manifest.json`: allow-list of sample skills, result
  fields, data sources, freshness limits and excluded personal skills.
- `docs/_data/weekly-sample/<YYYY-MM-DD>.json`: sanitized runner bundle.
- `docs/{en,ja}/weekly-sample/<YYYY-MM-DD>/index.md`: generated sample page.
- `docs/{en,ja}/weekly-sample/index.md`: generated sample index.
- `scripts/weekly_sample.py`: `validate`, `render` and `check-docs` CLI.

## Commands

```bash
python3 scripts/weekly_sample.py validate path/to/bundle.json
cp path/to/bundle.json docs/_data/weekly-sample/2026-12-25.json
python3 scripts/weekly_sample.py render docs/_data/weekly-sample/2026-12-25.json
python3 scripts/weekly_sample.py check-docs
```

`check-docs` validates every committed bundle, re-renders every page and index,
compares the result with the committed Markdown and rejects stray files,
unexpected data directories and orphan pages.

## Bundle contract

The bundle contains only a sanitized summary. Unknown keys, duplicate JSON keys,
NaN/Infinity, values outside the manifest allow-list and personal skills are
rejected. Validation errors print only a fixed JSON pointer and rule ID, never
submitted keys or values.

A skill entry has `skill`, `prerequisites_available`, `exit_code` and, after a
successful run, `as_of`, `universe_size`, `fetched_count`,
`required_field_coverage`, `result_count` and `result`. `prerequisites_available`
true requires integer `exit_code`; only a skipped run may use null. Counters are
bounded integers with `fetched_count <= universe_size` and
`result_count <= fetched_count`. `required_field_coverage` is an independent
0..1 ratio of usable required result fields; it is not forced to equal
`fetched_count / universe_size`. `result` must match the manifest field set
exactly when `result_count` is positive. Free-text values use the narrow
manifest character class and are HTML escaped when rendered.

## Extraction from real skill output

The runner extracts these fields before submitting a bundle:

| Skill | `as_of` | universe / fetched | `required_field_coverage` | `result` |
|---|---|---|---|---|
| `market-breadth-analyzer` | `data_provenance.as_of` | `evaluation_coverage.universe_size` / `evaluation_coverage.evaluated` | usable required result fields / 4; 1.0 for a complete summary, 0.0 when no summary is produced | `composite.composite_score`, `composite.zone`, `composite.exposure_guidance`, `data_source: "public_csv"` |
| `uptrend-analyzer` | `data_provenance.as_of` | `evaluation_coverage.universe_size` / `evaluation_coverage.evaluated` | usable required result fields / 4; 1.0 for a complete summary, 0.0 when no summary is produced | `composite.composite_score`, `composite.zone`, `composite.exposure_guidance`, `data_source: "public_csv"` |
| `macro-regime-detector` | maximum `components.*.current_date` with data | `composite.data_quality.total_components` / `available_count` | usable required result fields / 3; 1.0 normally, 2/3 when `composite_score` is null | `composite.composite_score`, `regime.regime_label`, `metadata.data_source` |

`result_count` is 1 when a summary result exists and 0 when the run completed
with no result; a zero count carries no `result`. A provider that returns rows
but no usable summary is represented by `result_count: 0`, no `result` and a
low `required_field_coverage`, which classifies as `DEGRADED / low_coverage`.
Fixtures shaped like the real outputs live in
`scripts/tests/fixtures/weekly_sample/`; the committed 2026-12-25 bundle is
checked against that extraction mapping in CI.

## Status rules

Checked in this order:

| Status | Condition | Reason |
|---|---|---|
| `SKIPPED` | `prerequisites_available` is false | `prerequisites_missing` |
| `FAILED` | `exit_code` is not 0 | `nonzero_exit` |
| `FAILED` | `fetched_count == 0` or `universe_size == 0` | `provider_failure` |
| `DEGRADED` | `sample_date - as_of > max_age_days` | `stale_data` |
| `DEGRADED` | `required_field_coverage` below `min_required_field_coverage` | `low_coverage` |
| `DEGRADED` | a nullable result field is null | `not_evaluable` |
| `DEGRADED` | `fetched_count < universe_size` | `partial_fetch` |
| `NO_MATCHES` | `result_count == 0` after the checks above | none |
| `PASSED` | otherwise | none |

The order matters: provider failure comes before coverage checks, and stale
data comes before coverage. `not_evaluable` is checked before `partial_fetch`,
so a partially fetched `macro-regime-detector` run below its four-component
minimum (for example 3 of 6 components, required-field coverage 2/3, with
`composite_score` withheld) reports `not_evaluable`. Reasons are derived by the
classifier, not supplied by the runner.

`NO_MATCHES` is valid only when universe size, successful fetch count, coverage
and as-of support it; a zero result with partial or low coverage stays
`DEGRADED`. The three current summary analyzers always emit a summary while
their inputs are usable, so they normally produce `PASSED` or `DEGRADED`;
`NO_MATCHES` is reserved for screener skills added in a later PR. `SKIPPED`
means prerequisites were absent; it never counts as a successful live sample.

## Sample skills and exclusions

The first sample covers three keyless market-regime skills:

- `market-breadth-analyzer`
- `uptrend-analyzer`
- `macro-regime-detector`

Other market-regime skills need FMP keys (`market-top-detector`, `ftd-detector`,
`ibd-distribution-day-monitor`), local input files or chart images, or are still
beta with slow free-tier runs (`crypto-regime-analyzer`), so they are deferred to
a later increment. Personal skills are listed in `excluded_personal_skills` and
must not be part of a public bundle: `drawdown-circuit-breaker`,
`kanchi-dividend-review-monitor`, `kanchi-dividend-us-tax-accounting`,
`portfolio-manager`, `pre-trade-discipline-gate`, `signal-postmortem`,
`trade-hypothesis-ideator`, `trade-performance-coach`, `trader-memory-core` and
`weekly-performance-digest`.

## Captured sample provenance

The committed `2026-12-25` bundle was assembled from live runs on 2026-12-25 of
the three skills with `FMP_API_KEY`, `FINVIZ_API_KEY`, `ALPACA_API_KEY` and
`ALPACA_SECRET_KEY` unset. Market data in those runs was as of 2026-12-24. Raw
provider responses and run logs are not committed, so an independent live run
can differ with the market data. The fixture-to-bundle test verifies that the
committed values follow the extraction mapping above, not that the market
values repeat.

## Coverage inventory

`docs/dev/smoke-sample-coverage.csv` records the combined coverage axis:
`both` (nightly smoke and sample), `smoke`, `sample` or `excluded`. The inventory
test reads the manifest, so claiming `sample` or `both` without a manifest entry
fails CI. Smoke definitions remain in `scripts/check_skill_deps.py` and the
personal smoke tests; merging those definitions into one registry is tracked
under #507.

## Remaining work for #506

- Private runner repository, GitHub App permissions, scheduled workflow and
  automatic pull requests.
- Issue creation or update when a live skill fails.
- Larger sample set, retention pruning and the runbook section for manual
  re-runs.
