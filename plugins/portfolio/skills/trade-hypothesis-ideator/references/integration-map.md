# Integrating a research design

Keep the standalone JSON when handing work to a backtest implementer. An
evidence card's priority answers which idea to investigate. Its specification
check answers whether the declared research inputs pass the checker. Neither
authorizes trading.

## Worked example

The [synthetic example](../examples/blueprint.json) uses T02's monthly trend
gate and V01's weekly sizing. At a coincident Friday month-end, update the gate
first. A closed gate takes precedence over resizing. Compute one order using
the completed close, then apply the fill constraints at the next open.

For the fixture's 1991-05-31 close, 106.50 exceeds the inclusive ten-month
average of 105.455. Estimated annual volatility is about 0.152675. The
target fraction is about 0.785983. Starting with USD 100,000, the rule
requests 738 shares for the 1991-06-03 open. These numbers illustrate order
arithmetic on invented data. Results remain null.

## Optional link in Pass 2

1. Save the final blueprint. Run `toolkit.py validate` with the composer
   profile and copy the returned `specification_sha256`.
2. Add `blueprint_ref` to the corresponding object in the raw hypotheses
   array. Use exactly three fields.

| Field | Value |
|---|---|
| hypothesis_id | The card ID. If the blueprint includes this field, it must agree. |
| path | Relative POSIX path, for example `designs/trend.json`. |
| specification_sha256 | 64 lowercase hex digits covering the file bytes. |

3. Run Pass 2. The reference root defaults to the directory of
   `--hypotheses`. Set `--blueprint-dir` to override it. Keep blueprints
   separate from report outputs. Absolute paths, traversal and links escaping
   the root are rejected.
4. Inspect `blueprint_check` in the output bundle and the Markdown report.
   Pass 2 recomputes the hash and composer check. A missing file blocks
   readiness even if Pass 2 completes. A changed file or ID mismatch is
   invalid and gives a nonzero exit. Malformed input can fail before any report
   is written. Keep the original file with the reports.

## Edge Phase I

The existing exporter recognizes `pivot_breakout` and `gap_up_continuation`
and can infer defaults from card text. Edge Phase I uses `full_sample`.
This cannot preserve arbitrary exit rules, sizing, ETF allocation or distinct
evaluation windows. For any linked card, `execution_support` is
`unsupported` for this exporter, regardless of title, language, priority or
readiness. Requesting `--export-strategies` then fails for the whole batch.
No new YAML or export manifest is written. Older files in a reused directory
may still exist. Use a fresh output directory for each run.

Any future adapter must compare the actual rules, data, fills and validation
plan with the target contract and demonstrate equivalent behavior on fixtures.
Retain the blueprint and report any unsupported fields.
