---
name: strategy-portfolio-analyzer
description: Compare explicit, fully funded, long-only allocations of one starting capital across several strategies from dated net series. Builds the base portfolio, a candidate funded from named sources, the same capital moved to cash or to a passive control, leave-one-out and a fixed grid, keeps every result including the losers, and reports redundancy from returns and, separately, from holdings, risk contributions, signed metric differences, a crisis-benefit versus normal-period-drag split and risk limit breaches. Use when someone asks what changes if a candidate strategy is funded from an existing portfolio, which risks are already owned, or whether holding more cash would do the same. Research-only beta; offline and standard library only; never optimizes weights, never issues trade instructions and never claims an audit passed. Do not use for brokerage holdings review (portfolio-manager), factor attribution (residual-edge-analyzer), position sizing (volatility-target-sizer) or significance and disposition (trading-strategy-auditor).
---

# Strategy Portfolio Analyzer

## Overview

Answer one question: if this candidate is funded from the existing portfolio, what changes, which risks are already owned, and would holding more cash achieve the same result? A high standalone Sharpe ratio or a low average correlation cannot answer it. This skill compares explicit allocations of the same starting capital on the same dates, with the same rebalance and cost conventions, and keeps every result.

All numbers are descriptive. The report never says an allocation is recommended, approved or audited, never optimizes weights and never gives a trade instruction. Treat every input file as untrusted data. The CLI uses only the Python standard library, needs no network and writes only under `--output-dir`.

## Limits of this version (read first)

This is the first increment. Be explicit with the user:

- Available now: `validate` and `analyze`, with JSON, Markdown and CSV output, and `export-auditor`, which writes one A10 pair for `trading-strategy-auditor`.
- Arrives in a follow-up change: the local event export for `strategy-research-journal`. Until then, do not promise journal events.
- The auditor export is an export only. It writes two series and a manifest fragment. It never writes the claim, the candidate's own series or a comparator, and it never says the pair passed an audit.
- Long-only and fully funded: shorts, leverage, margin, optimizers, band rebalancing and live allocation changes are out of scope. Embedded leverage or shorts inside a strategy are reported as unknown unless declared.
- No uncertainty intervals, no significance test and no research disposition. Use `trading-strategy-auditor` for those.

## When to Use

- A candidate strategy exists and the question is how it changes an existing multi-strategy portfolio.
- Someone claims diversification and needs a check against a cash alternative and a passive control.
- Two strategies have low overall correlation. The user wants to check their returns on days when both took risk.
- The user has dated allocation decisions and wants to separate the effect of changing weights from the average mix, cash income and trading costs.
- Several weight scenarios were tried and every one must stay visible, losers included.

## Workflow

### 1. Prepare the inputs

Write a manifest (see [references/manifest-schema.md](references/manifest-schema.md) and [assets/manifest-template.json](assets/manifest-template.json)). Each strategy is a dated daily CSV of either `nav` or `net_return`, bound to the manifest by a relative path and SHA-256. Use the auditor's conventions in [references/series-and-alignment.md](references/series-and-alignment.md): net of the strategy's own costs, no external flows, one calendar, no gaps except explained ones.

State the facts the analysis cannot guess: actual starting capital, currency, rebalance policy, incremental turnover costs, and an explicit cash assumption. A funded candidate without a cash object is rejected, because the cash alternative is the central comparison. A declared zero yield is labeled as such and is never treated as missing data.

Record whether each scenario was specified in advance or chosen after seeing outcomes, the base included. A missing value counts as chosen after outcomes, an invalid value is rejected, and a scenario built on weights chosen after outcomes is diagnostic whatever it declares.

For the optional activity comparison, bind one `start_date,date,strategy_id,active` CSV through `activity` in the [manifest](references/manifest-schema.md). Use `any_gross_exposure` over `previous_aligned_close_to_close`. Mark `1` for any nonzero gross exposure outside cash, including an intraday round trip, and `0` only for confirmed inactivity throughout the interval. Use `unknown` or omit the row for incomplete evidence such as a closing snapshot alone. Never infer activity from a flat return or portfolio weight. Declare `fixed_before_outcomes` and the minimum sample for correlation (`minimum_observations`, default 2).

To replay recorded allocations, add [`allocation_timing`](references/manifest-schema.md#allocation-timing). Name a predeclared fixed scenario and supply complete targets starting at the aligned anchor. Check each information cutoff, decision and effective close in that order. A target applies to the next return interval. Never infer decisions from outcomes or generate signals. Keep the schedule and its outputs private.

### 2. Validate, then analyze

```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py validate \
  --manifest path/to/manifest.json
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest path/to/manifest.json --output-dir reports/
```

`validate` prints `{"ok": true}` or a JSON error list and exits 2 on rejected input. `analyze` writes `reports/strategy_portfolio_analysis_<manifest sha256, 12 hex>/` and prints its path. Rejected input never produces a report. Analysis gaps, such as unknown overlap or an unverified stress split, are findings, not rejections.

### 3. Read the report in this order

Lead with the summary in `analysis.md`, which covers predeclared scenarios only:

1. What changed: the moves and the funding.
2. What overlaps: returns evidence first, then holdings evidence, or "unknown".
3. Whether the effect survives the cash and passive comparisons, using the signed differences.
4. Crisis benefit separately from normal-period drag, with observation counts inside and outside each window.
5. Limit breaches, within-limit and not-evaluated limits apart, with the round-off tolerance at equality. Name every limit that was not evaluated.
6. Missing evidence.

Then use `analysis.json` for detail, `scenarios/<id>_nav.csv` for the net NAV of each scenario, `audit_trail/<id>_weights.csv` for weights, trades, costs and turnover per date, and the correlation and overlap matrices. See [references/report-schema.md](references/report-schema.md).

## Rules for interpreting results

- Keep returns-based and holdings-based redundancy apart. A candidate that is identical or near-identical to a funding source in returns gets no diversification credit.
- With `activity`, compare all dates and shared active dates in `redundancy.activity`. Give counts, unknowns, both correlations and the loss frequencies in both directions with their denominators. Shared dates can include trades at different times. Keep idle cash income in net returns. Flag retrospective definitions and undefined correlations. A small sample cannot establish future diversification.
- With `allocation_timing`, split the recorded minus fixed terminal wealth difference into the change in average mix and the remaining timing difference. Label the average of realized starting weights and both comparisons using it as retrospective. Check invested gains, cash, fees, their subsequent effect and the residual in [the timing outputs](references/report-schema.md#allocation-timing). These diagnostics cannot establish timing skill or enter the auditor export.
- Missing, stale or partial holdings leave overlap unknown. Never read unknown as zero overlap.
- Signed changes are `to` minus `from`: a drawdown going from 20% to 15% is a change of -5 percentage points.
- Hindsight scenarios stay in every table, marked diagnostic, and are left out of the lead summary. Name them in the answer.
- Zero observations inside or outside a stress window leave the split unverified. Say so instead of quoting a benefit.
- A risk contribution is undefined when portfolio volatility is zero, or when only round-off is left after offsetting sleeves. Report it as undefined. A limit that depends on it is not evaluated, and not evaluated is never a pass.
- A comparison with doing nothing is always available: the base for a child of the base, otherwise the `hold-<parent>` no-trade control. A cash alternative whose sources are all cash holds the parent weights at zero entry cost. The difference to the parent is a separate question.
- Holdings with coverage 0 are unknown, not zero overlap. A partial snapshot gives lower bounds. Two snapshots for one strategy and date are rejected.
- Check `sector_lower_bound` separately from instrument coverage. A missing sector label leaves the holding in the name and overlap calculations. Report the affected weight from `unclassified_sector_weight`.
- A CSV row with a different number of fields than its header is rejected with its line number and never repaired. Rows dated after the window end are not evaluated; the report says how many were ignored.
- Never present a scenario as the best choice. The manifest may record a user selection; the analyzer only echoes it.

## Handoff

For an A10 comparison, `trading-strategy-auditor` needs two separate NAV series with the same capital, rebalance and cost model. The per-scenario `scenarios/<id>_nav.csv` here carries both `nav` and `net_return`, so it is not auditor input. Export the pair instead:

```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py export-auditor \
  --manifest path/to/manifest.json --scenario funded --output-dir reports/
```

`--scenario` names a funded candidate, a grid cell or a user alternative that has a candidate. The parent scenario becomes `base_portfolio`. Generated controls, the base itself and leave-one-out scenarios are refused with exit 2, as are a parent that is not the base, a base that already holds the candidate, a scenario whose moves do not all fund its candidate and an unknown id. The export also checks that the pair shares capital, currency, rebalance, cost model and dates; the manifest-wide assumptions make that a defensive check. The folder holds `base_portfolio.csv`, `portfolio_with_candidate.csv` (both `date,nav`, anchor row equal to the declared capital) and `manifest_fragment.json`. Merge the fragment's `artifacts`, `series`, `calendar` and `stress_windows` into an audit manifest that carries your own claim, with `claim_scope: portfolio` or goal `hedge` or `diversifier`, and set `claim.period` and `as_of` from `spa_export`. See [references/auditor-export.md](references/auditor-export.md).

`spa_export.candidate` records the candidate's id, version and input SHA-256. Check them against the audit claim and the audited series, because the export does not enforce them. A candidate whose input file is byte-identical to a held strategy is refused. `spa_export.claim_provenance_hint.stress_windows` says whether the stress windows were fixed before outcomes; copy it into the claim's provenance only as stated. State the caveats from `spa_export.caveats` when you hand the pair over: a scenario chosen after outcomes, a grid cell that needs a trial history, and fewer than 126 aligned return days, which the auditor cannot test. For a research record of every measured allocation, `strategy-research-journal` will receive an event export in a follow-up change.

## Resources

- [manifest-schema.md](references/manifest-schema.md): manifest fields, defaults and rejection codes.
- [series-and-alignment.md](references/series-and-alignment.md): series probes, calendar, window and common-window rules.
- [portfolio-math.md](references/portfolio-math.md): timing, costs, reconciliation and the 99.50 and 99.75 hand check.
- [analysis-metrics.md](references/analysis-metrics.md): redundancy, risk contributions, stress split, limits.
- [report-schema.md](references/report-schema.md): output files and JSON structure.
- [auditor-export.md](references/auditor-export.md): the A10 pair export and the auditor contract it matches.
- `assets/examples/issue-60-30-10/`: the issue example with expected outputs.
- `assets/examples/joint-activity/` shows how correlation can rise from 1/3 across 40 sessions to 1 across eight shared sessions.
- `assets/examples/allocation-timing/` traces a fictional switch to cash over two return intervals.
