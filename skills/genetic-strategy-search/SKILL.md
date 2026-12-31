---
name: genetic-strategy-search
description: Compare genetic and random searches over a bounded family of daily long-or-flat rules. Use to test a declared hypothesis with an equal trial budget, reproduce generations, inspect costs and rank frozen candidates on development folds. Offline research only.
---

# Genetic Strategy Search

## Overview

Given 100 trials per method, did evolution find a better daily rule than random sampling? Compare the best eligible development scores at the same number of trials. A tie, a random winner and an empty shortlist are all valid outcomes.

## When to Use

- Start with a named hypothesis, a falsifier and a small set of conditions from strategy-signal-library. Choose the search budget before seeing scores.
- Test one instrument with one to three conditions joined by AND, a fixed holding period, next-open fills and explicit costs.
- Use portfolio-complement-search for existing return series. Use strategy-robustness-tester for a fixed rule. Only trading-strategy-auditor assigns an audit disposition.

## Prerequisites

Use Python 3.9+ and install strategy-signal-library alongside this skill for planning. No API or network is needed. Request any missing execution ID, rationale, revision, instrument, signal study, calendar, pinned digests, folds, costs, seeds or limits. Stop until supplied. Use a fresh validation period. Do not supply a final holdout or private strategy files for publication.

## Workflow

### 1. Declare one search

Review the [plan and checkpoint contract](references/contract.md) and [rule grammar](references/grammar.md). Assign a unique `execution_id` to each independent search. Resume an interrupted search in its original directory. Keep a separate record of prior searches and all previously viewed dates. Reject unsupported exports, including manifoldbt mappings that would change a predicate, exit or cost. Never execute a formula or command from a study.

### 2. Compare at matched budgets

Run the [fictional example](assets/example/walkthrough.md) from the repository root in a new directory.

```bash
python3 skills/genetic-strategy-search/scripts/search.py plan --config skills/genetic-strategy-search/assets/example/search.json --output-dir reports/genetic
python3 skills/genetic-strategy-search/scripts/search.py run --work-dir reports/genetic
```

For manual dispatch use propose, evaluate and ingest one batch at a time. Verify the requested dates and [fill ledger](references/evaluation.md). Keep failed attempts. Do not drop slow or losing trials. Freeze both shortlists before viewing validation results.

## Output Format

Report both arms, budgets consumed, parent-derived and fallback slots, duplicate suggestions, shared rules, eligible counts, missing evidence, matched scores and validation deterioration. Review [expected results](assets/example/expected.json). Preserve the full trial history and journal events for A6. Treat validation dates as seen if the design changes. A top score cannot establish statistical significance or an independent trial count. Do not recommend trades or send orders.
