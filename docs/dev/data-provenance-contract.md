# Common Trading Data Contract — `data_provenance`

> Schema version: **1.0**
> Source: GitHub issue #297 (2026-08 external review, score 86/100).
> Validator: [scripts/validate_provenance.py](https://github.com/tradermonty/claude-trading-skills/blob/main/scripts/validate_provenance.py)

## Purpose

Evaluation completeness has a separate versioned
[`evaluation_coverage` contract](evaluation-coverage-contract.md). Provenance
describes source semantics; coverage distinguishes a measured negative result
from an inability to evaluate the declared universe.

Eighteen skills require the FMP API, and endpoint-drift checks already exist for
API *clients*. But there is no shared standard for the **meaning and
time-consistency of the data the consumers actually read**. This contract is the
shared, versioned answer. It forces every data-fetching, screening, and
backtesting skill to state the semantics of the data it returns so that a
downstream consumer can reason about restated financials, non-point-in-time
values, missing delisted tickers, earnings-timestamp error, split/dividend
adjustment, and free-vs-paid tier differences.

## Contract

Every data-fetching, screening, and backtesting skill **must** include a
`data_provenance` object in its JSON/YAML output. The block is required, not
optional, and its shape is versioned.

```yaml
data_provenance:
  # Contract version. Must match the current schema (1.0).
  schema_version: "1.0"

  # Where the data was fetched from. For FMP this is commonly "fmp".
  provider: fmp

  # The specific endpoint or dataset that produced the rows.
  endpoint: historical-price-eod

  # When the fetch actually occurred (ISO-8601 UTC timestamp).
  retrieved_at: "2026-08-01T14:30:00Z"

  # The date the data points describe (the "as of" business date). A date
  # (YYYY-MM-DD) or a timestamp.
  as_of: "2026-07-31"

  # IANA timezone the data is reported in.
  timezone: America/New_York

  # Whether the data has been adjusted for splits and dividends.
  adjusted: true

  # Whether the data is point-in-time (no look-ahead into future revisions).
  point_in_time: true

  # Whether the universe includes securities that were subsequently delisted.
  # Unknown must be stated honestly as false, not omitted.
  survivorship_free: false

  # Whether corporate actions have been handled for the returned rows.
  corporate_actions_handled: true
```

### Required fields

| Field | Type | Meaning |
|-------|------|---------|
| `schema_version` | string | Contract version this block follows. Must match the current version. |
| `provider` | non-empty string | Data provider (e.g. `fmp`, `finviz`, `trader-monty`). |
| `endpoint` | non-empty string | Endpoint or dataset that produced the rows. |
| `retrieved_at` | ISO-8601 UTC timestamp (timezone-aware) | When the fetch occurred. |
| `as_of` | ISO-8601 date (or timestamp) | The business date the data describes. |
| `timezone` | valid IANA string | Reporting timezone. |
| `adjusted` | boolean | Adjusted for splits and dividends. |
| `point_in_time` | boolean | No look-ahead into future revisions. |
| `survivorship_free` | boolean | Includes delisted securities. |
| `corporate_actions_handled` | boolean | Corporate actions handled. |

### Rules

1. **Required.** Every applicable skill must emit the block. It is not optional.
2. **State unknown honestly.** If a value is unknown, write `false` (or the
   conservative value) rather than omitting the field. Omitting a required field
   is a validation error.
3. **Versioned.** `schema_version` identifies the schema. The validator rejects a
   mismatched version so a consumer can detect a contract change.
4. **Extensible.** Unknown extra fields are permitted so the contract can evolve
   without breaking older outputs; only the required set is enforced.

## Validation

Use the shared validator in skill tests and in workflow E2E replay handoffs.
The replay declaration below supports incremental producer adoption.

The CLI accepts a standalone provenance block or a whole report. If the
top-level object contains `data_provenance`, that value is validated, including
when it is null, empty or otherwise invalid; other report fields are ignored.
Otherwise, the document itself is validated as a block. Reports without a block
still fail when the required provenance fields are missing. Only the top-level
key is recognized; nested objects are not searched recursively.

```bash
# On a JSON report
python3 scripts/validate_provenance.py --file reports/some_report.json

# On a YAML report
python3 scripts/validate_provenance.py --file reports/some_report.yaml

# From stdin (JSON or YAML, standalone block or report)
cat report.json | python3 scripts/validate_provenance.py --stdin
```

- Exit code `0` — valid block.
- Exit code `1` — invalid block (each error printed to stdout).
- Exit code `2` — I/O or parse error.

Python API (pass the block directly):

```python
import sys
sys.path.insert(0, "scripts")
from validate_provenance import validate_provenance, SCHEMA_VERSION

errors = validate_provenance(report["data_provenance"])
assert errors == [], errors  # empty => valid
```

## Point-in-time research panels

Provenance states what a skill's output means. A research panel, meaning a
dated roster plus daily observations used for equity edge research, needs a
stronger offline contract: historical membership and industry, stable security
IDs, delistings with terminal outcomes, and corporate-action treatment. The
versioned `research_panel` input and the `research_panel_check` report are
defined in
[`skills/data-quality-checker/references/research-panel-contract.md`](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/data-quality-checker/references/research-panel-contract.md)
and enforced by `skills/data-quality-checker/scripts/check_research_panel.py`
(issue #1026). The checker is structural only: it blocks incomplete inputs with
`INSUFFICIENT_DATA`, never infers "no edge", and records that provider
verification was not performed.

## Scope and rollout

Implementation is incremental (see issue #297 acceptance criteria):

- **Done here:** provenance schema documented and versioned (this file).
- **Done here:** the shared validator + its tests.
- **Done here:** replay validation of present canonical provenance blocks,
  with optional declarations that require the block at every handoff.
- The 20 FMP-required skills in `skills-index.yaml` emit a block in CLI JSON reports. COT has a dedicated contract. The other 19 use the vendored `_report_provenance.py` from `scripts/generate_fmp_client.py`. Internal caches, state files and provider responses are outside the report contract.
- Replay requires provenance on the existing market breadth, uptrend and COT handoffs, plus the four swing screens, earnings analysis and PEAD, and the Stockbee 20% study reports. Swing fixtures must agree with the replay date and cannot use later retrievals.

### Interpreting report metadata

`decoded_fmp_responses` describes the endpoint families decoded during one CLI invocation. The UTC retrieval timestamp records the last decode. A response can be empty or contain an error. Consult coverage flags and exit status. The block does not certify other feeds, cross-sectional completeness or every row's publication time. Query parameters and symbol suffixes are excluded.

`local_report_input_only` means no decoded FMP response was observed. The time records when the writer read its local report input. It cannot establish when upstream data was collected. Replay fixes this local clock to the fixture timestamp. Never use this scope as proof of a live fetch.

`as_of_basis` identifies the cutoff field. When unavailable, `retrieval_day` is the New York calendar day of retrieval and supplies no evidence of a completed market session. False flags mean unverified or unsupported. A historical cutoff does not establish point-in-time availability.

Stockbee backfills use the requested end date. A scan without an explicit cutoff
uses the latest input bar across all scanned symbols, even when no events
qualify. The cutoff includes all observations used. It does not imply every
symbol is equally current. Individual event dates and the retrieval timestamp
remain independent.

Standalone reports prefer the IANA database for New York retrieval dates.
If unavailable, they use the US daylight saving rules in effect since 2007
for the current retrieval clock only. Historical observations and exchange
sessions do not use this fallback. Replay needs IANA timezone data. It validates
the original local block before substituting the fixture clock and derives
`retrieval_day` in the declared timezone. Other cutoffs stay unchanged.

The economic calendar and institutional flow CLIs put the former JSON array under `results`. The earnings calendar keeps the existing JSON array by default for downstream consumers. Use `--with-provenance` for the full earnings report with `results` and `data_provenance`. Its Markdown reader accepts either form.


## Workflow replay handoff gate

A producer step can require provenance for its canonical artifacts in the
replay spec (`examples/workflows/<workflow>/replay.yaml`):

```yaml
steps:
  - step: 1
    executor: fixture_producer
    executor_mode: manual_contract
    gate_policy: continue
    required_provenance: [holdings_snapshot]
    output_files:
      holdings_snapshot:
        canonical: 01_holdings_snapshot.json
```

This is a declaration example, not an enabled bundled workflow. Each declared
ID must be produced by that step and have a canonical `.json`, `.yaml`, or
`.yml` file containing a top-level object with `data_provenance`. Unknown IDs,
duplicate declarations, missing canonical roles and other file types fail spec
validation before execution. Each ID may be declared only once across the entire
replay spec, including optional steps that the selected variant does not execute.
Cross-step duplicates report the artifact ID and both declaring step numbers,
even when their canonical output paths differ. This declaration check adds no
restriction to ordinary workflow `produces` entries; existing runtime artifact
integrity checks still apply. Producer declarations follow the artifact into
consumers and final validation, independent of mutable runtime bundles.

`scripts/workflow_replay.py` calls the shared validator before completing the
producer, immediately before a consuming executor runs, and before publication
(including a halted replay). Missing or invalid mandatory provenance stops the
replay; a missing canonical role also fails even when companion files remain.
Errors identify the artifact and step boundary. Existing published output is
preserved on failure. Optional producers skipped in the selected variant do not
require an artifact that was never produced.

All canonical JSON/YAML objects that already contain `data_provenance` are
validated even without a declaration. Undeclared objects without the block and
valid non-object legacy payloads remain compatible. Companion Markdown, JSONL,
CSV, nested objects and separate audit `provenance` blocks are outside this
specific gate. Unsupported formats cannot be opted in. JSON/YAML parse failures
are replay errors. Fields are checked for schema compatibility; the validator
does not independently verify a provider claim or temporal relationships.
Keep unknown quality flags `false`, and quote YAML date/timestamp values as
strings as required by the common contract. Do not add fictional metadata to
real skill outputs merely to satisfy the gate.

## Adopted workflow: market-regime-daily

Breadth and uptrend producers emit schema 1.0 provenance for their primary
CSV timeseries. Give both the same unique `--run-id`; unspecified IDs are unique
per invocation. The business date comes from the data, retrieval from the actual
UTC fetch clock. Unknown adjustment/PIT/survivorship/corporate-action flags are
false. Auxiliary summaries have unverified dates and are explicitly outside the
primary-timeseries freshness guarantee.

For example, run both producers into separate directories for this run:

```bash
mkdir -p reports/daily-20261017-unique/breadth reports/daily-20261017-unique/uptrend
python3 skills/market-breadth-analyzer/scripts/market_breadth_analyzer.py \
  --run-id daily-20261017-unique --output-dir reports/daily-20261017-unique/breadth
python3 skills/uptrend-analyzer/scripts/uptrend_analyzer.py \
  --run-id daily-20261017-unique --output-dir reports/daily-20261017-unique/uptrend
```

Pass the exact JSON paths printed by these two invocations to Exposure Coach.
Replace the example paths and evaluation timestamp below with this run's values:

```bash
python3 skills/exposure-coach/scripts/calculate_exposure.py \
  --breadth reports/daily-20261017-unique/breadth/market_breadth_2026-10-17_125800.json \
  --uptrend reports/daily-20261017-unique/uptrend/uptrend_analysis_2026-10-17_125900.json \
  --require-provenance --run-id daily-20261017-unique \
  --as-of 2026-10-17T13:00:00Z --max-age-days 3 \
  --output-dir reports/daily-20261017-unique/exposure
```

Strict mode rejects missing or incompatible required provenance, wrong run IDs,
future dates/retrievals and stale primary data before creating report output.
`--as-of` is the aware evaluation instant; it never rewrites source dates.
Three calendar days is the default policy, not an exchange holiday calendar.
Date-only data is interpreted using its declared timezone; timestamp data uses
its actual instant. Accepted input lineage and unverified boundaries accompany
the strict decision. Legacy mode remains available for other integrations.
Same-run IDs are caller-provided consistency checks, not signed authenticity or
point-in-time guarantees. Optional top-risk and other inputs remain outside this
strict gate; this slice does not claim full workflow provenance coverage.

The canonical replay exercises native scorers/report writers and the strict
Exposure Coach CLI with **fictional component fixtures**. Its blocks identify
fixture sources, fixed retrieval and fixture as-of dates; they do not claim a
live fetch. Separate mocked-fetch main tests verify actual producer adoption.
The existing publication transaction preserves previously published output on
provenance failure. No live trading or API operation is needed for these checks.

## Adopted producer and replay boundary: COT crowding

The COT screener now emits the common block in its JSON output. UTC retrieval
completion is independent of a historical request cutoff; the oldest analyzed
market date bounds the reported vintage, with each market date retained.
Quality flags remain false because the provider's PIT, adjustment and universe
properties have not been established. All-skipped output explicitly identifies
its as-of date as a request cutoff with no analyzed observations. Invalid dates
in analyzed rows fail before JSON output is replaced. See the skill's
[output contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/cot-contrarian-detector/references/output-contract.md).

Shapiro's replay requires provenance on `cot_crowding_report` at every existing
handoff/publication boundary. Its input metadata identifies an approved
fictional fixture, and both replay variants retain manual-contract evidence for
the crowding step. This is not a live API acceptance test or a new strict
provenance gate in native downstream consumers. Existing detector vintage
checks remain distinct from the common schema's shape validation. This slice
advances #297; the other FMP producers and workflows remain follow-up work.
