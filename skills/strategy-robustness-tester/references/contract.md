# Frozen rerun contract 1.0

## Local study

Use [study.json](../assets/example/study.json) as a complete template. Supply one UTF-8 JSON object with unique keys and finite numbers. Input files are limited to 128 MiB each. The version string is `"1.0"`. The display and exchange currency is the same throughout. No deposits, withdrawals, leverage or short exposure are modeled.

| Study fields | Rules |
|---|---|
| `schema`, `schema_version` | `strategy_robustness_study`, `1.0`. All top-level fields in the example are required. |
| `run_id`, `revision_id`, `strategy_version`, `runner_version` | Reserve distinct identities for the base run and journal revision. Run IDs allow 1–128 characters. Version labels use 1–64. Begin with an ASCII letter or digit, followed by letters, digits, dots, underscores, colons or hyphens. Revision IDs and comparator IDs use 1–64 lowercase letters, digits, underscores or hyphens, beginning with a letter or digit. Check uniqueness in your journal. |
| `rule`, `fold`, `predeclared_grid` | The rule has a versioned identifier `id` and a numeric `parameters` map of up to 64 keys. Freeze any external implementation separately. Record the data split. A true declaration requires independent evidence the grid was fixed before testing. Preserve false for exploratory reruns. |
| `calendar`, `bars`, `price_basis`, `data_cutoff` | Give the calendar name and price convention. The ordered bars define the actual sessions. Each is `[YYYY-MM-DD, open, high, low, close]` with coherent, positive prices. Include an anchor then 2–20,000 sessions in strictly increasing order. The cutoff equals the last date. Verify holidays against your actual calendar upstream. |
| `baseline`, `comparator`, `comparator_series_id` | Supply two arrays of `[date, net_return]` in calendar order, excluding only the anchor. Each decimal return is greater than −1 and at most 10. Keep idle sessions. Convert any NAV series first using current NAV divided by prior NAV minus one. No missing return is filled. The comparator is external and fixed. |
| `capital`, `currency`, `costs` | Positive capital, three uppercase currency letters, one-way `fee_bps` and `slippage_bps` each from 0 to 9,999, together below 10,000. Net returns already include costs. |
| `decision_clock`, `fill_clock` | Identify when a decision is observable and when it can fill. The demo uses `close` and `next_open`. |
| `primary_metric`, `direction`, `minimum_improvement` | Use `total_return` with `higher` or positive `max_drawdown` with `lower`. Set an inclusive improvement threshold in decimal units. |
| `minimum_sessions`, `minimum_simulations`, `rerun_budget` | At least two returns and at least one valid simulation per requested simulation family. Plan at most 5,000 requests including the baseline and zero-noise control, with at most 750,000 requested return rows in total. An over-budget plan is rejected before dispatch. |
| `experiments` | Select one or more of the following families. Use distinct integer seeds in each family, from zero through 999,999,999,999. |

## Experiments

1. For each named parameter supply `min`, `max` and a positive `step`. Keep the frozen value inside that range. Request only its immediate lower and upper neighbors. Out-of-range and unsupported demo neighbors remain invalid with no request. Change one parameter at a time.
2. `delays` lists distinct positive session counts. Apply each addition separately to entry and exit. The normal fill clock is unchanged. An offset at least as long as the entire study is infeasible. Simulate pending orders, position state and costs anew.
3. `noise` has `seeds` and a fractional `bound` between zero and one, exclusive. For each bar use one multiplier uniformly drawn from 1 minus the bound to 1 plus the bound, shared by its four prices. Recompute signals and fills. A separate zero-bound control uses the first sorted seed and must reproduce all daily rows and fill counts.
4. `random_timing` has `seeds` and an integer `block_size` of at least two sessions. In the demo, shuffle entry indicators inside nonoverlapping eligible blocks, including a final partial block, after warmup and before the last close. Keep the exit rule, direction, size and costs. This retrospective randomization can use later entry counts within a block. It is a descriptive control only.

The fictional `demo-ma-v1` runner accepts only `demo-ma` with an integer lookback from 2 to the return count. It evaluates the current close versus a rolling mean including that close. Enter on a transition above the mean, exit at or below it. A queued order remains binding until its open. A Friday decision normally fills Monday on a weekday grid. One extra session moves it to Tuesday. Enter with fractional shares using all cash after costs, exit the whole position and mark remaining holdings to the final close. A queued order beyond the study end counts as missed. No new order is scheduled from the final close.

## Exchange with a local backtester

`prepare` writes `plan.json` (`strategy_robustness_plan` 1.0) and `requests.json` (an array). Preserve an independent copy of the plan hash. Recreating a plan after looking at results does not establish predeclaration. Keep any final holdout outside this study.

Use the complete [request](../assets/example/request.json) and [response](../assets/example/result.json) examples for schema 1.0. For a custom runner use a distinct `runner_version`. Resolve the named version through your own reviewed installation. No path, expression or executable comes from the request.

- Each `strategy_evaluation_request` binds a variant, seed, cell, trial and run to the same rule, price series, period including anchor, calendar, original net path, comparator, version, fold, clocks, metric, capital and fees. Retrieve bars and rule parameters from the pinned study. Verify their hashes. Return each feasible result once, in any order.
- Each `strategy_evaluation_result` echoes the request digest, source digests and identities. Use `make_result(request, payload)` in [srt_plan.py](../scripts/srt_plan.py) to construct it. A completed payload contains `round_trips`, `missed_fills` (nonnegative integers) and `rows`. Each row is `[date, net_return, turnover, exposure, cost_fraction]`. Turnover is absolute traded notional divided by prior close equity, exposure is a close fraction from zero to one and cost fraction equals turnover times total one-way basis points divided by 10,000. Include every return session.
- For a failure, pass only `{"error":"no_prices"}` or a similar short code starting with a letter, with up to 64 letters, digits, underscores or hyphens. Omit an undelivered response. A summary without dated rows is unscored. A duplicate, unsolicited or incorrectly bound result rejects the batch.
- Hash canonical JSON with SHA-256 over UTF-8 from Python `json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)` without a newline. Omit the digest's own key when hashing a request or response. The plan hash covers the tool version, study and ordered expanded variants. Use the generated IDs unchanged. `evaluate` regenerates the full plan and independently replays the built-in runner. Digests check binding and cannot attest that an external runner executed honestly.

## Interpretation and handoff

Compound net returns from unit wealth. Drawdown is the maximum of one minus wealth divided by its closing peak including the anchor. Improvement equals the run's total return minus the comparator's, or comparator drawdown minus the run's. A 5% return against 2% gives +0.03, and a 1% neighbor gives −0.01. Drawdowns of 2% and 6% against a 5% control give the same two improvements.

`robustness.json` (`strategy_robustness_report` 1.0) and `variants.csv` cover every planned cell. Planned equals requested plus invalid. Requested equals received plus missing. Received equals completed plus failed plus unscored. Baseline returns must agree session by session within 1e-12. Performance loss is base improvement minus variant improvement. Turnover and cost are sums of daily fractions, with changes measured against the rerun baseline. Costs are never deducted twice. Exposure is the arithmetic mean. Missing measurements remain null or empty.

- Inspect the worst measured parameter or delay change. A decline from zero or better to negative, or from negative to positive, follows the auditor's sign rule. A complete grid may still be fragile.
- For nonzero noise runs, inspect population dispersion and interpolated 5th and 50th percentiles of improvement. The zero control is excluded.
- A valid random run has exposure and at least one completed round trip. The base percentile awards half credit for ties. The fraction as good or better includes ties. Compare exposure within 1e-12 and exact round-trip counts. Below the simulation minimum the corresponding statistics stay null. Too few valid paths make the study incomplete. Too few matched paths suppress the matched percentile and trigger a warning. Never treat the unmatched percentile as a significance test.

Review `journal.json` and retrospectively import `journal-events.jsonl` only to the matching research revision. Failed trials remain recorded. Missing, invalid and unscored cells are mapped without manufacturing scored runs.

Only a complete study with matching baseline and eligible parameter or delay comparisons emits `sensitivity.json` and its hashed `artifact.json`. Place the former beside the audit manifest and append the latter to its artifacts. Align run, strategy version, currency, costs, dates, comparator, primary metric, direction and minimum improvement. The auditor also checks `claim.provenance.sensitivity_grid.fixed_before_testing` and requires enough history for its own probes. Noise and timing never become A7 variants. Only the auditor assigns a disposition.

Exit code 0 means the report was written. Inspect status and warnings. Invalid input or usage returns 2. Local I/O failure returns 1. Use a new directory for each output.
