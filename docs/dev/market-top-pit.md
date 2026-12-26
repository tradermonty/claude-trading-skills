# Market-top outcome analysis

Run `python -m scripts.market_top_pit ARCHIVE > metrics.json` from the root
with the locked CI dependencies. The input is a projection of **previously
audited** archives under the [v1 protocol](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/market-top-detector/references/point_in_time_evaluation.md).
This step starts at the six component scores. It cannot verify provider
vintages, index membership or how those inputs became component values.
No historical calibration dataset is included. Never backfill scores from
current quotes or the illustrative historical analogues.

## Archive layout

- `manifest.json` contains `scores_sha256` and `closes_sha256` (lowercase
  SHA-256 of each file's exact bytes), `code_commit` (40 lowercase hex digits)
  and `config_sha256`. Freeze the scoring code, configuration and inputs
  before opening outcomes. Keep the original per-source evidence separately.
- `scores.jsonl` contains one weekly row per observed NYSE week end. Use a
  unique `observation_id`, `schema_version` of `market-top-pit-v1`,
  `score_version` of `market-top-risk-v1`, the manifest's `code_commit`
  and `config_sha256`, `session` (YYYY-MM-DD), and `as_of` at the actual close.
  Record the **latest** times across sources as `max_observation_at`,
  `published_at` and `retrieved_at` in ISO 8601 UTC. Require
  `max_observation_at <= published_at <= retrieved_at <= as_of`. This implementation
  excludes later retrieval even with vintage evidence. Omit unverifiable
  weeks and retain their detailed reasons in the upstream audit.
- Each row's `raw` object maps `distribution_days`, `leading_stocks`,
  `defensive_rotation`, `breadth_divergence`, `index_technical` and
  `sentiment` to 0–100 values or null for unavailable. The native scorer
  recomputes `score`. Any mismatch stops the run.
- `closes.json` maps ISO session dates to positive S&P 500 closing index
  levels. Keep outcomes out of the scoring archive.

## Reading the metrics

The event is a loss of at least 10% from the starting close at any of the
next 40 session closes. Every week in development (2000–2015) and holdout
(2016–2025) counts toward coverage. Missing archives, incomplete horizons
and development windows crossing the split are reported separately.
An infeasible split has no observations. A partial split may have selection
bias. Neither supports an unconditional calibration claim.

Within each split and availability mask, read TP, FP, FN and TN at a strict
score above 60. Band rates have descriptive Wilson intervals and moving-block
intervals (52 calendar weeks, 2,000 replications, seed 515). Missing weeks
retain their positions. A null block interval means fewer than 104 usable
observations or an empty resample. Undefined rates are null. These are
diagnostics for a heuristic score. No fitted probability is produced.

## Optional Markdown report

Run `python -m scripts.market_top_pit ARCHIVE --report summary.md > metrics.json`
with separate, fresh output paths outside the archive. The CLI refuses to
overwrite an existing Markdown file. Shell redirection truncates the JSON
destination before the CLI starts.

The report uses the same evaluated weeks as the JSON output. It shows each
split's exclusions, availability masks, alert counts and band intervals.
For each split it selects the earliest eligible event and non-event by
session date. Ties for the lowest forward close use the earliest session.
Use the session and file hashes to trace examples to their archived rows.
Displayed returns are rounded. The event label and lowest session use the
decimal prices recorded in the archive. For example, from a starting close
of 100, a low of 90 counts as an event and 90.000000000000001 does not.
Fractional JSON prices must remain finite and positive when converted to
a float for range validation.
A missing example means no such outcome was observed among eligible weeks.
Synthetic test examples provide no historical calibration evidence.
