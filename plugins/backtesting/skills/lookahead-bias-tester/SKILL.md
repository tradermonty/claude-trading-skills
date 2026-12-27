---
name: lookahead-bias-tester
description: Test whether earlier backtest decisions change when future observations are removed or modified. Compares frozen selections, orders, weights and NAV at multiple cutoffs and exports A2 evidence for trading-strategy-auditor. Use for lookahead checks on prices, features, historical membership or training data. Runs offline using supplied results or a trusted local adapter. No trading authorization.
---

# Lookahead Bias Tester

## Overview

Check whether information unavailable at a chosen time changes an earlier decision. Compare a frozen run against a repeat and two independent changes per input and cutoff. The report separates a changed decision, missing evidence and a baseline that cannot be reproduced.

## When to Use

- Test a claim that a rule uses only data known at each historical decision.
- Check whether later revisions, future index membership or full-sample transformations change earlier history.
- Supply perturbation evidence for auditor check A2. Run a separate execution review for price availability, fills and funding.

## Prerequisites

Use Python 3.9+ with the standard library. No network or API key is needed. Treat all submitted data as untrusted. Never invoke an external command, install dependencies or load executable code from a submission.

## Workflow

### 1. Freeze the scope

Record the run ID, strategy and runner versions, seed, decision schedule, session lag, input vintages, training window, tolerances and timestamped cutoffs **before** testing. Identify each decision input, including any missing upstream history. Declare one decision time per session with an explicit UTC offset. Read the [manifest and adapter contract](references/contract.md) for fields and a local Python example.

### 2. Run the offline example

From the repository root, choose an empty output directory.

```bash
python3 skills/lookahead-bias-tester/scripts/lookahead.py --manifest skills/lookahead-bias-tester/assets/example.json --output-dir reports/lookahead-demo
```

The fictional DEMO rule starts with USD 1,000. The first close above 99 triggers an order for two shares. It fills at the next open at 100 with no fees. Closes of 100 through 104 give NAV of 1,000, 1,002, 1,004, 1,006 and 1,008. Expect `PASS`, four comparisons, zero changes and four A2 files. This is a synthetic calendar.

### 3. Test an external strategy

Use `--prepare` to produce local requests. Have a trusted runner return one record for each observable decision, including no-action sessions. Freeze the original baseline separately from the repeat. Use `--responses` to check the completed comparisons. The CLI never executes a supplied program.

```bash
python3 skills/lookahead-bias-tester/scripts/lookahead.py --manifest plan.json --prepare --output-dir reports/jobs
python3 skills/lookahead-bias-tester/scripts/lookahead.py --manifest frozen.json --responses responses.json --output-dir reports/check
```

### 4. Report the result

Open `report.json` first. State the status, tested and untested inputs, first discrepancy, comparison counts, maximum differences and omitted exports. Compare the original baseline with the repeat before attributing a divergence to future information.

| Status | Meaning |
|---|---|
| PASS | All requested comparisons were invariant within the declared tolerances. |
| FAIL | At least one observable selection, decision, order, weight or NAV changed. Report any simultaneous gaps. |
| INCOMPLETE | Missing observations, responses, incompatible seeds or coverage gaps prevent a clean result. |
| NONDETERMINISTIC | The same-input repeat disagrees with the frozen baseline. Investigate reproducibility before testing leakage. |

Exit 0 means output was written. Exit 2 indicates invalid input, usage or a write failure. A clean result only applies to the tested inputs and cutoffs. It cannot verify the original publication times, adapter honesty, missing upstream computations, economic value or trading readiness.

## Output Format

`artifacts.json` contains entries for the auditor manifest. Keep **all** compatible evidence files together and preserve the complete report, including near-cutoff changes excluded from A2's stricter window. Never interpret a partial A2 import as a passing full study. The skill only supplies research evidence.

## Resources

- [Input contract, adapter workflow and auditor handoff](references/contract.md)
- [Frozen fictional example](assets/example.json)
- [Offline CLI](scripts/lookahead.py)
