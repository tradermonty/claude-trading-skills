---
layout: default
title: "VCP Intraday Entry"
grand_parent: English
parent: Skill Guides
nav_order: 75
lang_peer: /ja/skills/vcp-intraday-entry/
permalink: /en/skills/vcp-intraday-entry/
generated: false
---

# VCP Intraday Entry
{: .no_toc }

Check a frozen daily VCP trade plan against completed US regular-session 5-minute bars and same-slot relative volume. The skill reports whether the plan has confirmed, is still waiting, was invalidated, or cannot be assessed. It is alert and paper-review tooling only: it never submits, modifies or cancels an order.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/vcp-intraday-entry.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/vcp-intraday-entry){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

A daily VCP plan names a pivot, a structural stop and a price cap before the market opens. This skill answers one question for one symbol on one session: has the stock *closed* a 5-minute bar above the pivot, near the high of that bar, on enough volume for that time of day?

> **Not investment advice. No orders. Profitability unverified.** The skill never places, modifies or cancels an order and has no broker, quote or network code. A `CONFIRMED` or `ALERT_READY` result is not a trade approval. The historical figures in [Section 6](#6-understanding-the-output) come from an earlier portfolio engine, not from this CLI, and are not a profitability test of it. Beta status: use it for observation and paper review before anything else.

**What it solves:**
- Separates a real close above the pivot from a wick or a touch
- Compares volume with the same time slot on the previous 20 full sessions instead of a whole-day average
- Applies the stop before the signal: a stop touch always wins
- Expires a signal at the end of the next bar, so a stale breakout is not chased
- Fails closed: missing bars, bad timestamps or an unusable reference produce a status, not a guess

**Three-step pipeline:**

| Step | Skill | Role |
|---|---|---|
| 1 | [VCP Screener]({{ '/en/skills/vcp-screener/' | relative_url }}) | Finds candidates and the raw pivot (`pivot_price`) |
| 2 | [Breakout Trade Planner]({{ '/en/skills/breakout-trade-planner/' | relative_url }}) | Freezes the structural stop (`stop_loss_price`) and price cap (`worst_entry`) with an independent risk review |
| 3 | VCP Intraday Entry (this skill) | Checks one symbol-session snapshot against the frozen levels |

**Three modes:**

| Mode | Purpose | Key behavior |
|---|---|---|
| `signal` (default) | Offline snapshot check | Reports `CONFIRMED` and does not inspect the next bar for a price |
| `replay` | Historical next-bar execution modeling | Waits for the next bar to complete, then models `next_open x (1 + slippage_bps / 10000)`; the result is a proxy, not a fill |
| `live` | Optional alert-only monitor | Needs the planner and screener files, a persistent claim directory and a snapshot at most 90 seconds old |

---

## 2. Prerequisites

- **Python 3.11 or later.**
- **No API key, no network, no broker.** The skill reads JSON files you supply.
- **One dependency:** `pandas-market-calendars==5.2.2`, which backs the shared XNYS calendar vendored as `scripts/_market_calendar.py`. If it is missing, the CLI exits with code 2 and prints an install hint.

```bash
pip install -r skills/vcp-intraday-entry/requirements.txt
```

**What you must supply:**
- A pivot, stop and price cap frozen between the previous regular close and today's regular open. Copy the raw `pivot_price`, not a buffered `signal_entry`. Map `stop_loss_price` to `stop` and `worst_entry` to `max_entry` after reviewing their source timestamps. Do not import order templates.
- One normalized snapshot of completed, start-labeled 5-minute OHLCV bars from one provider, with one price and share basis. See the [input contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/vcp-intraday-entry/references/input-contract.md).
- Every regular slot from the open to the decision, plus every regular slot of the most recent 20 full sessions.

---

## 3. Quick Start

Run the CLI on the bundled synthetic snapshot. It is not a market signal.

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input examples/vcp-intraday-entry/confirmed.json
```

Expected result: `status` is `CONFIRMED`, `rvol` is `1.5` and `order_submitted` is `false`.

Then run it on your own snapshot, or tell Claude:

- "Check whether this VCP plan has confirmed on the 5-minute bars in snapshot.json"
- "Replay the next-bar open for this historical snapshot with 20 bps slippage"

---

## 4. How It Works

### 4.1 The signal rule

The first qualifying completed regular-session bar is the signal. It needs all of the following.

| Condition | Rule |
|---|---|
| Cross | The previous completed close (the open, for the first bar) is at or below the pivot, and the bar closes strictly above it |
| Close location | `(close - low) / (high - low) >= 0.60`, so the close is in the upper 40% of the range; the bar needs a nonzero range, and exactly 0.60 qualifies |
| Relative volume | Bar volume is at least 1.5x the median volume of the same time slot over the preceding 20 full regular sessions |
| Stop precedence | If any bar from the open through the signal bar has `low <= stop`, the result is `INVALIDATED` even if the bar also crossed |
| Expiry | In `signal` mode the signal expires when the next regular bar closes; a later bar in the same session never renews it |
| Last bar | A signal on the last regular bar has no next bar and is `SKIP` |

Reference sessions are full 6h30m sessions only. Half days are not counted and are never substituted for a missing full session. Holidays, weekends, early closes and DST come from the shared XNYS calendar.

### 4.2 Bars and time

- Bars must be completed and start-labeled. Provider end-labeled bars must be normalized first.
- A bar counts only once `start + 5 minutes` is at or before `as_of`. A partial or future bar never confirms.
- Pre-market and post-market rows are ignored. Duplicates collapse if identical and are invalid if they conflict.
- `frozen_at` must fall between the previous regular close and today's open.
- Structural risk from the cap is limited: `(max_entry - stop) / max_entry <= 8%`. This is not an account risk percentage.

### 4.3 Live safeguards

`live` mode adds checks that the offline modes do not have:

| Safeguard | Behavior |
|---|---|
| Freshness | Snapshot `as_of` and `received_at` must be ordered and not in the future; a snapshot older than 90 seconds is `STALE` |
| Signal age | The wall-clock time from the confirming bar close to the decision must be at most 90 seconds, inclusive. The clock is read again after evaluation, so processing time counts. The budgets do not add up |
| Late delivery | A signal whose data arrived more than 90 seconds after the bar close is `STALE` |
| Expiry | The signal is `EXPIRED` once the next bar closes on the wall clock |
| Plan binding | Needs an `ACTIONABLE_PREBREAKOUT` plan for the exact symbol and session, matched to the original screener export; levels are recomputed from the unbuffered pivot and last contraction low, and only levels and freeze time are carried over |
| Duplicate suppression | One claim file per symbol, session and signal slot in a persistent `--state-dir`; the second poll is `DUPLICATE` |
| Strict references | `--reference-policy same_slot` is rejected in live and signal modes (replay only) |
| Output | stdout only; `--output` is rejected in live mode |

The claim is written before output. A crash or delivery failure can lose an alert rather than send it twice. No scheduler, feed adapter or notification sender is included.

---

## 5. Usage Examples

### Example 1: Offline signal check

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input snapshot.json
```

`CONFIRMED` means the signal is valid until the next bar closes. Check the current executable price against `max_entry` yourself.

### Example 2: Historical replay with slippage

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input historical.json --mode replay --slippage-bps 20
```

`REPLAY_ELIGIBLE` carries `modeled_fill`, a proxy built from the next bar's open. A next open at or below the pivot, or a modeled price above the cap, is `SKIP`.

### Example 3: Save the result to a new file

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input snapshot.json --output reports/vcp_intraday_entry_snapshot.json
```

`--output` creates a new file and refuses to overwrite an existing one. Offline modes only.

### Example 4: Compare reference policies in replay

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --input historical.json --mode replay --reference-policy same_slot
```

Use this only for research on missing reference data. `strict` is the default and is the only policy allowed live.

### Example 5: Alert-only live check

<!-- exec: offline -->
```bash
python3 skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py --mode live --input snapshot.json --planner planner.json --screener original-screener.json --state-dir local-alert-state
```

Poll after each 5-minute bar finalizes, reusing the same `--state-dir`. If the screener metadata has a naive `generated_at`, add `--screener-timezone IANA_ZONE`, but only after you have confirmed the producer's timezone. Only `ALERT_READY` is a candidate for a downstream notification.

---

## 6. Understanding the Output

### Status table

| Status | Modes | Meaning |
|---|---|---|
| `WAIT` | signal, replay | No completed qualifying cross yet, or replay is waiting for the next bar to complete |
| `DATA_INSUFFICIENT` | signal, replay | A session slot, a reference slot or the replay next bar is missing, or the reference median volume is zero. Never read it as weak volume |
| `INVALIDATED` | signal, replay | A bar touched the structural stop at or before the signal |
| `SKIP` | signal, replay | No next regular bar, the next open is outside the buy range, or the session ended without confirmation |
| `EXPIRED` | signal, live | The next bar has closed, so the signal window is over |
| `CONFIRMED` | signal | Valid signal, offline only. Check the executable price yourself. Never route it as a live alert |
| `REPLAY_ELIGIBLE` | replay | Modeled next-open entry inside the buy range. A proxy, not a fill |
| `ALERT_READY` | live | Fresh, first and unclaimed signal. A candidate for a notification, not a trade approval |
| `STALE` | live | Snapshot too old, timestamps invalid, or the signal data or age exceeded 90 seconds. Suppressed |
| `DUPLICATE` | live | The claim for this signal slot already exists. Suppressed |
| `INVALID_INPUT` | all | Exit code 2 with a JSON error on stderr; no traceback |

In live mode the other statuses (`WAIT`, `DATA_INSUFFICIENT`, `INVALIDATED`, `SKIP`) can also appear and are not alerts.

### Result fields

Every result includes `order_submitted: false`. Results that reach the evaluation also include the source, `as_of`, `pivot`, `stop`, `max_entry` and `risk_per_share_at_cap`; a live `STALE` result rejected by the snapshot freshness check before evaluation carries only `status`, `reason` and `order_submitted`. Signal results add `signal_start`, `signal_close_at`, `rvol` and `reference_sessions`. Replay adds `next_bar_start`, `next_open` and, when eligible, `modeled_fill`. There is never a `fill_price`.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | The check ran and wrote a result. This is not a trade approval |
| 1 | The exchange calendar could not be queried |
| 2 | Invalid input, or the calendar dependency is not installed |

### Historical evidence and its limits

The rule comes from a 2021-2025 S&P 500 reconstruction in an earlier portfolio engine, with no market gate and a fixed stop, entry ceiling and 20-session time stop. These are observations from that engine, **not** a profitability test of this CLI.

| Entry method | Cumulative at 5 bps each way | Maximum drawdown | Closed trades |
|---|---:|---:|---:|
| Completed 5-minute price and same-slot RVOL | +25.15% | 18.70% | 456 |
| Completed 5-minute price, no RVOL gate | +13.52% | 32.27% | 693 |
| Next bar after touch (not true stop-order execution) | -0.35% | 32.14% | 606 |
| Daily close plus volume, next daily open | +2.80% | 3.07% | 25 |

Caveats:
- At 20 bps per side the two 5-minute variants were +11.38% with RVOL and -3.85% without.
- The daily variant had higher average realized R (+0.29R versus +0.12R) on a much smaller sample.
- Only 1,453 of 2,106 pivot-touch plans had matched data. Inclusion bias, costs, exposure comparability and unused-period validation remain unresolved.
- A parity replay of the CLI on those 1,453 candidate-days agreed on 1,451. The two differences, CFG (2024-10-28) and FTNT (2025-06-30), were exactly 0.60 close location; the CLI uses decimals and treats 0.60 as inclusive. This checks the rule, not P/L.

The strict versus same-slot audit, replayed at 5 bps on the same cohort, counts decisions only:

| Measure | strict | same_slot |
|---|---:|---:|
| Pivot-touch plans | 2,106 | 2,106 |
| Trigger-day daily OHLC reconciliation matched | 1,889 | 1,889 |
| `REPLAY_ELIGIBLE` | 641 | 759 |
| `SKIP` | 989 | 1,076 |
| `DATA_INSUFFICIENT` | 237 | 31 |
| `INVALIDATED` | 22 | 23 |

206 decisions changed, 118 became newly modeled entries, and no entry changed its first executable slot. Historical reference days were checked for slot completeness only, not daily OHLC reconciliation, and this is not a portfolio replay. More modeled entries are a coverage result, not better P/L.

---

## 7. Tips & Best Practices

- Run it in observation or paper mode first. Log the fresh ask against `max_entry` and track the shadow outcomes of volume rejects.
- Poll after each 5-minute bar finalizes, not on a fixed schedule that can miss the next-bar expiry.
- Treat `DATA_INSUFFICIENT` as a data problem to fix upstream. Do not forward-fill, and do not borrow a more distant session.
- Never wire stdout to a broker. Keep `CONFIRMED` and `REPLAY_ELIGIBLE` out of notification routing.
- Use one persistent `--state-dir` for all workers. Split stores defeat duplicate suppression.
- Verify that your provider's bars are start-labeled, finalized and on one price and share basis. The CLI cannot check feed latency, corrections or adjustments.
- Evaluate the edge on independently licensed data and an untouched period before relying on it.

---

## 8. Combining with Other Skills

| Workflow | Steps |
|----------|-------|
| **VCP pipeline** | VCP Screener picks candidates, Breakout Trade Planner freezes the stop and cap, and this skill checks the live-session confirmation |
| **Sizing after confirmation** | Feed the reviewed entry and stop into [Position Sizer]({{ '/en/skills/position-sizer/' | relative_url }}). This skill does not size positions |
| **Market timing** | Check [Exposure Coach]({{ '/en/skills/exposure-coach/' | relative_url }}) or the breadth skills before acting on any alert |
| **Thesis tracking** | Record the outcome of alerts you paper-trade in [Trader Memory Core]({{ '/en/skills/trader-memory-core/' | relative_url }}) |

This skill is intentionally not a step in any packaged workflow.

---

## 9. Troubleshooting

### `INVALID_INPUT` and exit code 2
Read the JSON `error` on stderr. Common causes: a timestamp without an offset, `frozen_at` outside the previous-close-to-open window, `session` that is a holiday or weekend, or `stop < pivot < max_entry` not holding.

### "pandas-market-calendars library not found"
Run `pip install -r skills/vcp-intraday-entry/requirements.txt`. The CLI exits 2 with this message until the dependency is installed.

### `DATA_INSUFFICIENT` with `REFERENCE_SESSION_INCOMPLETE`
One of the 20 full reference sessions lacks a slot. Supply the missing bars. Only research replays may compare `--reference-policy same_slot`.

### `DATA_INSUFFICIENT` with `SESSION_SLOT_MISSING`
A completed slot between the open and the decision has no bar. This fails closed because the gap could hide a stop touch.

### `STALE` in live mode
The snapshot or signal exceeded 90 seconds, or `received_at` is out of order. Poll sooner after the bar finalizes; the budgets do not add up.

### `DUPLICATE`
The signal slot was already claimed in `--state-dir`. This is expected on the second poll.

### Screener timestamp error
Naive `generated_at` values need `--screener-timezone` with a timezone you have independently confirmed. Ambiguous or nonexistent local times are rejected.

---

## 10. Reference

### CLI Arguments

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `--input` | Yes | none | Snapshot JSON path, or `-` for stdin |
| `--mode` | No | `signal` | `signal`, `replay` or `live` |
| `--reference-policy` | No | `strict` | `strict` or `same_slot`; `same_slot` is accepted only with `--mode replay` (otherwise exit 2) |
| `--slippage-bps` | No | `5` | Replay slippage in basis points, 0 to 500 |
| `--planner` | Live | none | Planner JSON with an approved `ACTIONABLE_PREBREAKOUT` plan |
| `--screener` | Live | none | Original screener JSON the plan was built from |
| `--screener-timezone` | No | none | IANA timezone for naive screener timestamps |
| `--state-dir` | Live | none | Persistent claim directory for duplicate suppression |
| `--output` | No | stdout | Create a new JSON file; not allowed in live mode |

### Snapshot fields

| Field | Description |
|-------|-------------|
| `schema_version` | Must be `"1.0"` |
| `symbol`, `session`, `source` | Ticker, exchange date `YYYY-MM-DD`, and a descriptive feed label |
| `frozen_at`, `as_of` | Offset-aware ISO 8601; `frozen_at` between the prior close and the open |
| `pivot`, `stop`, `max_entry` | Require `0 < stop < pivot < max_entry` |
| `bars` | Completed 5-minute `start`, `open`, `high`, `low`, `close`, `volume` rows |
| `received_at` | Live mode only: when the snapshot reached the monitor |

### Files

- Skill: `skills/vcp-intraday-entry/`
- CLI: `skills/vcp-intraday-entry/scripts/check_vcp_intraday_entry.py`
- Synthetic example, not a market signal: `examples/vcp-intraday-entry/confirmed.json`
- References: `input-contract.md`, `live-monitor.md` and `review-notes.md` under `skills/vcp-intraday-entry/references/`
