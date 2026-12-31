---
layout: default
title: "Trade Signal Monitor"
grand_parent: English
parent: Skill Guides
nav_order: 121
lang_peer: /ja/skills/trade-signal-monitor/
permalink: /en/skills/trade-signal-monitor/
generated: false
---

# Trade Signal Monitor
{: .no_toc }

Which chart just entered your review list? Keep the watchlist in place, see changes by strategy and retire expired results even when quotes stop.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/trade-signal-monitor.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/trade-signal-monitor){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. What changed since the last scan?

Track VCP breakouts, rebounds, momentum and pullbacks separately. The monitor keeps the original rows in place, with a second list for each strategy. A symbol can qualify for more than one setup. Only a new entry appears in recent arrivals.

## 2. Try the offline replay

Run from the repository root with Python 3.9 or later. The fictional tape uses local rules. No API, key, scheduler or broker is required.

<!-- exec: offline ci -->
```bash
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --demo
```

Ask your agent to show the rebound timeline, count arrivals and explain why the final list is empty. Compare the summary with the [expected timeline](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-signal-monitor/assets/expected.json).

| UTC | BOUNCE | What changed |
|---|---|---|
| 14:35:05 | APPROACHING | Wait for recovery. The review list is empty with complete coverage. |
| 14:35:10 | APPROACHING | First qualifying observation. |
| 14:35:15 | CANDIDATE | Second confirmation. A single arrival is recorded. |
| 14:35:20–30 | CANDIDATE | Three refreshes preserve the original entry time. |
| 14:35:40 | STALE | No new quote. A clock tick removes the candidate. Coverage is incomplete. |

## 3. Follow a larger list

<!-- exec: offline ci -->
```bash
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --benchmark --size 200
```

Try 100, 200 or 500 symbols. In this replay SIM027 moves from fifth to first among rebound candidates but stays in row 27 of the main view. Five entries and five expiries occur. Step and view times measure local processing, excluding data acquisition, model inference, file writes and rendering.

## 4. Connect the producers

Use the [Intraday Market State Builder]({{ '/en/skills/intraday-market-state-builder/' | relative_url }}) snapshot with the matching [AI Trade Opportunity Ranker]({{ '/en/skills/ai-trade-opportunity-ranker/' | relative_url }}) output. The following example uses a single confirmation to illustrate expiry with the one available recording. Use a fresh private directory. The usual default is two consecutive qualifying cutoffs.

```bash
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py --demo --output ranking.json
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --snapshot skills/intraday-market-state-builder/assets/snapshot.json --decisions ranking.json --now 2025-01-10T14:35:16Z --store local-radar --watchlist-id demo --confirmations 1
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --expire --now 2025-01-10T14:35:18Z --store local-radar --watchlist-id demo --confirmations 1
```

BREAK appears in the VCP and momentum lists, then leaves both at the quote deadline. BOUNCE remains in the rebound list. Repeat a step and verify that no duplicate event is added.

## 5. Read the view and changes

- Keep the order in `current.json` → `watchlist`. Switch to `rankings` to prioritize a strategy. Check `recent` for the original arrival time, present state and active flag.
- Read `coverage` before interpreting an empty list. Review stale, missing or failed cells and treat `last_known` as historical.
- Read committed changes from `events.jsonl`. Preserve event IDs and the full original matrices for later evaluation. Rank and fit describe chart review priority. Neither estimates the return of a trade.

## 6. Set up a calling application

The application supplies a trusted processing clock and runs broad, shortlist and clock-only updates. Run expiry independently during outages and before display. Keep one private store per watchlist and comparison policy. The monitor sends no alerts or orders. Only the independent [VCP Intraday Entry]({{ '/en/skills/vcp-intraday-entry/' | relative_url }}) live workflow can evaluate its own alert conditions.

See the [input and persistence contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-signal-monitor/references/contract.md) and [optional session handoff](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-signal-monitor/references/handoff.md).
