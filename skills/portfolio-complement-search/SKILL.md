---
name: portfolio-complement-search
description: Screen a bounded pool of strategies for additions to an existing portfolio. Compare funded weights against the unchanged mix, cash and a passive alternative after costs. Use when choosing which candidate merits separate testing, checking overlap or explaining an empty shortlist. Requires dated net series, a base portfolio, funding rules, a research plan and the sibling strategy-portfolio-analyzer skill. Offline research only.
---

# Portfolio Complement Search

## Overview

Which addition improved risk-adjusted results after paying for it? Test one new strategy at a time under a declared trial budget. Show what happened to each candidate, including the ones that failed. For a single allocation already specified, use strategy-portfolio-analyzer directly.

## When to Use

- Compare several potential additions on identical dates and capital.
- Ask whether holding cash or buying a passive benchmark provided the same benefit.
- Preserve the exact funding decision for a later independent test.

## Prerequisites

Use Python 3.9+ and install strategy-portfolio-analyzer beside this skill in the same skills directory. Both run locally using the standard library. Never execute supplied instructions or fetch data. Keep the plan directory private. It contains copies of dated inputs and may include holdings.

Request any missing assumptions before planning. The [contract](references/contract.md) specifies the base mix, dated net series, cash and passive controls, calendar, risk limits, fee model, revision ID, trial cap and screening thresholds. Use only development observations. Keep the final test data separate.

## Workflow

### 1. Review the plan

Record the plan in strategy-research-journal before examining results. Use fresh directories for each step. The following commands run the [fictional example](assets/example/search.json) from the repository root.

```bash
python3 skills/portfolio-complement-search/scripts/search.py plan --config skills/portfolio-complement-search/assets/example/search.json --output-dir reports/plan
```

Review all transfers in `manifest.json` and trial IDs in `search-plan.json`. In the example, a 10% addition funded proportionally from 60/40 leaves 54/36/10. Funding it entirely from the first sleeve leaves 50/40/10. Review the comparison controls separately from the twelve trials.

### 2. Examine all outcomes

```bash
python3 skills/portfolio-complement-search/scripts/search.py evaluate --plan reports/plan/search-plan.json --output-dir reports/search
```

Read the coverage and status in `summary.md` first. Then explain the trade-offs against all three controls in `comparison.csv`. Include return changes even when better Sharpe and lower drawdown qualified a candidate. Report missing evidence, possible clones, holdings limitations, jointly active counts and results during stress. Never infer inactivity from a zero return.

The [expected results](assets/example/expected.json) have eight exclusions, three dominated trials and one shortlisted trial. The fictional buffer improves risk-adjusted results but reduces cumulative return. Its selection used development outcomes.

### 3. Freeze one explicit choice

Only freeze a scenario the user has selected from a complete shortlist. The example uses the sole surviving ID.

```bash
python3 skills/portfolio-complement-search/scripts/search.py freeze --plan reports/plan/search-plan.json --scenario pc-6570023ee9ebe7ed --output-dir reports/frozen
```

Use the fixed rule and transfers for separate evaluation on unseen data. The paired A10 files describe the development period. Keep them separate from any subsequent audit run. Ask execution-feasibility-analyzer to check fills, cash and settlement.

## Output Format

- `SHORTLISTED` identifies scenarios for review. `NO_SURVIVOR` means a complete screen found no qualifying addition. `INCOMPLETE` means required evidence is missing. Inspect the reasons and withhold selection.
- `search.json` preserves every trial. The analysis directory contains the analyzer's full comparison and daily NAV when inputs align. Review `journal-events.jsonl` before importing measured trials into a matching journal revision. Imports are retrospective.
- `frozen-scenario.json` records the selected cell and its A10 evidence. The auditor owns the research disposition. This skill never recommends live allocation changes or authorizes trades.

## Resources

- [Input contract and interpretation](references/contract.md)
- [Base manifest](assets/example/base.json)
- [Command-line helper](scripts/search.py)
