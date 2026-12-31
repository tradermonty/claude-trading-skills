---
layout: default
title: "Strategy Signal Library"
grand_parent: English
parent: Skill Guides
nav_order: 119
lang_peer: /ja/skills/strategy-signal-library/
permalink: /en/skills/strategy-signal-library/
generated: false
---

# Strategy Signal Library
{: .no_toc }

Did the close exceed the previous three highs? Was the volume figure available when you checked? Reconstruct one decision from the bars you could have seen at the time.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-signal-library.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-signal-library){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Check one historical decision

On March 11, 2025, the fictional instrument `DEMO` closed at 13 after reaching 15. At 16:05 US Eastern time, the study compared that close with the preceding three sessions. Their highs were 10, 12 and 11. Including today's high would change the boundary from 12 to 15 and reverse the result.

| Condition | Calculation at 16:05 | State |
|---|---|---|
| `breakout` | 13 > 12 | `TRUE` |
| `volume_gt` | 240 ÷ 120 > 2 | `FALSE` |
| `volume_gte` | 240 ÷ 120 ≥ 2 | `TRUE` |

The preceding volumes were 100, 120 and 140. Their mean was 120, so volume was **exactly twice** the baseline. A single word in a rule, “above” versus “at least,” changes which observations qualify.

## 2. Prepare the example

Use Python 3.9+ with an IANA time zone database that includes `America/New_York`. The example crosses a daylight-saving change. Its local decision time stays at 16:05 while the UTC offset changes. Run the commands from the repository root. The example uses only local files and needs no API key.

## 3. Run the four commands

Choose a new directory for each evaluation. `list` prints the available cards and operators. `validate` checks the study and its data. `evaluate` writes the results. `explain` reconstructs a single comparison directly from the study.

<!-- exec: offline -->
```bash
python3 skills/strategy-signal-library/scripts/signals.py list
python3 skills/strategy-signal-library/scripts/signals.py validate --study skills/strategy-signal-library/assets/example/study.json
python3 skills/strategy-signal-library/scripts/signals.py evaluate --study skills/strategy-signal-library/assets/example/study.json --output-dir reports/signal-library
python3 skills/strategy-signal-library/scripts/signals.py explain --study skills/strategy-signal-library/assets/example/study.json --instrument DEMO --session 2025-03-11 --signal breakout
```

## 4. Trace the decision

Read `decision.current_inputs` in the explanation. The left side shows that the 16:00 close of 13 became available at 16:01. The right side shows the bars that produced the threshold. An observation published exactly at the cutoff counts. If the final bar arrived at 16:05:01, the prior high would still be 12, but all three comparisons above would be `UNKNOWN`. The explanation withholds the late values.

The clock specifies the next session's open as the earliest possible fill. The tool computes historical conditions only. It does not simulate fills, estimate profit or recommend trades.

## 5. Choose the indicator window

Count `lag_bars` on the supplied session calendar. A lag of one moves the calculation back one scheduled session, even if its bar is missing.

| Card | Inputs for a lookback of n sessions |
|---|---|
| `I-RETURN` | Simple return over n intervals, requiring n + 1 closes |
| `I-SMA` | Mean of n closes including the completed bar |
| `I-DONCHIAN` | Maximum high or minimum low of the preceding n bars, excluding the comparison bar |
| `I-RSI` | Wilder averages seeded from n changes, followed by the declared burn-in. A flat series gives 50. |
| `I-RV` | Sample standard deviation of n simple returns, optionally multiplied by the square root of observations per year |
| `I-VOLUME-RATIO` | Current volume divided by the preceding n sessions' mean volume |

A `cross_above` needs two valid observations. The first value must be at or below its threshold and the next strictly above its own threshold. A bar arriving today cannot retroactively repair yesterday's decision.

## 6. Read the output

Open `reports/signal-library/coverage.json` first. Check `by_signal` for the number of true, false and unknown rows and `unknown_reasons` for the causes. The example produces 32 rows across four sessions and eight conditions. Twenty comparisons need more history. Of the 12 measurable comparisons, nine were true and three were false. Report how many comparisons were observable before quoting a percentage.

- `signals.jsonl` has one row per eligible instrument, decision and signal. Read the value, threshold, unit, source window and latest input availability together.
- `signal-catalog.json` records feature parameters, operator versions and reusable rule IDs. Keep the rule ID and the separate `data_sha256` from the coverage file so a data revision is distinguishable from a rule change.

## 7. Use your own observations

Copy the example study and supply the daily features from a [Trade Hypothesis Ideator]({{ '/en/skills/trade-hypothesis-ideator/' | relative_url }}) blueprint. Specify the role, lookback, lag, units and scale for each feature. For a fractional return, 2% is `0.02`. Choose the comparison operators in the [v1 study contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-signal-library/references/contract.md). Include a UTC offset on every timestamp.

Follow the [daily data format](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-signal-library/references/panel-input.md) for the complete session grid, stable instrument IDs, OHLCV bars, adjustment basis, source revision and matching file digests. If any of these inputs are unavailable, ask the data owner for the missing record before evaluating. Keep private studies local.

## 8. Check universe coverage

Use `single` for one instrument or `independent` for separate histories. Both leave historical universe coverage unverified. For `historical_universe`, supply dated membership and matching [Data Quality Checker]({{ '/en/skills/data-quality-checker/' | relative_url }}) evidence. Review any warnings. Structural checks alone cannot verify the provider's history.

## 9. Resolve unknown results

| Reason | What to check |
|---|---|
| `WARM_UP` | Supply enough history for the lookback, lag and any burn-in. |
| `MISSING_SESSION` | Verify the missing scheduled bar against the source. Keep the date in the grid. |
| `LATE_INPUT` | Compare availability with the original decision cutoff. |
| `ZERO_DENOMINATOR` | The previous mean volume was zero. A current zero against a positive mean is instead a valid ratio of zero. |
| `NO_PREVIOUS` | A crossing lacks an eligible preceding decision. |

Preserve `UNKNOWN` separately from `FALSE`. If validation rejects a price basis, revision or digest, reconcile the source and study before retrying.

## 10. Test for future data leakage

Use [Lookahead Bias Tester]({{ '/en/skills/lookahead-bias-tester/' | relative_url }}) to remove or replace later bars and compare the earlier values and states. These should stay unchanged. See the [indicator definitions and reproducible test](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-signal-library/references/indicators.md) for a moving-average example.
