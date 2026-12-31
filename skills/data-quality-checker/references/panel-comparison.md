# Offline panel comparison (`research_panel_comparison` 1.0)

Compare two or more dated snapshots before rerunning a study. Supply one
[research panel 1.0 manifest](research-panel-contract.md) per snapshot.
Use the same durable `security_id` namespace across providers. Resolve any
provider-specific identifiers before running the comparison.

```bash
python3 skills/data-quality-checker/scripts/compare_research_panels.py \
  --manifest north/manifest.json --manifest south/manifest.json \
  --abs-tol 0.01 --rel-tol 0.0001 --output-dir reports/
```

Each additional `--manifest` adds comparisons with all earlier snapshots.
The tool reads local files only. It never fills gaps or chooses a provider.

## Snapshot declarations

Keep the base manifest, including `source.provider`, `source.dataset`,
`source.retrieved_at`, the availability clock and the session calendar CSV.
Add these fields where known.

| Manifest field | Meaning |
|---|---|
| `source.upstream` | Underlying feed name. Omit if unknown. Use the same name for a shared source. |
| `source.calendar` | Calendar label. The calendar CSV determines actual sessions. |
| `source.currency` | Three uppercase letters such as `USD`. `XXX` and `UNK` indicate unknown currency. |
| `corporate_actions.adjusted_close_basis` | For a raw panel with an extra adjusted close, specify `split_adjusted` or `split_and_dividend_adjusted`. |

The primary OHLC columns use `corporate_actions.price_adjustment`. These
optional columns extend the observations CSV.

| Column | Value on the observation date |
|---|---|
| `symbol` | Label effective that session. A rename retains the same ID. Reused tickers never join different IDs. |
| `raw_close` | Positive unadjusted close on an adjusted panel. |
| `adjusted_close` | Positive adjusted close on a raw panel with the basis declared above. |
| `split_factor` | Positive new shares per old share, for example `2` for a two-for-one split. |
| `dividend_amount`, `dividend_ex_date` | Positive cash amount per share in the declared currency and ex-date as `YYYY-MM-DD`. Supply both together. |

Omit unsupported action columns. Leave supported action fields blank on
sessions without an event. Events are compared on the supplied row date.
An event recorded on different sessions can produce two one-sided gaps.

## Comparison rules

Each pair uses the union of dated roster and observation keys within each
panel's period and calendar. Membership intervals include both endpoints.
A roster entry after the last trading day does not require a price bar.
Only unambiguous keys with a single observation on each side enter bar
comparisons. Each in-scope security's terminal outcome is evaluated once,
using the in-period delisting or final membership exit where applicable.

Prices require the same known currency, timezone, observation time and
price basis. An extra close can provide a comparable value even when the
primary OHLC bases differ. Cash dividends require matching known currencies.
For prices and dividend amounts, a difference is within tolerance when
`abs(a - b) <= max(abs_tol, rel_tol * max(abs(a), abs(b)))`. Both tolerances
default to zero and must be finite and nonnegative. Relative tolerance is a
fraction. Split factors and numeric terminal returns require exact equality.

For example, fictional providers North and South both report security
`SEC0001` as `OLD` on March 2 and `NEW` on March 3. With the command above,
comparable USD closes of 10.50 and 10.51 on March 2 are within tolerance.
If only North reports a split factor of 2 on March 3, the first discrepancy
is a missing split on March 3. If both name the same upstream feed, their
price agreement provides no independent corroboration.

## Reading the results

The default output directory is `reports/`. The JSON table and Markdown
summary share the stem `research_panel_comparison_<comparison_hash12>`.
The suffix uses the first 12 characters of the report's SHA-256 digest.

- `snapshots` uses zero-based input order. Each entry records provenance,
  availability range and count, input hashes, `check_hash`, `status`,
  `blocking_reasons` and `gate_flags` from the default single-panel check.
  Keep those gates in force.
- Each `pairs` entry identifies both snapshots and classifies `upstream` as
  `shared`, `unknown` or `distinct_declared`. Both `independent_corroboration`
  and the report's `provider_verification.performed` remain false.
- `coverage` counts aligned observations over union keys and common sessions
  over union sessions. `key_issues` counts unmatched, ambiguous, duplicate
  and missing records. Multiple issues can affect one key.
- `fields` gives each field's `eligible` denominator. Sum `exact`,
  `within_tolerance` and `different` for the number actually compared.
  Check `unavailable`, `no_event` and `incompatible_fields` before
  interpreting a pair with no dated differences.
- `discrepancies` lists dated issues with security ID, field, kind, both
  values and row context. `first_divergence` is the earliest row or null.
  Pair-wide basis incompatibilities stay separate. `affected_sessions`
  lists dates and `largest_differences` identifies the largest absolute
  numeric discrepancy per field.

| Exit | Meaning |
|---|---|
| 0 | `COMPLETE`. Inspect discrepancies and coverage even when the command succeeds. |
| 1 | `INSUFFICIENT_DATA`. A panel failed its structural gate or a pair has no aligned observations. Reports are still written. |
| 2 | Usage, manifest or file error. Correct the inputs or output path and rerun. |
