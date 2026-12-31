# Research Shadow Monitoring

Use this [daily workflow](https://github.com/tradermonty/claude-trading-skills/blob/main/workflows/research-shadow-monitoring.yaml) to compare local observations with a registered forward test. The researcher supplies the session records. Nothing here starts a scheduler, fetches quotes, runs a strategy, sends orders or approves a transition to paper or live trading. Keep real inputs and outputs private.

## Try the fictional example

Run from the repository root with Python 3.11 or later. The monitor uses the standard library and the repository's copy of Forward Test Designer.

```bash
python3 scripts/research_shadow.py \
  --manifest examples/workflows/research-shadow-monitoring/replay-inputs/manifest.json \
  --output-dir reports/shadow-demo
```

Read the directory printed on stdout. The [example](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/workflows/research-shadow-monitoring/replay-inputs/manifest.json) contains one rehearsal and three complete formal days. One day has no signal. Of two recorded signals, one is still open, so just one independent event is available. Research stays at `KEEP_COLLECTING` while the operating objective is `UNMET`. No effect estimate is due.

To try the following cases, make a copy of the input and use a fresh **demo** directory for each independent exercise.

| Change | What to check |
|---|---|
| Remove the last observation | January 14 is missing. Two of three sessions are complete. The state is `REPAIR_DATA`. |
| Set `metrics.drawdown_percent` to 100 as well | `STOP_RISK_LIMIT` takes priority. The missing session is still recorded. |
| Set one observed balance to a different value | The exception gives the first date, the expected and observed balances and the next manual check. |
| Change a revision ID on one observation | Validation fails before publishing another report. |

## Before the first formal session

1. Read the original [audit](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trading-strategy-auditor/SKILL.md). Check the run, strategy version, review disposition and every blocker. Only a frozen `SHADOW_REVIEW_CANDIDATE` with no blocking reasons is eligible for this workflow. Keep the source files. The CLI accepts the full audit or the fields shown in the example. The strategy version must match exactly. Before the audit, choose a public-safe version such as `1.0.0`. An identifier masked by the auditor cannot establish a match.
2. Freeze the [journal revision](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-research-journal/SKILL.md). Produce the [forward plan](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/SKILL.md) and append its `journal-event.json` once, before observation begins. Confirm the stored note with the journal's own `validate` command. Copy the stored event, including its writer-assigned `recorded_at` and `capture`, into `registration.note`. A retrospective import cannot serve as preregistration.
3. List every expected session in `registration.calendar` in increasing order. Use ISO dates and a reporting deadline `due_at` on the same or following UTC day. Include holidays and early closes according to the intended market schedule. The CLI checks ordering and the plan window. It cannot verify that the supplied calendar covers every intended session.
4. A human reviews the exact inputs after registration and before the first planned day. Record `decision` as `observe_only`, a reviewer alias, the actual UTC approval time and the three hashes in `registration.approval`. Use the plan's own `plan_sha256`. For the embedded audit and calendar, use the [designer's digest](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/scripts/forward_inputs.py) over each JSON value (sorted keys, UTF-8, no ASCII escaping, compact separators, SHA-256). A matching hash checks consistency. The reviewer must verify the original evidence, identity and timing independently.

The fictional registration is an excerpt. Never copy its approval or timestamps to a real plan. Keep pre-start amendments with their parent plan, reason, new registration and approval. Review in-progress amendments separately. An amended calendar or revision cannot replace an existing history.

## Record a daily snapshot

Supply a complete `research_shadow/1.0` manifest, up to 16 MiB, with the same audit, plan and registration on each run. Use a dedicated private output directory per registered plan. Use UTC timestamps in `YYYY-MM-DDTHH:MM:SSZ` format. The review cutoff `as_of` is the last second of a completed UTC day. Use only evidence available at that cutoff.

- `observations` is cumulative. Each item has its session `date`, original `recorded_at`, `mode` (`rehearsal` or `formal`), `plan_sha256`, `revision_id` and separate `expected` and `observed` objects. Supply independent local evidence for each side, using an existing comparison report if available. Include the original signal date even when a position closes later.
- Each side contains `records` and `balance`. Use the [five-field signal contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/references/contract.md#review-file). Join by signal ID. Event IDs may group several signals. The status captures the recorded decision and simulated fill state. Only `closed` has an outcome. Preserve `missed`, `unfilled` and `open`. Per-fill prices and quantities require separate execution evidence.
- Use the same units and rounding on both sides. Comparisons are exact. Two null balances omit the balance check. One missing balance is an exception. Detailed ledger reconciliation is optional.
- Empty record lists on both sides can confirm a complete no-signal day. Leave an absent session out of the input. A missing or late report or a mismatch blocks statistical testing until reviewed. A session awaiting its deadline delays the look. Duplicate identical observations count once. Conflicting duplicates, mixed revisions, future evidence and formal sessions outside the calendar are rejected.
- `metrics` contains the plan's risk and operating measurements. Supply values for the whole observation period through the cutoff, including any earlier risk breach. Independent events with an open signal wait until it closes. The forward designer applies its registered checks and stopping rules. Elapsed time cannot extend the original signal window.

## Continue and record the review

Start with `previous_summary_sha256` and `correction_reason` set to null. For each subsequent snapshot, copy `summary_sha256` from the most recent accepted summary into `previous_summary_sha256` and retain the same output root. Keep original session timestamps. Provide a reason for corrections, backfills of previously available records and same-cutoff changes. An open signal may close at a later cutoff. After a statistical look, preserve previously tested observations and never reuse a tested event for later signals.

If a signal was open at a statistical look and its closing values later disagree, inspect the latest `exceptions.json`. While the state is `REPAIR_DATA`, correct the disputed outcome using the source record and provide a `correction_reason`. The monitor checks that the event has never entered a test and that the rest of the original session is unchanged. Keep settled signals closed. A new settlement still requires a later cutoff.

A successful run writes a new numbered directory atomically. An exact retry returns the original directory and consumes no further look. Keep all directories intact and reconcile the chain with the private journal. A new empty directory has no knowledge of earlier looks. Exit 0 means a report exists, including when research must stop. Invalid evidence or a write failure exits 2.

| File | Manual review |
|---|---|
| `sessions.json` | Check dated formal rows. The actual start is the first recorded formal session. A missing row has a null signal count. |
| `exceptions.json` | Investigate the first difference, identify missing evidence and follow up on all remaining incidents. |
| `summary.md`, `summary.json` | Read the operational and research states separately. Check pending sessions, signal and event counts, prior looks, coverage, reasons and deadline. The review's `test` is null between looks. |
| `journal-note.json` | Verify the revision, summary hash, exception reference, unresolved count and amendments. After human review, append the note once with the journal CLI. Keep the reports alongside the journal and record follow-up decisions separately. |

A risk stop or terminal decision ends the series. Retain that evidence and use the registered reopening conditions for a separate human review. A successful [workflow replay](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/workflows/research-shadow-monitoring/replay.yaml) uses a disposable fictional journal. It provides no evidence about any user's prospective results.
