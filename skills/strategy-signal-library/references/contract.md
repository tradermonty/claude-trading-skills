# Daily study and signal panel v1

The [fictional study](../assets/example/study.json) is a complete runnable input. It projects the features of a `strategy-blueprint/v1` design onto a daily grid. The library validates the executable subset only. Keep the full economic hypothesis and its validation plan in trade-hypothesis-ideator.

## Study

Supply one UTF-8 JSON object up to 2 MiB. Repeated keys and non-finite numbers fail validation. All four top-level keys are required.

| Key | Meaning |
|---|---|
| `schema_version` | `signal-study/v1` |
| `blueprint` | The daily feature and clock projection below |
| `panel` | [File pins, session grid, OHLCV, basis, vintage, scope and historical membership checks](panel-input.md) |
| `conditions` | 1–128 typed comparisons |

Only the documented operators are executed. Inspect the projection against the original research design before use. General blueprint prose such as a formula, order timing narrative or missing-data note never overrides these conventions. If the design needs another clock, an unsupported card, conversions, external inputs or different missing-data behavior, stop and request a supported projection. Never silently substitute an approximation.

### Blueprint projection

- Use `schema_version: strategy-blueprint/v1`. In `selected_cards`, pin each indicator with `id`, version `1.0.0` and a catalog-approved `role`. A reason is optional. Omit custom cards. Use `list` for roles, outputs and versions.
- Supply one `data_contracts` entry with an `id`, `status: available`, `fields` including open, high, low, close and volume, `calendar`, `timezone` and `price_basis`. The contract, clock and panel must agree.
- Set `decision_clock.calendar` and its IANA `timezone`. Set `decision_at` to `session_grid`, `signal_uses_completed_bar` to true, `same_bar_fill` to false, `fill_delay_bars` to 1 and `earliest_fill` to `next_session_open`. The grid supplies each actual decision cutoff. No open price or fill is predicted.
- Provide 1–64 `features`. Every feature names its own `id`, selected `card_id` and `role`, `data_ids` containing only the source ID, `lookback_bars` from 1 to 1,000 (at least 2 for RV), `lag_bars` from 0 to 1,000, `output_unit`, `numeric_scale` and `parameters`. Feature fields `formula`, `available_at` and `missing_policy` are optional notes. An explicit `output` is required when the unit is ambiguous, as with `prior_high` versus `prior_low`.
- Use `parameters.bar: session`. RSI also requires `burn_in_bars` from 0 to 1,000. RV requires `ddof: 1` and `annualization_observations` from 1 to 366, even for a per-bar output. Specify the conversion convention in advance. All windows and counts are integers. See [indicator definitions](indicators.md).
- Use distinct source, feature and condition IDs. Use 1–64 ASCII letters, digits, underscores, periods or hyphens, starting with a letter or digit. The name `close` is reserved for the current completed close.

### Comparisons

```json
[
  {"id":"breakout","left":"close","operator":"gt","right":"upper"},
  {"id":"volume_gte","left":"relative_volume","operator":"gte","right":{"value":2,"unit":"ratio","numeric_scale":"raw"}}
]
```

A left operand is a feature ID or `close`. A right operand is another such name or a finite typed threshold with absolute value at most 1e100. Both unit and numeric scale must match exactly. Use fractions for fractional returns. The reference graph is acyclic by construction because features read only the data source and predicates read only features or literal thresholds. The optional `operator_version` must be `1.0.0`.

| Operator | TRUE when |
|---|---|
| `gt`, `gte`, `lt`, `lte`, `eq`, `ne` | Left is respectively >, ≥, <, ≤, =, ≠ right, using the unrounded computed values |
| `cross_above` | Previous left ≤ previous right and current left > current right |
| `cross_below` | Previous left ≥ previous right and current left < current right |

A crossing uses the immediately preceding scheduled decision, with both previous operands frozen at that cutoff. A membership gap prevents a crossing across the gap. A missing operand on either side makes the result unknown. Numeric comparisons use binary floating point. Inspect unrounded operands for close calls.

### Limits

At most one million instrument-session-condition combinations, 500,000 session-feature combinations per instrument including `close`, and 100 million aggregate window positions across instruments and sessions (one per RSI or raw close). These limits apply before filtering membership. For a longer study, preserve all required history including the full Wilder seed when making a smaller extract.

## Output and handoff

`evaluate` requires a new directory. It writes three UTF-8 files and prints coverage. Exit 0 means the requested operation succeeded. Exit 2 means invalid arguments or inputs and exit 1 means an I/O failure. A panel consisting entirely of unknowns is a valid measurement with no usable observations.

| File | Protocol |
|---|---|
| `signal-catalog.json` | `signal-catalog/v1`. Clock and basis, compiled features keyed by ID including raw `close`, and comparisons with versions, operands and reusable `rule_id` values. |
| `signals.jsonl` | `signal-panel/v1`, declared in both catalog and coverage. One row per eligible instrument, decision and signal, ordered by instrument ID, scheduled session and signal ID. No non-member row. |
| `coverage.json` | `signal-coverage/v1`. Scope, calendar, source revision, price basis, provider limitations, eligible count, row count, per-signal states, unknown reasons and independent data, catalog and panel digests. |

Key rows by `instrument_id`, `decision_at` and `signal_id`. Each carries `session`, `rule_id`, `operator`, left `value`, right `threshold`, shared `unit` and `numeric_scale`. `source_window` gives the outer bounds of the available or required windows, including any prior comparison. It is null when none has bounds. `latest_input_available_at` is the latest recorded publication among those windows, or null when absent. A late publication is audit metadata only. Its value remains unavailable. A crossing includes the prior decision and operands when eligible.

`state` is `TRUE`, `FALSE` or `UNKNOWN`. The reason is `OK` for known states. Otherwise report the first missing operand in current-left, current-right, previous-left, previous-right order using the [indicator reason codes](indicators.md). `NO_PREVIOUS` means the current operands exist but there is no eligible preceding comparison. A known operand can remain visible when the other is null. `explain` emits `signal-explanation/v1` with each relevant source session, available values and the fixed or measured threshold. It omits prices and volume for late inputs.

### Reusing the panel

Use SHA-256 of UTF-8 JSON with sorted keys, escaped non-ASCII and compact separators, without a final newline, for internal identities. Each `parameter_id` covers the compiled feature except its local name and the ID itself. Each `rule_id` binds the normalized decision clock, price basis, left parameter ID, operator and version, and right parameter ID or typed numeric threshold. The source revision, actual timestamps, observations and membership belong to `data_sha256`. Moving unchanged files leaves all IDs intact.

Before any search, pin the permitted rules and data digest. Verify `catalog_sha256` and `panel_sha256` over the exact file bytes including final newlines, check row keys and rule IDs, and reconcile the counts against eligibility. Keep unknown states out of true and false counts. Treat unverified history as a limitation and retain warnings. A rule ID alone cannot identify the data, certify timestamps or demonstrate trading value.
