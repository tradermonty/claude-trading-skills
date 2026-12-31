# Trade Radar ranking contract v1.0

A cycle is a comparison at one cutoff. The output answers which charts to inspect.
Keep the full matrix when evaluating selections. Comparing only winning rows
would hide missing judgments, displaced candidates and failed requests.

## Inputs

Use the v1.0 output of `intraday-market-state-builder` without editing it.
See the [snapshot](../assets/snapshot.json), [rubric](../assets/criteria.json)
and [recording](../assets/recorded.json). The ranker verifies the snapshot
digest, session, watchlist uniqueness, price path and availability of the
fields it uses. The digest detects accidental changes. It cannot authenticate
a feed or verify that the supplied history is complete.

By default the cohort is the entire watchlist. For a smaller cohort pass
`--shortlist candidates.json`. Here is a template for the bundled snapshot.

```json
{
  "snapshot_id": "ce0d2b522165edea2f4deccf67ed08e5819672e5b7661177880cad3f2089274e",
  "candidates": [
    {"symbol":"BOUNCE", "candidate_id":"scan-17", "source_rank":1},
    {"symbol":"BREAK", "candidate_id":"scan-23", "source_rank":2,
     "plan_expires_at":"2025-01-10T14:35:17Z",
     "strategy_exclusions":{"pullback":["screen_failed"]}},
    {"symbol":"STALE", "candidate_id":"scan-38", "source_rank":3,
     "exclusions":["liquidity_floor"]}
  ]
}
```

Use a unique ID and symbol per candidate. Ranks are positive integers.
Global exclusions apply to all four setups. An optional candidate expiry
also applies to the entire row. Provide dates in UTC with seconds, optional
six-digit microseconds and a trailing Z. A strategy exclusion changes the
question set, so it needs a matching recording. The 30-candidate benchmark
below writes a complete example with matching inputs.

## Gating and ranking

1. Read only completed bars from the same session received by the cutoff.
   Require an `ok` row and at least three completed closes. Recheck the age
   of the latest minute. A missing or inconsistent row remains in place.
2. Evaluate the following requirements separately before dispatch. Missing
   optional quote or trade data stays null. The `evidence` map pairs local
   observations with their feature names. These codes describe the state.
   They do not explain the model's internal reasoning.

| Strategy | Additional requirements | Example review threshold |
|---|---|---:|
| vcp | A pre-open pivot, completed five-minute close and latest completed minute both above pivot, RVOL, no supplied stop touch or current cap breach | 70 |
| rebound | Session VWAP estimate | 65 |
| momentum | Time-of-day relative volume | 70 |
| pullback | Session VWAP estimate | 65 |

3. A symbol with at least one passing strategy gets one request containing
   the permitted numeric state and two typed questions per eligible setup.
   See [provider details](jev.md). The optional plan in this input is context
   for VCP. Preserve the original complete plan and independent confirmation
   checks in `vcp-intraday-entry`, including its own five-minute volume history.
4. Select only valid `now` answers meeting the strategy's `minimum_fit`.
   For each strategy sort descending by fit, then ascending by original rank,
   then by registration order. Confidence is reported independently. There
   is no cross-strategy sort. Leave unused slots empty.
5. Edit `instructions` and `minimum_fit` in a local copy of the rubric,
   increment its version and supply it with `--rubric`. A fingerprint of the
   entire rubric binds all answers, even when a threshold alone changes.

## Timing and failure handling

- A live `observation` uses UTC wall time. A future cutoff is rejected.
  For replay or simulation use snapshot time plus the dispatch duration.
  Replaying a recording of an observation always yields mode `replay`.
- `received_at` is the latest receipt shown by the included bar, trade and
  quote fields. The builder retains summaries, so this timestamp cannot
  describe every constituent print. Keep the source tape when auditing.
- `decision_at` includes queue time for online requests. No answer may be
  used at or beyond `expires_at`. Use the earliest of the TTL from cutoff
  (default 60 seconds), session close, bar and included flow freshness limits,
  and optional plan expiry. Recheck when the whole batch is ready. A consumer
  must recheck the clock again before displaying a current result.
- `excluded` means a prerequisite failed. `abstained` means insufficient
  evidence. `partial` identifies a missing member of a question pair.
  `malformed` includes wrong bindings and invalid responses. `expired`
  suppresses a previously answered cell. `missing_record` is an offline gap.
  `late`, `timeout`, `failed`, `unavailable`, `rate_limited`,
  `request_budget` and `token_budget` retain failed or skipped work.
  Never substitute a previous decision for an unavailable one.

## Replay and limits

From the skill directory, reproduce the 30-to-5 comparison without any key.

```bash
python3 scripts/benchmark_ranker.py --size 30 --save-dir trial
python3 scripts/rank_opportunities.py --snapshot trial/snapshot.json \
  --shortlist trial/shortlist.json --recorded trial/recorded.json \
  --deadline-s 1 --output rerun.json --history cycles.jsonl
```

`--size` also supports 100, 200 and 500. Those fixtures use a full watchlist
and inject six types of failure. Their hypothetical responses and latencies
are scripted to test routing and ties. Fixture generation and disk I/O are
outside `local_compute_ms`. Compare parsed results with `trial/ranking.json`.
`--output` and `--save-dir` require new destinations. Use a dedicated local
JSONL path with one writer for history.

Each recording carries schema, model and template versions, the snapshot
and rubric fingerprints, and `records` keyed by symbol. Each record contains
the job's binding (a SHA-256 digest prefixed by `sha256:`), status, recorded latency in milliseconds and, for success,
the provider-shaped response. To prepare a custom recording, call
`rank_engine.prepare` with a verified snapshot, shortlist or None, rubric,
cutoff, decision time and TTL. Use only the exact corresponding request's
response and binding. For synthetic examples see `benchmark_ranker.workload`.
The ranker exports decisions, without storing raw network responses.
An offline retry repeats the same stored reply. Recorded latency is independent
per symbol and excludes any simulated worker queue.

| CLI option | Default | Limit |
|---|---:|---|
| `--top-k` | 5 | Per strategy |
| `--workers` | 8 | Concurrent sends, up to 64 |
| `--max-calls` | 500 | Attempts including retries |
| `--max-tokens` | 2000000 | Estimated input tokens including retries |
| `--retries` | 0 | Up to five for timeout, rate limit and transient unavailability |
| `--timeout-s` | 3 | Seconds per send |
| `--deadline-s` | 30 | Seconds for dispatch, including retries and queueing |
| `--ttl` | 60 | Seconds of validity from the cutoff, capped at one day |
| `--rate` | 0.042 | Illustrative USD per million input tokens |

A blocked connection may finish after the dispatch deadline. Its answer cannot
update the returned cycle. Its attempt still counts toward the estimated cost.
Set limits to suit your own account and data freshness needs. The dispatcher
bounds concurrent work and total attempts. The provider may separately throttle
requests per second.

## Outputs

The JSON object includes run, watchlist, source, market session, snapshot,
rubric, feature projection, prompt template and model identifiers. It retains
`as_of`, `published_at`, `adapter`, `mode`, `source_mode`, limits and TTL.
The matrix is in watchlist order and then vcp, rebound, momentum, pullback order.

- `matrix` retains each candidate ID, original rank, data status, strategy,
  eligibility, outcome, failure reasons, evidence, required missing inputs,
  times, fit, confidence, timing, final rank and selection flag.
- `rankings` gives each strategy's eligible `source_top_k`, revised `top_k`,
  `promoted`, `displaced`, threshold and qualified count. Displacement can
  result from an unavailable answer. Inspect the individual cells.
- `coverage` counts all cells, those with an attempted request and those with
  a usable rating. Counts include all unavailable statuses.
- `usage` includes attempt counts, estimated inputs and cost, available
  reported usage, and per-symbol request bindings and dispatch durations.
  Provider totals may be incomplete when a call failed or timed out.
  `dispatch_ms` is the largest recorded or observed request latency.
- Exit 0 means a cycle was built, including any unusable cells. Exit 2
  indicates invalid input, missing configuration or a file error.
