---
name: portfolio-ledger-reconciler
description: Rebuild daily cash, holdings and NAV from fills and corporate actions. Trace the first difference from independent snapshots. Use to investigate ledger drift, unsettled cash, missed fees, dividends or fractional shares after splits. Offline research only.
---

# Portfolio Ledger Reconciler

## Overview

Find the first close at which two records disagree. Reconstruct the account from opening balances and recorded events without consulting the comparison snapshots. Check individual quantities even when total net asset value (NAV) agrees.

## When to Use

- Investigate a balance exception in a simulation or shadow account.
- Trace a cash change to a fill, settlement, contribution, fee or income payment.
- Check that a reverse split preserved a fractional entitlement and that a later payment cleared it once.

## Prerequisites

Use Python 3.9+ with the standard library. Obtain the opening settled cash and positions, an explicit calendar, stable IDs, recorded fills with fees and settlement dates, cash movements, corporate actions, unadjusted marks and independent daily snapshots in one currency. Ask for missing evidence. Keep real inputs and reports private.

## Workflow

1. Check the [ledger contract](references/contract.md). Align the close times and instrument identifiers of the two sources. Confirm that the opening account has no unpaid or unsettled balances.
2. Prepare a private copy of the [fictional study](assets/demo.json). For fills exported by Execution Feasibility Analyzer, see the [recorded fills example](assets/execution.json). Verify the file digest and supply the execution sequence and settlement date of each fill.
3. Run the offline reconciliation into a new folder. From the repository root, try the worked example.

```bash
python3 skills/portfolio-ledger-reconciler/scripts/reconcile_ledger.py --manifest skills/portfolio-ledger-reconciler/assets/demo.json --output-dir reports/ledger-demo
```

4. Read `report.md`, then inspect `report.json` for every finding and `ledger.json` for the dated reconstruction. Start with the earliest exception and check supporting event IDs against the originals. Distinguish a verified difference from missing evidence.
5. Report settled and spendable cash separately. Explain external flows separately from investment results. Never silently change a record to force a match.

## Limits

This offline check cannot establish that a supplied calendar is complete or that a snapshot is independent. Keep the original evidence. For a single holdings snapshot, use Portfolio Manager's existing position reconciliation. The ledger does not connect to a broker, submit orders, recommend trades or authorize deployment.
