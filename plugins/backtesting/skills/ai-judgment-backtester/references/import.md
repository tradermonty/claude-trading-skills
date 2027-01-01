# Import a Trade Radar run

Use `python3 scripts/backtest_judgments.py --radar /private/run/manifest.json --output-dir /private/result`
from the extracted skill. The importer reads local files only. Each path inside
the manifest must be relative to its parent directory and stay inside that
directory. Keep the original inputs alongside the report for audit. JSON
objects must have unique keys and finite numbers.

## Try a complete import

From the repository root, generate two matching fictional exports in a new
private directory. This example uses the offline ranker demo and fabricated
quotes. The stale and missing rows illustrate incomplete evidence.

```bash
run_dir="$(mktemp -d)"
python3 skills/intraday-market-state-builder/scripts/build_intraday_snapshot.py \
  --input skills/intraday-market-state-builder/assets/replay.json > "$run_dir/state.json"
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py \
  --demo > "$run_dir/rank.json"
cp skills/ai-judgment-backtester/assets/radar-manifest.json "$run_dir/manifest.json"
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py \
  --radar "$run_dir/manifest.json" --output-dir "$run_dir/result"
```

This is a deliberately adverse AI scenario. BOUNCE passes AI review and
then fails, falling to a bid of 47. The rejected BREAK rises to a bid of
103. Rules and features retain both names. This checks that the replay can
report both a losing selection and a missed winner. One simulated cycle
with missing market rows cannot support a performance inference.

For the optional monitor step, set `MONITOR_DIR` to the extracted
trade-signal-monitor directory if installed outside `skills/`. Run in the
same shell to create a second manifest with the linked monitor log.
The selection should remain unchanged.

```bash
monitor_dir="${MONITOR_DIR:-skills/trade-signal-monitor}"
python3 "$monitor_dir/scripts/monitor_signals.py" \
  --snapshot "$run_dir/state.json" --decisions "$run_dir/rank.json" \
  --watchlist-id example --store "$run_dir/monitor" \
  --now 2025-01-10T14:35:16Z --confirmations 1
python3 - "$run_dir" <<'PYTHON'
import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])
manifest = json.loads((folder / "manifest.json").read_text())
manifest["events"] = "monitor/events.jsonl"
(folder / "with-events.json").write_text(json.dumps(manifest))
PYTHON
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py \
  --radar "$run_dir/with-events.json" --output-dir "$run_dir/with-events-result"
```

## Collect local evidence

Use the [experiment contract](contract.md) to specify a plan before inspecting
outcomes. Supply one cycle per scheduled cutoff, in order. Keep the full
ordered watchlist even when few names qualify. `observations` may instead be
a relative path to a JSON array of executable quotes. Bar closes, AI decisions
and monitor events cannot supply this history.

| Manifest field | Source and interpretation |
| --- | --- |
| `cycles[].snapshot` | One version 1.0 point-in-time snapshot from intraday-market-state-builder (#1372). The importer checks the snapshot digest, completed bar times and receipt times. |
| `cycles[].ranking` | One version 1.0 ai-trade-opportunity-ranker (#1373) result for that snapshot. Use the full four-strategy matrix, including exclusions. Split a history file into one JSON object per cycle first. |
| `cycles[].shortlist` | Original shortlist passed to #1373. Required for an ambiguous expiry in the strategy under study, otherwise optional. Supply it to verify its digest, membership, source ranks, hard exclusions and plan expiries. |
| `cycles[].episode_id` | Optional stable label linking observations of the same setup within a session. |
| `events` | Optional path to trade-signal-monitor (#1374) event JSONL covering only the supplied snapshots. Include all strategies. Each event needs its original content ID and clocks. Changes are joined by snapshot, candidate, symbol and strategy for audit only. They never move a decision or create a fill. |
| `cycles[].vcp` | Optional map from symbol to a five-minute signal file for the VCP strategy. |

## Freeze the comparison

- Use `simulation` for simulated snapshots. Use `recorded` only for judgments
  made by the Jev adapter on observation snapshots. Market replays and the
  ranker's offline `recorded` adapter on nonsimulated data require
  `retrospective`. Preserve the original export time and provider logs.
  File hashes can detect inconsistent joins but cannot establish when a
  supplied history was created.
- Match the model, rubric ID, template and input feature version to the
  rankings and use the strategy's minimum fit. Keep source, adjustment basis,
  feed coverage, scope, TTL and feature windows fixed. Run IDs and watchlist
  revisions must be stable within each session.
- Rules use the supplied pre-screen rank, breaking ties in watchlist order.
  Hard exclusions and names outside the shortlist stay in the audit.
  A timeout, abstention or expiry during ranking leaves the pre-assessment
  opportunity in place. This includes a ranker that starts after the
  candidate expires. The importer records that judgment as `expired` if
  expiry was the sole exclusion and occurred after the cutoff but no later
  than the decision. For a shortlist ranking, the importer then requires
  the original shortlist to rule out a custom screening code called
  `expired`. AI availability starts at matrix publication.
  A market input that expires at the cutoff is already stale, even when
  the snapshot still reports `ok`. This makes the session incomplete.
- The importer requires `versions.features` to be `range-position-v1`.
  The feature score is 100 times the last completed close's distance above
  the low divided by the completed high-low range, or 50 for a flat range.
  It uses only snapshot features available at the cutoff. The score is
  independent of the recorded fit and of the later execution tape.
- For a paired order-flow study use the normalized format in the
  [experiment contract](contract.md). Keep the bar features, eligibility,
  clocks and expiry common. Supply independently captured judgments for each
  input set. A single matrix cannot establish the effect of removing flow.

## Five-minute breakout comparison

Use `strategy` set to `vcp`, a primary cadence of 300 seconds and a cycle
entry such as `"vcp": {"BREAK": "signals/break.json"}`. For each symbol,
save the vcp-intraday-entry output of `check_vcp_intraday_entry.py --mode signal`
using the same source, symbol, session, pivot, stop and maximum entry.
The signal data cutoff must be at or before the market snapshot. Capture the
actual publication time separately in the cycle, for example
`"vcp_available_at": {"BREAK": "2025-01-10T14:35:15.050000Z"}`. This field is
required for every supplied signal in recorded mode. Simulations and
retrospective studies default to availability at the snapshot cutoff. A
late publication never advances the review clock. The evaluator uses
the common review delay, entry cap and execution tape for all arms.

Only a confirmed five-minute bar aligned with the latest completed slot can
qualify. The confirmation expires by the next five-minute close. Invalidated
or expired setups cannot enter. Missing files omitted from the map, stale
slots and insufficient history count as missing evidence. Files claiming
a future observation, another session, a different plan or a replay fill
are rejected. The importer verifies the exported decision fields. Retain
the underlying bars and reference sessions separately to reproduce the
signal computation.
