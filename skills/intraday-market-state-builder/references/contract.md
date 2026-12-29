# Trade Radar snapshot contract v1.0

The [input example](../assets/replay.json) and its [expected snapshot](../assets/snapshot.json)
are fictional. Validate consumers against the [JSON Schema](snapshot.schema.json).
The builder is an offline calculation. A caller owns subscriptions, normalization,
clock synchronization, calendar completeness, data rights and refresh cadence.

## Run definition

Supply one JSON object per session. Use UTC ISO 8601 strings with `Z` or explicit
offsets, seconds and up to six fractional digits. Output timestamps use UTC.

| Key | Meaning |
|---|---|
| `schema_version`, `run_id`, `mode` | Use `"1.0"`, a stable string ID and `simulation`, `replay` or `observation`. Mark any reconstruction with assumed receipts as simulation. |
| `watchlist_revision`, `watchlist` | A revision string and a nonempty ordered array of unique symbol strings. Start a new run if membership, order or fixed inputs change. |
| `source`, `feed_coverage`, `basis` | Required strings identifying the vendor or source, venue coverage and price adjustment basis. Use a single feed and consistent basis for plans, benchmark and all observations. |
| `session_id`, `calendar` | Selected UTC date and an array of sessions. Each entry supplies `session_id` (YYYY-MM-DD), `open`, `close` and boolean `full_session`. Give actual minute-aligned regular hours, including short sessions and DST changes. Omit holidays. Overnight sessions are unsupported. |
| `as_of` | Inclusive decision cutoff at or after the selected open on that UTC date. After close, populated rows become stale. |
| `max_bar_age_s`, `max_quote_age_s`, `flow_window_s`, `rvol_sessions` | Positive integers. The first three are seconds. The fourth counts previous full sessions. |
| `benchmark` | Optional market or sector proxy symbol. Supply its bars in the same array. It appears as a row only when registered on the watchlist. |
| `plans` | Optional object keyed by watchlist symbol. See the plan handoff below. |
| `events` | Array of observations for watchlist or benchmark symbols. An empty array retains every symbol as missing. |

## Observations and corrections

Every event needs `symbol`, `type`, `id`, `revision` (nonnegative integer),
`timestamp` (market time), `received_at` (first availability to the caller)
and the run's `basis`. Prices are USD per share in the range 1e-12 to 1e12.
Sizes and volumes are integer shares. Input integers are limited to 2^53 − 1.

- A `bar` carries `minutes: 1`, `open`, `high`, `low`, `close`, nonnegative
  `volume` and boolean `complete`. For a completed bar, timestamp the **end**
  of the interval. Convert feed start labels before ingest. Supply every minute
  from session open through the latest completed bar. No gap filling is performed.
- A partial bar is a cumulative observation of the current minute at a timestamp
  strictly inside it. Give different sample times distinct IDs. The latest
  eligible partial expires at the next minute boundary. A completed bar is
  a separate observation.
- A `quote` carries `bid` and `ask`. A `trade` carries `price` and positive
  `size`. Both channels are optional. See [flow definitions](flow.md).
  Depth is unsupported. Only actual depth observations could support a future
  book feature. Never derive it from bars or best quotes.

Keep a stable ID per symbol and observation across corrections. Receipt must
be at or after market time. Only records received by the cutoff are considered.
The highest visible revision wins, including on out-of-order delivery. Retain
older quote versions to classify trades at their own receipt times. Exact
duplicates are harmless. Conflicting copies of one revision, changes of
identity or two different bars for one timestamp invalidate the symbol.
A missing or malformed receipt cannot be dated and invalidates the symbol.
Observations outside supplied sessions are ignored. Only historical bars are
used from earlier sessions.

## Rows, units and minimum history

`coverage` counts the four row states. An `ok` row has a fresh completed bar.
A `stale` row retains old features for inspection. Age in seconds runs from
the latest completed minute end, with the exact limit still fresh. A `missing`
row has no completed bar and can still show a partial or quote. An `invalid`
row has unusable input. Inspect `issues` and `flow.quote_status` independently.
Missing data is null. No rank, probability, entry or execution is implied.

| Output | Calculation and availability |
|---|---|
| `bars.last_1m`, `last_5m` | Last completed minute and last complete block of five contiguous minutes anchored to session open. Aggregate using first open, maximum high, minimum low, last close and summed volume. Timestamp is the final bar end and receipt is the latest component receipt. |
| `bars.partial_1m`, `partial_5m` | Current partial sample, and any minutes after the last complete five-minute block plus that sample. Null when empty. These never enter completed features. |
| `features.last`, `path` | Last completed close and up to five most recent completed closes, oldest first. One completed minute suffices. |
| `high`, `low`, `range_pct`, `return_pct` | Session extremes through that close. Range is 100 × (high − low) / session open. Return is 100 × (last / session open − 1). |
| `pivot_distance_pct` | 100 × (last / frozen pivot − 1), available with a pivot and a completed minute. |
| `vwap` | Session estimate weighted by completed minute volumes using (high + low + close) / 3 per bar. Requires positive total volume. This approximation can differ from a trade-based VWAP. |
| `rvol` | Last completed minute volume divided by the median volume at the same minute offset from open across the prior N full sessions. Supply a complete calendar and that historical minute for each session. Missing references or a zero median yield null. |
| `relative_return_pct` | Symbol return minus benchmark return in percentage points. Both rows must be fresh and end at the same completed minute. |

`snapshot_id` is the hexadecimal SHA-256 digest of the output before inserting
the ID, serialized with Python `json.dumps` using sorted keys, ASCII escapes
and compact separators. It identifies the emitted state. Retain the original
tape and calendar for audit or replay.

## Plan handoff

1. Use `vcp-screener` to assemble candidates. Keep the original screen and
   timestamps outside this payload. An optional plan has an explicit
   `frozen_at` before open and one or both of nonempty `flags` (strings)
   and a `pivot`. A `vcp` flag requires the preceding session in the
   calendar and a freeze at or after that close.
2. From `breakout-trade-planner`, copy the raw `pivot_price` to `pivot`,
   `stop_loss_price` to `stop` and `worst_entry` to `max_entry`. The optional
   stop must be below the pivot and the cap at or above it. Exclude order
   templates and buffered signal entries.
3. Keep the full frozen plan and original completed bars for `vcp-intraday-entry`.
   Its own symbol, session, timestamp, stop, risk, cap and first-crossing checks
   still apply. It needs completed five-minute bars and the same five-minute
   slot from 20 prior full sessions. This builder's one-minute RVOL and
   illustrative two-session history cannot replace those inputs.

## Repeated cutoffs

From the skill directory, use Python with `scripts` on the import path.

```python
import json
from pathlib import Path
from radar_state import SnapshotBuilder, build_snapshot

tape = json.loads(Path("assets/replay.json").read_text(encoding="utf-8"))
engine = SnapshotBuilder(tape)  # reads configuration only
engine.update(tape["events"][:-2])
early = engine.snapshot(tape["as_of"])
engine.update(tape["events"][-2:])
late = engine.snapshot("2025-01-10T14:35:35Z")
assert early == engine.snapshot(tape["as_of"]) == build_snapshot(tape)
assert late == build_snapshot(tape, late["as_of"])
```

Append each delivery once with its true receipt time. Forward updates reuse resolved observations per symbol.
Rewinds and repeated IDs rebuild the affected series from its original records.
Future receipts are deferred and the affected series stays uncached until they arrive.
Use one builder per session and serialize updates. Memory and runtime grow
with tape size. Benchmark representative session lengths and feed rates before
setting a refresh interval.

`python3 scripts/benchmark.py --size 500 --save-input demo.json` creates a new
fictional input. Without arguments it checks 100, 200 and 500 symbols at two
cutoffs in the opening minutes. Each cycle reports coverage, new arrivals,
local update plus snapshot time and a separate batch rebuild time in milliseconds.
It excludes disk I/O, transport, AI inference and UI refresh.
