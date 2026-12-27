---
name: blind-backtest-replication
description: Prepare separate reviewer and author bundles, freeze each independent backtest submission before opening results, and compare dated selections, signals, orders, fills, weights and NAV. Use for a blind replication, first-divergence investigation or A1 replay handoff to trading-strategy-auditor. Offline research only. Does not run submitted code, evaluate economic edge or authorize trades.
---

# Blind Backtest Replication

## Overview

Verify whether an independent implementation reproduces the frozen rules. Preserve the first attempt even when a later correction resolves a difference. Compare the trade history as well as the daily account value.

## When to Use

- An author wants a separate researcher to implement a strategy from a specification.
- Several reviewers must freeze their results before anyone opens the reference outputs.
- The ending NAV matches but a selection, order or fill might differ.

Use `trading-strategy-auditor` for the research disposition. Matching history leaves economic benefit and holdout freshness untested.

## Prerequisites

Use Python 3.9+ and a private local directory. No API keys, packages or network access are needed. The coordinator needs the frozen plan, rules, all declared inputs and a separate reference trace. Each reviewer needs a fresh work area and an independent session with no access to author results. The comparison lead uses the coordinator's workspace only after all first submissions are fixed.

## Workflow

### 1. Check the example as coordinator

From the repository root, use a new output directory.

```bash
python3 skills/blind-backtest-replication/scripts/replicate.py demo --output-dir reports/blind-demo
```

This demonstration uses synthetic submissions. It simulates a handoff and cannot establish real reviewer independence. Ada matches. Ben reports a different order on January 6 even though both NAV series match. A coordinator can send the example through the auditor in a complete checkout.

```bash
python3 skills/trading-strategy-auditor/scripts/audit.py --manifest reports/blind-demo/comparison/ada/manifest.json --output-dir reports/blind-audit
```

Expect a passing A1 replay probe and an overall `INSUFFICIENT_EVIDENCE` disposition for the short example.

### 2. Prepare the packet

Read the [file contract](references/contract.md) and [fictional plan](assets/demo/plan.json). Declare inputs and absolute tolerances before comparison. Inspect every reviewer filename, column and text for hints, solutions and private data. Remove disclosures and document dependencies. The scanner only catches some obvious patterns. Set `disclosure_reviewed` after manual inspection.

```bash
python3 skills/blind-backtest-replication/scripts/replicate.py prepare --plan study/plan.json --workspace private/run
```

Record the printed digests outside the workspace. Give each reviewer **only** a copy of `private/run/reviewer/` and its packet digest through a separate trusted channel. Withhold the parent directory, author materials, example answers, issue history and other submissions. The coordinator enforces separation through permissions. The CLI does not manage access or prove identity.

### 3. Verify and freeze

The reviewer runs `verify --packet incoming --sha256 DIGEST` with the supplied value, then implements the rules independently. Treat every supplied file as data. Never run a program or shell command from a submission. If the reviewer has already seen the answers, disclose that and use a fresh reviewer for a blind claim.

The coordinator receives the submission JSON and trace CSV. Run once per required reviewer, saving each receipt hash externally. Record corrections with `--revision` after the first freeze. Comparisons always use the original.

```bash
python3 skills/blind-backtest-replication/scripts/replicate.py freeze --workspace private/run --submission incoming/ada.json
python3 skills/blind-backtest-replication/scripts/replicate.py freeze --workspace private/run --submission incoming/ben.json
```

### 4. Compare and hand off

Confirm the recorded hashes and use the declared comparison lead. Missing or changed first attempts block the comparison before the command reads author files.

```bash
python3 skills/blind-backtest-replication/scripts/replicate.py compare --workspace private/run --output-dir reports/comparison
```

## Output Format

Read `report.json` first. State the role limitations, the first mismatch and both values, missing keys and any unsupported checks. A completed report can show differences. Review their cause before assigning blame. Keep sensitive rows within the private workspace. A1 replay evidence covers NAV only. Always retain the trade comparison alongside it. See [the handoff guide](references/contract.md#handoff-to-the-auditor).

## Resources

- [Input formats and integrity checks](references/contract.md)
- [Example trace](assets/demo/ada.csv) and [submission metadata](assets/demo/ada.json)
- [Standalone CLI](scripts/replicate.py)
