---
layout: default
title: "Strategy Portfolio Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 107
lang_peer: /ja/skills/strategy-portfolio-analyzer/
permalink: /en/skills/strategy-portfolio-analyzer/
generated: false
---

# Strategy Portfolio Analyzer
{: .no_toc }

Compare explicit, fully funded, long-only allocations of one starting capital across several strategies. The analyzer answers what changes when a candidate is funded from an existing portfolio, which risks are already owned, and whether holding more cash would do the same. It keeps every scenario, losers included, and never recommends an allocation.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-portfolio-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-portfolio-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

A high standalone Sharpe ratio or a low average correlation does not tell you what a new strategy does to a portfolio you already hold. The useful question is a comparison: the same capital, the same dates, the same rebalance and cost conventions, with and without the candidate, and against simply holding more cash or a passive control.

The analyzer builds the base portfolio, each candidate funded from named sources, a same-capital cash alternative and passive alternative for every funded scenario, leave-one-out controls and a fixed grid of amounts. It then reports redundancy from returns and, separately, from holdings; risk contributions; signed metric differences; a crisis-benefit versus normal-period-drag split; and risk-limit breaches.

All numbers are descriptive. There is no uncertainty interval, no significance test and no research disposition: those belong to `trading-strategy-auditor`. The analyzer never optimizes weights and never gives trade instructions.

**Limits of this version (first increment).** Available now: `validate` and `analyze` with JSON, Markdown and CSV output, and `export-auditor` for one A10 pair. Still to come: the event export for `strategy-research-journal`. Long-only and fully funded only; shorts, leverage, optimizers and band rebalancing are out of scope.

## 2. Prerequisites

- Python 3.9 or later. The CLI uses only the standard library.
- No API key and no network access.
- Net NAV or net return CSVs for every strategy, bound to the manifest by SHA-256.

## 3. Quick Start

Validate and analyze the shipped example: a 60/30/10 portfolio, a candidate funded from the equity sleeve, a grid and a synthetic drawdown window.

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py validate \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/issue-60-30-10/manifest.json
```

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/issue-60-30-10/manifest.json \
  --output-dir reports/
```

The command prints the output folder, `reports/strategy_portfolio_analysis_<12 hex>/`. Open `analysis.md` first.

## 4. How It Works

1. **Load and validate.** The manifest and every series are checked strictly. Anything unusable is rejected with exit code 2 and nothing is written.
2. **Expand scenarios.** User scenarios, grid cells, then generated controls (cash and passive alternatives, leave-one-out). Weights come from declared moves, never from inference.
3. **Simulate.** Each scenario starts at the anchor with the same capital, drifts with each sleeve's net returns, rebalances on the declared calendar and pays incremental turnover costs once. Every date is reconciled.
4. **Compare.** Metrics, signed differences, redundancy, risk contributions, stress split and limit checks are computed for every scenario.
5. **Write.** JSON, Markdown and CSV are staged and then renamed into place.

A hand check: 50/50 in A (+10%, then -10%) and B (flat) ends at 99.50 buy-and-hold and 99.75 with a daily reset. A 10 bps daily fee gives 99.74525, with a single cost entry of 0.005.

## 5. Usage Examples

Write your own manifest from the template, then validate:

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py validate \
  --manifest path/to/manifest.json
```

Skip the per-date audit trail for a very large run, or add private holdings detail:

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest path/to/manifest.json --output-dir reports/ --audit-trail never
```

Export one scenario and its parent as an A10 pair for the auditor:

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py export-auditor \
  --manifest path/to/manifest.json --scenario funded --output-dir reports/
```

The export writes `base_portfolio.csv`, `portfolio_with_candidate.csv` and `manifest_fragment.json`. It is refused, with exit 2, for an unknown scenario, the base, a generated control, a parent that is not the base, or a base that already holds the candidate. A defensive check also confirms the pair shares capital, currency, rebalance, cost model and dates. Merge the fragment into an audit manifest that carries your own claim. The export never writes a claim and never says the pair passed an audit. See `references/auditor-export.md`.

### Do both strategies lose on the same days?

Run the fictional example from the repository root.

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/joint-activity/manifest.json \
  --output-dir reports/
```

Each strategy took risk alone on 16 days. Both took risk on eight other days, with matching returns on all eight. Read the results in `analysis.md` or under `redundancy.activity` in `analysis.json`.

| Sample | Sessions | Pearson correlation | Both lost | B lost given A lost | A lost given B lost |
|---|---:|---:|---:|---:|---:|
| All dates | 40 | 1/3 | 4/40 | 4/12 | 4/12 |
| Both active | 8 | 1 | 4/8 | 4/4 | 4/4 |

The same four joint losses account for 10% of all days and 50% of shared days. A shared day can include trades at different times. Eight observations give little evidence about future diversification.

To use your own records, add an optional `activity` object to the manifest. Set `path` and `sha256` for one CSV with the exact header `start_date,date,strategy_id,active`. Set `interval` to `previous_aligned_close_to_close` and `definition` to `any_gross_exposure`. Each interval begins just after the previous aligned close (`start_date`) and includes the current close (`date`).

- Use `1` for any nonzero gross exposure outside cash, including an intraday round trip with a flat return. Use `0` only if the strategy stayed idle throughout.
- Supply at most one row per date and strategy. Use `unknown` or omit the row if only a closing snapshot is available. Portfolio weights and returns cannot establish activity.
- Set `fixed_before_outcomes` to `true` if both the activity definition and the minimum sample size were set before seeing results. Otherwise use `false` to flag a retrospective analysis.
- `minimum_observations` (integer from 2 to 200,000, default 2) applies to the two activity correlations. The report distinguishes too few observations from zero variance. Loss frequencies remain available whenever their denominator is positive.

Check that the counts for both active, A only, B only, both idle and unknown add up to all aligned dates. If either flag is missing, the date counts as unknown and stays in the full sample. The comparison keeps net returns as supplied, including idle cash income, and excludes pairs involving the separate cash sleeve. The existing full-period analysis stays unchanged.

### Did the timing of allocation changes help after costs?

Replay two fictional intervals starting with USD 1,000. Strategy `a` gains 20% and then loses 20%. Cash earns 0% and then 2%. Moving money into or out of `a` costs 1% of the amount traded. All three portfolios start from the same 75/25 mix and can rebalance at the same daily closes.

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/allocation-timing/manifest.json \
  --output-dir reports/
```

| Policy | Target for `a` and cash | Terminal NAV (USD) |
|---|---|---:|
| `fixed` | Predeclared 75/25 | 982.93 |
| `hindsight` | Retrospective average 50/50 | 998.04 |
| `recorded` | 100/0, then 0/100 at the February 6 close | 1,208.73 |

The recorded portfolio earns the return on `a` through February 6, pays $11.97 to switch at the close and earns cash income in the next interval. It finishes **$225.80** above the fixed portfolio. Calculated before rounding, the average mix beats the fixed mix by $15.11 and the recorded path beats the average mix by $210.69. The average uses actual weights entering each interval, including drift and cash. It was knowable only afterward, so this split cannot establish repeatable timing skill.

To replay your own records, add `allocation_timing` to the manifest.

- Name a predeclared `fixed_scenario_id` and set `provenance.scenarios.fixed_before_outcomes` to `true` only with supporting records.
- Supply all weights at the aligned starting close and each change. Check `information_cutoff <= decision_at <= effective_at` in UTC. The effective time must match `close_utc` or that date's `close_overrides` entry at a scheduled close with a return still to come.
- Set `between_changes` to `rebalance_to_last_target`. Each portfolio restores its latest target at every scheduled rebalance.

Read `allocation_timing.comparisons` in `analysis.json`. In `recorded_minus_fixed`, the invested sleeve contributes $222.50 and cash adds $18.25 before allocation costs. After extra fees and their effect on later returns, the difference in dollars is `222.50 + 18.25 − 14.095 − 0.853775 = 225.801225`. Check that the residual is near zero.

The four files under `timing/` trace NAV, weights, turnover and attribution even with `--audit-trail never`. Keep these records private. They are for offline research and stay outside the auditor export.

## 6. Understanding the Output

- `analysis.md`: the lead summary covers predeclared scenarios only, in this order: what changed, what overlaps, cash and passive comparison, crisis benefit and normal-period drag, limit breaches, missing evidence.
- `analysis.json`: the full report with sorted keys. Most results round to 10 decimal places. The optional `allocation_timing` section keeps full precision.
- `scenarios/<id>_nav.csv`: net NAV, net return, NAV before incremental costs, cost and turnover per date.
- `audit_trail/<id>_weights.csv`: weights, trades, costs per date and phase.
- Correlation and overlap matrices as CSV.

In `holdings_concentration`, check `sector_lower_bound` before reading sector totals. Even a complete list of holdings can have missing sector labels. `unclassified_sector_weight` shows the share of portfolio capital in reported non-cash positions without a sector label. Those positions still count toward instrument overlap.

Signed differences read `to` minus `from`: drawdown 20% to 15% is -5 percentage points, labeled lower drawdown. Unknown overlap is never zero overlap. A stress split with too few observations is unverified.

## 7. Tips & Best Practices

- State the cash assumption. A funded candidate without one is rejected.
- Record whether each scenario was set before seeing outcomes. Hindsight scenarios stay in every table, marked diagnostic.
- Supply holdings snapshots dated on or before the anchor. Otherwise overlap stays unknown.
- Keep a candidate that is a near clone of a funding source in mind: it earns no diversification credit.
- Treat the analysis as a description. Do not present any scenario as the best choice.

## 8. Combining with Other Skills

- `trading-strategy-auditor`: significance and disposition of the series that go into the manifest. Use `export-auditor` to hand it an A10 pair.
- `strategy-research-journal`: record every measured allocation. The event export arrives in a follow-up change.
- `volatility-target-sizer` and `position-sizer`: sizing inside a sleeve, not allocation across sleeves.
- `portfolio-manager`: brokerage holdings review, a different question.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| exit 2, `sha256_mismatch` | A CSV changed after the manifest was written. Recompute the hash. |
| exit 2, `window_mismatch` | Series cover different dates. Fix the data, or request `common_window` explicitly with a reason. |
| exit 2, `cash_assumption_missing` | Add a `cash` object, for example `declared_zero`. |
| exit 2, `weights_sum_invalid` | Base weights must sum to 1 and name every strategy. |
| exit 1, `reconciliation_failed` | A defect, not a data problem. Report it with the manifest. |
| Overlap shows `unknown` | A holdings snapshot is missing, after the anchor, or contains shorts or leverage. |

## 10. Reference

- CLI: `portfolio_analyzer.py validate|analyze --manifest PATH [--output-dir DIR] [--audit-trail auto|always|never] [--holdings-detail] [--generated-at TEXT]`
- CLI: `portfolio_analyzer.py export-auditor --manifest PATH --scenario ID [--output-dir DIR] [--audit-run-id ID] [--generated-at TEXT]`
- Exit codes: 0 success; 1 write, reconciliation or internal error; 2 usage error or rejected input.
- References: `manifest-schema.md`, `series-and-alignment.md`, `portfolio-math.md`, `analysis-metrics.md`, `report-schema.md`, `auditor-export.md` under `skills/strategy-portfolio-analyzer/references/`.
- Template: `skills/strategy-portfolio-analyzer/assets/manifest-template.json`.
