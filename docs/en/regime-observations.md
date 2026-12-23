---
layout: default
title: Replay regime observations
parent: English
nav_order: 13
lang_peer: /ja/regime-observations/
permalink: /en/regime-observations/
---

# Replay regime observations

A report's session date does not tell you whether you could have seen it before a decision. `scripts/market_regime_observations.py` records when each value from a saved `market-breadth-analyzer` or `uptrend-analyzer` JSON report was available to you. A query then returns only what was available by a cutoff.

The script reads local report files that you name. It does not fetch data, publish anything or place orders. The [Market Regime Daily]({{ '/en/workflows/' | relative_url }}#market-regime-daily) workflow, the decision diff and the breadth score history work as before.

## Export and query

```bash
python3 scripts/market_regime_observations.py export --store reports/regime_observations.jsonl \
  --breadth reports/market_breadth_2026-12-18_063000.json \
  --uptrend reports/uptrend_analysis_2026-12-18_063100.json
python3 scripts/market_regime_observations.py query --store reports/regime_observations.jsonl \
  --as-of 2026-12-18T14:00:00Z
```

Run `export` right after the reports are written. A value counts as available at the later of its `retrieved_at` and the export time. If you exported later than the report was really in front of you, pass `--report-available-at` with a UTC time. It cannot be earlier than `retrieved_at` or in the future, and the record marks it as `operator_asserted`. A report without a readable `retrieved_at` cannot take this option.

`--as-of` needs a time with a timezone. A date alone is refused. `--session YYYY-MM-DD` limits the query to one session. A later `--report-available-at` backfill can add values to a past cutoff. To repeat an earlier query exactly, pass `--known-at` with the time of that query, and records exported after it are ignored.

Each file must match its flag. A breadth report passed as `--uptrend`, or the other way round, is refused. A query on a store that does not exist fails instead of returning nothing. The exit code is 0 on success, 1 for an invalid report or option value, and 2 when the store cannot be read, written or parsed.

On macOS and Linux, an export holds a lock on `<store>.lock` while it rewrites the store, so two exports at once do not lose records.

## Record format

The store is JSONL with one record per metric, schema `market-regime-observations/v1`.

| Field | Meaning |
|---|---|
| `metric_id`, `definition`, `unit` | What was measured. Units are `fraction_0_1`, `fraction_difference` for the signed 8MA minus 200MA gap, `score_0_100` or `sectors` |
| `metric_kind` | `raw_ratio`, `count` or `composite_score`. Raw ratios and composite scores have separate IDs |
| `value`, `missing_reason` | The value, or `null` with a reason: `absent_in_report`, `component_unavailable`, `not_numeric` or `no_components_available`. A missing value is never zero |
| `source_skill`, `source_session`, `source_timezone` | The report, its data session from `data_provenance.as_of`, and the timezone used to count session days |
| `provider_published_at` | Always `null`, because the provider's publication time is unknown |
| `retrieved_at`, `report_available_at`, `available_at`, `recorded_at` | UTC times. `available_at` is the cutoff the query uses |
| `run_id`, `source_report_sha256`, `revision_id` | Run identity and the SHA-256 of the report file |
| `coverage` | The `evaluation_coverage` verdict and counts, or `missing` / `invalid` |
| `flags` | `unverified_input`, `stale_session`, `mixed_run`, `incomplete_coverage`, `composite_partial`. A query can add `stale_at_cutoff` |

Metrics:

- Breadth: `breadth.index_8ma`, `breadth.index_200ma`, `breadth.ma_gap` and `breadth.composite_score`.
- Uptrend: `uptrend.ratio`, `uptrend.ratio_ma10`, `uptrend.sector_spread`, `uptrend.sectors_in_uptrend` and `uptrend.composite_score`.

## Revisions and flags

Exporting the same report file again adds nothing, and the output lists it under `duplicate_reports_skipped`. The first export of a file is kept, so a re-export with a different `--report-available-at` does not change it. A different report for the same session is kept as a new revision. A query before the revision was available returns the earlier value.

Among the revisions visible at the cutoff, a query picks one in this order: a revision without `unverified_input` before one with it, then the newest `retrieved_at`, then the latest `available_at`, then the later line in the store. An older report exported later therefore does not replace a newer one. The result shows `revisions_visible`, `superseded_revision_ids` and `conflicting_values`. A record whose session cannot be read is never merged with another report.

The flags mean:

- `unverified_input`: the `data_provenance` block is missing or invalid, its `retrieved_at` is after the export time, or its session is after the retrieval date. `source_session` is `null` only when `as_of` cannot be read.
- `stale_session`: the session is more than `--max-age-days` before the date the value became available. The default is 3 calendar days, counted in `source_timezone`.
- `stale_at_cutoff`: added by a query when the session is more than the query's `--max-age-days` before the cutoff date.
- `mixed_run`: a report has no run ID, or the breadth and uptrend values for one session come from different runs. Export sets it within one export, and query also sets it across exports. A session that has only one of the two reports is not flagged.
- `incomplete_coverage`: the coverage block is missing, invalid, `partial` or `not_evaluable`.
- `composite_partial`: on a composite score only. The score was built from fewer than all components, or the report does not say how many. uptrend-analyzer scores a missing component as a neutral 50, and market-breadth-analyzer reweights the remaining components. With no components at all, the score is missing as `no_components_available`.

A flag does not remove the record. Decide in your own replay whether a flagged value may be used.
