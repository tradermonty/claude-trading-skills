---
layout: default
title: "Exit Manager"
grand_parent: English
parent: Skill Guides
nav_order: 31
lang_peer: /ja/skills/exit-manager/
permalink: /en/skills/exit-manager/
generated: true
---

# Exit Manager
{: .no_toc }

Manage exit signals for open positions. Evaluates stop loss, take profit, trailing stop, timeout, regime-based exit, drawdown exit, and cooldown after stop loss. Outputs sell/hold decisions per position with rationale. Use when monitoring open positions, checking if a position should be closed, or managing risk on existing trades.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/exit-manager){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Evaluates open positions against multiple exit criteria and produces a sell/hold decision for each. Supports:

- **Stop Loss**: Fixed percentage below entry price
- **Take Profit**: Fixed percentage above entry price (risk/reward ratio)
- **Trailing Stop**: Dynamic stop that follows price upward
- **Timeout**: Close positions held longer than N days without sufficient profit
- **Regime Exit**: Close all positions if market breadth drops below critical level
- **Drawdown Exit**: Close position if unrealized loss exceeds threshold
- **Cooldown**: Don't re-enter a symbol closed by stop loss within N days. **Disabled by default** (`--cooldown-days 0`); enable with `--cooldown-days N`.

---

## 2. When to Use

- User asks "should I sell this position?" or "check my exits"
- Monitoring open positions for stop loss / take profit triggers
- After a market regime change (breadth drops, top risk rises)
- As part of an automated trading loop (monitor mode)
- When reviewing positions held longer than expected

---

## 3. Prerequisites

- No API keys required (uses position data passed as input or fetched from your broker)
- Python 3.9+ with standard library only
- Position data: symbol, qty, avg_entry_price, current_price, unrealized_plpc, days_held

---

## 4. Quick Start

```bash
Exit Manager Report
===================
Positions evaluated: 4
Sells: 1 (DPZ - stop loss hit)
Holds: 3 (COST, NXPI, PANW)

Details:
- COST: HOLD (up 0.30%, trailing stop at $1,063.44)
- DPZ: SELL (stop loss hit at $347.77, entry $348.71)
- NXPI: HOLD (up 1.44%, trailing stop at $253.90)
- PANW: HOLD (up 0.36%, trailing stop at $399.89)
```

---

## 5. Workflow

### Step 1: Gather Position Data

For each open position, collect:
- **symbol**: Ticker
- **qty**: Shares held
- **avg_entry_price**: Cost basis per share
- **current_price**: Current market price
- **highest_price**: Highest price seen since entry (REQUIRED for trailing stop; falls back to `avg_entry_price` if absent, which disables trailing. Re-feed prior `highest_price` output or persisted `positions_state.json`.)
- **unrealized_plpc**: Unrealized P&L percentage
- **days_held**: Days since position opened (optional, for timeout)

If position data is not provided, fetch from your broker's API. The script accepts any broker format that provides: symbol, qty, avg_entry_price, current_price, unrealized_plpc, days_held. Common brokers: Alpaca, Interactive Brokers, Tradier, etc.

### Step 2: Configure Exit Rules

Default rules (adjust per profile):

| Rule | Conservative | Moderate | Aggressive |
|---|---|---|---|
| Stop Loss % | 2% | 3% | 5% |
| Take Profit % | 4% | 6% | 10% |
| Trailing Stop % | 1.5% | 2% | 3% |
| Timeout (days) | 10 | 15 | 20 |
| Timeout min profit % | 2% | 2% | 3% |
| Regime exit (breadth) | < 20 | < 20 | < 15 |
| Position drawdown exit | -5% | -7% | -10% |
| Cooldown after stop (days, `--cooldown-days`; 0=disabled default) | 5 | 5 | 3 |

### Step 3: Evaluate Each Position

For each position, check in order (first trigger wins):

0. **Cooldown Violation** (highest priority): If `cooldown_days > 0` AND `days_since_stop < cooldown_days` → SELL
1. **Regime Exit**: If breadth < critical threshold → SELL ALL
2. **Stop Loss**: If current_price ≤ entry × (1 - stop_pct) → SELL
3. **Position Drawdown**: If unrealized_plpc ≤ drawdown_threshold → SELL
4. **Trailing Stop**: If current_price ≤ highest_price × (1 - trail_pct) → SELL
5. **Take Profit**: If current_price ≥ entry × (1 + target_pct) → SELL
6. **Timeout**: If days_held ≥ timeout_days AND profit < min_profit_pct → SELL
7. **HOLD**: If none of the above → HOLD

### Step 4: Execute Exits

For each SELL decision:
- Call your broker API to close the position (market order)
- Log the exit reason and P&L
- Update position state in trader-memory-core

For HOLD decisions:
- Update trailing stop level if price has moved up
- Log the hold reason

### Step 5: Report

Generate a summary:

```
Exit Manager Report
===================
Positions evaluated: 4
Sells: 1 (DPZ - stop loss hit)
Holds: 3 (COST, NXPI, PANW)

Details:
- COST: HOLD (up 0.30%, trailing stop at $1,063.44)
- DPZ: SELL (stop loss hit at $347.77, entry $348.71)
- NXPI: HOLD (up 1.44%, trailing stop at $253.90)
- PANW: HOLD (up 0.36%, trailing stop at $399.89)
```

---

## 6. Resources

**References:**

- `skills/exit-manager/references/exit_rules.md`

**Scripts:**

- `skills/exit-manager/scripts/exit_manager.py`
