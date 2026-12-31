---
name: trade-signal-monitor
description: Track intraday changes in a fixed watchlist, confirm new chart-review candidates by strategy, and expire stale results when a feed goes silent. Use ranked Trade Radar snapshots or rules-only decisions for offline replay and monitoring.
---

# Trade Signal Monitor

## Overview

Answer “What changed since the last scan?” without moving the chart a person
is watching. Keep registration order, separate strategy rankings and a recent
arrival list. Every candidate is for human review only.

## When to Use

- Follow a broad watchlist while refreshing a smaller group more often.
- Identify a newly confirmed setup and its first entry time even after it leaves.
- Distinguish an empty review list from an outage, a timeout or a stale quote.

## Prerequisites

Use Python 3.9+ with the standard library. Ask for a stable watchlist ID, a
private state directory per stream, a trusted UTC clock and matching market
and decision snapshots. Accept ranking output or compatible rules-only input.
If inputs are unavailable, offer the [fictional replay](assets/replay.json).
Keep real inputs, the state directory and journals local.

## Workflow

1. From this skill directory run the replay and inspect the
   [expected events](assets/expected.json). No API or credentials are needed.

```bash
python3 scripts/monitor_signals.py --demo
python3 scripts/monitor_signals.py --benchmark --size 200
```

2. Follow the [monitor contract](references/contract.md) for broad and
   shortlist updates. Submit one complete observation per cutoff. Advance the
   clock even between observations. A caller owns timing and data collection.
3. Check coverage before discussing rankings. Compare only within a strategy.
   Show the latest confirmation time, reason codes and original timestamps.
   Keep unavailable and expired rows visible without a current score.
4. For the optional end-of-session review use the
   [handoff notes](references/handoff.md). Leave delivery, read status and
   rendering to the application.

## Output Format

Report the session, mode, clock, coverage, new arrivals, removals and expiry
in the user's language. The store publishes current.json and an append-only
events.jsonl. Candidate entry means a chart merits human inspection. No event
is a live alert, an order or permission to trade. Preserve the separate
vcp-intraday-entry live checks. Never route a replay or AI score as an alert.
