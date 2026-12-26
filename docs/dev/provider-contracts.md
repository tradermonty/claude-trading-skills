# Provider response contracts

Tracking: [Issue #332](https://github.com/tradermonty/claude-trading-skills/issues/332).

## Purpose

The [#328](https://github.com/tradermonty/claude-trading-skills/issues/328) failure
class is: the provider (Financial Modeling Prep, "FMP") returns HTTP 200 with a
response body that silently renamed, dropped, or nulled a field a consumer reads —
`marketCap` → `mktCap`, `exchangeShortName` instead of `exchange` — and nothing in CI
catches it. A downstream screener or analyzer just goes quietly empty. `pytest`
against a hand-written fixture doesn't help, because nobody notices the fixture
itself has drifted from what the provider actually returns.

This slice adds a **recorded, versioned response contract** per FMP endpoint: real
(sanitized) field names, types, and nullability, checked against both a fixture (in
CI, offline) and a live probe (weekly canary). It intentionally does **not** try to
lint arbitrary FMP responses generically — a single endpoint like
`/stable/company-screener` still returns `exchangeShortName` while `/stable/profile`
renamed the same concept to `exchange` (verified live 2026-09-05), so a repo-wide
static rule for legacy field names is not viable. Contracts are per endpoint.

## File layout

```
config/provider-contracts/
  fmp/
    company-screener.v2.json
    sp500-constituent.v1.json
    profile.v2.json
    quote.v2.json
    historical-price-eod-full.v2.json
    historical-price-eod-dividend-adjusted.v2.json
    historical-price-eod-light.v1.json
    earnings-calendar.v2.json
    income-statement.v2.json
    ratios.v2.json
    economic-calendar.v2.json
    aftermarket-quote.v1.json
    commitment-of-traders-report.v1.json
  trader-monty/
    market-breadth-data.v1.json
    market-breadth-summary.v1.json
    uptrend-ratio-timeseries.v1.json
    uptrend-sector-summary.v1.json
```

Location follows `config/ci-test-policy.yaml`'s convention: data lives under
`config/`, the code that reads it lives under `scripts/` — see
`scripts/provider_contracts.py` (loader/validator, stdlib-only at import time) and
`scripts/check_provider_contracts.py` (the `check` / `canary` CLI).

## FMP required numeric finiteness (Issue #332)

All numeric-only required fields across the FMP contracts
explicitly declare `finite: true`. This rejects NaN, positive/negative infinity,
and integers outside finite float range with fatal
`non_finite_required_field:<field>`, even when HTTP status is 200. A valid JSON
number such as `1e400` can decode to infinity, so successful JSON decoding alone
is insufficient. The canary still completes its remaining probes and records the
fatal field reason without copying raw response values into the report.

The nine contracts whose policy tightened are now `.v2.json` with
`contract_version: 2`; the already-protected light EOD and nonnumeric SP500
contracts remain v1. `schema_version` stays 1. There is one active file per
endpoint; prior versions remain in Git history. Endpoint identifiers, queries,
ownership, recorded fixtures and their capture dates are unchanged. Historical
implementation plans may mention the original v1 filenames; operational readers
should use `load_contracts()[endpoint]` rather than pinning a filename.

The generic validator remains opt-in for other/custom contracts. This policy
adds no positivity, financial-range or coercion rule: declared nullable values,
valid zero/negative finite numbers, existing type checks and all-null policies
keep their existing behavior. It is offline contract enforcement, not new live
provider verification or a guarantee that a value is suitable for a signal.

## Public CSV contracts (trader-monty)

The four `trader-monty` contracts cover keyless public CSVs. They feed
`market-breadth-analyzer` and `uptrend-analyzer`, two of the three required skills of
the `market-regime-daily` workflow. Because no API key is involved, their live canary
actually runs in CI. The schema above is extended additively; FMP contracts are
unchanged and default to `format: "json"`.

| Key | Applies to | Meaning |
|---|---|---|
| `format` | all | `"json"` (default) or `"csv"`. Any other value fails `check`. |
| `url` | csv only | Required for csv, forbidden for json. `https` only, host in `{tradermonty.github.io, raw.githubusercontent.com}`, no port, credentials, query string or fragment. `path` must equal the URL path and `query` must be empty. |
| `max_bytes` | csv only | Positive integer cap on the decompressed body, default 2 MiB. The timeseries sets 16 MiB because the file is 2.81 MB today and grows about 14 KB per trading day. |
| `required_values` | all | `{column: [values]}`. Each value must appear in at least one row, otherwise the fatal `missing_required_value:<column>=<value>`. Used for the `worksheet == "all"` row and the two summary metrics the breadth analyzer reads. |

`parse_csv_rows(text)` returns `(rows, parse_anomalies)` using the stdlib `csv` module:

- A UTF-8 BOM is stripped and the first CSV record is the header. Header names
  retain their exact spelling and case; they are not stripped or case-folded.
  An empty/whitespace-only name reports fatal `blank_header`; an exact duplicate
  name reports fatal `duplicate_header`. Invalid headers return no rows rather
  than allowing `DictReader` to silently overwrite columns. These fixed codes
  never include provider header/cell contents. An otherwise valid header with no
  rows still follows the existing `empty_response` rule.
- CSV parsing uses the standard library's strict quoting checks. Unclosed quoted
  fields and other syntax errors recognized by that parser raise `csv.Error`.
  NUL input is explicitly rejected on all supported Python versions, including
  in headers, so it cannot collide with the internal extra-cell marker. The
  fetch wrapper reports fatal `parse_error` and discards the entire response,
  including any valid rows before the error. It continues the remaining probes.
- An empty cell becomes `None`.
- `true` / `false` in any case becomes `bool`.
- An integer literal becomes `int`; a decimal or exponent literal becomes `float`.
  If integer conversion is rejected (for example, by Python's integer digit
  safety limit), parsing raises a fixed-message `csv.Error`. The fetch wrapper
  reports fatal `parse_error`, discards the whole response including valid prefix
  rows, and continues the remaining probes. No cell contents or underlying
  conversion exception are emitted, and the interpreter's limit is unchanged.
- Everything else stays `str`, including dates, `nan` and `inf`. A numeric column holding
  `nan` therefore reports `wrong_type:<col>:str`. This is intentional, because the breadth
  consumer rejects non-finite numbers, and the live files contain none.
- A short row maps missing cells to `None`. A row with extra cells yields one fatal
  `extra_cells` anomaly and keeps only the header keys.
- A header-only body returns `[]`, which gives `empty_response` when `min_rows >= 1`.

Fixtures are stored as already-coerced JSON rows, so a fixture and a live body go through
the same coercion. Declared types follow what the consumers accept: float-parsed columns
declare `["float", "int"]`, `["int"]` is used only for `Breadth_200MA_Trend`, which the
consumer parses with `int()`, and the timeseries `count` / `total` declare `["int", "float"]`
because the uptrend consumer's `_safe_int` is `int(float(v))` and so tolerates `840.0`. Bool
columns declare `["bool"]` (only `true`/`false` in any case) and are deliberately **stricter**
than any single consumer. market-breadth-analyzer's `_parse_bool` and market-top-detector's
(`breadth_csv_client.py`) also accept `1`/`0`/`yes`/`no` and reject anything else. A provider
switch to another spelling is a change nobody recorded, so the canary reports it as fatal
`wrong_type:<col>:str` / `:int`. The summary `Value` column declares
`["int", "float", "str"]` because it mixes numbers and dates.

`market-breadth-data` records `SP500_Price`, `Breadth_200MA`, `Breadth_8MA` and `Trend` as
`legacy_aliases`. They are **consumer-tolerated alternates** read by breadth-chart-analyst
(`fetch_breadth_csv.py`), not provider history. A provider rename to one of them is still
fatal (`canonical_absent_legacy_present`) because market-breadth-analyzer and
market-top-detector would break.

### Canary fetch for CSV contracts

One GET per contract with no credentials, `allow_redirects=False`, a 30 s timeout and
`stream=True`. The body is read up to `max_bytes + 1` decompressed bytes and decoded as
`utf-8-sig`. Fetch-level fatal codes:

| Code | When |
|---|---|
| `http_status:<code>` | non-200 response, including a 3xx (redirects are never followed). Validation is skipped, so this is the only code. |
| `transport_error` | the request failed. The redacted message goes to stderr only. It replaces `http_status:-1` for CSV. |
| `body_too_large:<max_bytes>` | the body exceeded the cap. |
| `decode_error` | the body is not valid UTF-8. |
| `parse_error` | invalid quoting, a NUL byte, or a field over the CSV size limit. All partial rows are discarded. Only that contract fails; the other contracts are still reported. |
| `blank_header` | a header name is empty or whitespace-only. No rows are accepted. |
| `duplicate_header` | an exact header name appears more than once. No rows are accepted. |
| `extra_cells` | a row had more cells than the header. |

### Deduplicated anomalies and `count`

`validate_rows` still emits one anomaly per row. The canary and summary use
`RowValidation.summarized()`, which returns the unique `(code, severity)` pairs in
first-seen order with a `count`. A 30k-row timeseries with one renamed column therefore
reports one entry with `count: 30000`. `count` is additive and also appears in FMP reports.
Summary table cells render `code ×count` when the count is above 1.

## Contract schema

```json
{
  "schema_version": 1,
  "provider": "fmp",
  "endpoint": "profile",
  "path": "/stable/profile",
  "query": {"symbol": "AAPL"},
  "contract_version": 2,
  "recorded_on": "2026-09-05",
  "recording": "live /stable response; description/website/image/... removed",
  "owners": ["earnings-trade-analyzer", "pead-screener", "..."],
  "tier_notes": "served on free tier; comma-batched symbol returns []",
  "required_fields": {
    "symbol": {"types": ["str"], "nullable": false},
    "marketCap": {"types": ["int", "float"], "nullable": true, "reject_all_null": true, "finite": true},
    "exchange": {"types": ["str"], "nullable": false}
  },
  "optional_fields": ["beta", "lastDividend", "..."],
  "legacy_aliases": {
    "mktCap": {"canonical": "marketCap"},
    "exchangeShortName": {"canonical": "exchange"}
  },
  "known_gaps": [],
  "non_empty": {"min_rows": 1, "reason": "AAPL profile must never be empty"},
  "fixture": [{"...sanitized real rows...": true}]
}
```

Field semantics:

- **`required_fields`** — fields a consumer skill actually reads. Each entry
  declares `types` (JSON-ish type names: `str`, `int`, `float`, `bool`, `list`,
  `dict`) and `nullable` (whether the provider is known to legitimately return
  `null` for this field, e.g. `epsActual` before an earnings report is filed).
  The optional boolean `reject_all_null` (default `false`) additionally rejects
  a non-empty response when every row explicitly has `null` for that field.
  Individual nulls alongside a non-null value still follow `nullable`; missing
  keys and malformed rows retain their existing fatal anomaly codes. Only
  `profile.marketCap` opts in: the AAPL probe should have a populated market cap.
  Earnings fields such as `epsActual` may legitimately be all-null before
  reporting and do not opt in. Non-boolean policy values fail both the offline
  fixture check and canary validation, including on empty responses.
  Two more opt-in boolean policies exist, both default `false`. `finite: true`
  requires numeric-only `types` (`int`/`float`) and rejects NaN, infinity and
  integers outside finite float range. `iso_date: true` requires `types` to be
  exactly `["str"]` and rejects any value that is not a canonical `YYYY-MM-DD`
  calendar date. All numeric-only required FMP fields opt in to `finite`; only
  the light EOD date opts in to `iso_date`. A malformed policy value
  fails the offline fixture check and canary validation, including on empty
  responses.
- **`optional_fields`** — every other field observed live but not read by any
  in-scope consumer. Informational only; not validated.
- **`legacy_aliases`** — a field name the provider used to use (`mktCap`,
  `exchangeShortName`, `lastDiv` on the v3 API) mapped to its current canonical
  name. This is exactly the #328 signature: if a row has the legacy key but not the
  canonical one, the provider silently reverted or the endpoint changed shape.
- **`known_gaps`** — a documented, accepted gap between what the provider *used to*
  return (v3) and what `/stable` returns now, each tied to a follow-up issue number.
  Currently empty across all contracts; only `earnings-calendar` is allowed to
  carry entries here (it previously recorded #352 — the `time` field — until
  `includeReportTimes=true` restored it, see below).
- **`non_empty`** — `min_rows` is the floor below which an empty/`None` response is
  itself an anomaly (`empty_response`), not just a shape mismatch.
- **`fixture`** — real (sanitized) rows recorded live on `recorded_on`. Rules
  enforced by `check`: at least one row; every row satisfies `required_fields`;
  **no row may contain a `legacy_aliases` key** (a fixture records the current
  canonical stable shape, not the legacy one — the rename-regression unit tests
  construct the legacy-shaped row on the fly instead, see
  `scripts/tests/test_provider_contracts.py`).

**Versioning rule:** `contract_version` bumps only on a breaking change (a
required field removed, renamed, or its type narrowed/changed). Adding a new
`optional_fields` entry, widening a type set, or marking a field newly nullable is
non-breaking and does not bump the version. Adding a **new** required field that
consumers start reading (e.g. `time` after #352) is consumer-compatible and does
not bump the version; it tightens the canary only. If the addition needs a new
query parameter, record it in `query` so the canary requests the same shape.

## Anomaly / severity table

Produced by `validate_rows()` in `scripts/provider_contracts.py`:

| Code | Severity | Meaning |
|---|---|---|
| `empty_response` | fatal | `[]` / `None` where `non_empty.min_rows >= 1` |
| `not_a_list` | fatal | the response body itself is not a list |
| `row_not_object` | fatal | a list entry is not a JSON object |
| `missing_required_field:<f>` | fatal | required key absent from a row, and no legacy alias is present either |
| `null_required_field:<f>` | fatal | required key is `null` and `nullable: false` |
| `all_null_required_field:<f>` | fatal | every row explicitly has null for a field with `reject_all_null: true` |
| `invalid_contract_rule:<f>:reject_all_null` | fatal | the opt-in policy value is not a JSON boolean |
| `wrong_type:<f>:<got>` | fatal | required key's value type is outside its declared `types` |
| `non_finite_required_field:<f>` | fatal | a value is NaN, infinity or out of float range for a field with `finite: true` |
| `invalid_contract_rule:<f>:finite` | fatal | the `finite` policy is not a boolean, or its `types` are not numeric-only |
| `invalid_date_format:<f>` | fatal | a value is not a canonical `YYYY-MM-DD` date for a field with `iso_date: true` |
| `invalid_contract_rule:<f>:iso_date` | fatal | the `iso_date` policy is not a boolean, or `types` is not exactly `["str"]` |
| `missing_required_value:<col>=<val>` | fatal | a `required_values` entry (for example `worksheet=all`) appears in no row |
| `canonical_absent_legacy_present:<legacy>-><canonical>` | fatal | **the #328 signature** — the legacy field name showed up instead of the canonical one |
| `legacy_alias_present:<legacy>` | deprecation (non-fatal) | both the legacy and canonical keys are present; informational only |

A contract result is `ok = True` when it has zero fatal anomalies (a
deprecation-only result is still `ok`).

## Economic calendar contract (#332)

`economic-calendar.v2.json` records three unmodified public macro-event rows
from a 2026-10-17 HTTP 200 response (568 rows) for 2026-10-01 through 2026-10-07.
The probe uses the singular `/stable/economic-calendar` endpoint and that known
populated historical window. It joins the existing scheduled canary automatically,
adding one request to its default budget (now nine contracts). Entitlement is not
inferred from a successful recording credential: HTTP 402 remains a failure.

The owning standalone consumer checks every row before reporting or opening an
output file. It requires date/country/event/currency/impact strings and the five
nullable numeric readings (previous/estimate/actual/change/changePercentage).
An absent key is not equivalent to null. All-null readings are allowed; `unit`
and unknown additional fields are preserved. Consumer validation also rejects
blank strings, unparsable `YYYY-MM-DD HH:MM:SS` timestamps, booleans and nonfinite
numeric values. It does not constrain the impact string to High/Medium/Low:
the recording includes the valid string `"None"`.

| CLI reason | Exit | Meaning |
|---|---:|---|
| `economic_calendar_schema_drift` | 1 | Malformed event rows, missing/renamed/retyped fields, invalid dates/numbers, or the generated client's explicit non-array JSON shape error |
| `calendar_fetch_failed` | 1 | HTTP/tier/network failure, or a generic generated-client acquisition failure (including HTTP-200 null and invalid JSON after its existing bounded retry) |
| `empty_calendar_unverified` | 1 | Clean empty array; no trusted completeness classifier proves this is a quiet calendar |

These failures preserve existing output files and do not write a successful
empty report. The low-level Python fetch still returns a validated empty list,
allowing callers with an independent completeness policy to decide what to do.
The canary's `min_rows: 1` applies to its populated historical probe, not to every
arbitrary query window. No global economic-calendar holiday rule is assumed.

This slice does not promote the existing report-only canary, configure secrets,
or complete #332's remaining provider/endpoint inventory.

## Consumer zero-result reason codes

The anomaly table above is what the contract layer itself detects (fixture vs.
live, or live vs. contract in the canary). Several consumer skills go further (see the
per-skill tables below): when
their own candidate-selection logic empties out, each prints a machine-readable
`ZERO_RESULT_REASON=<code>` line to stderr (one line, exactly that format) before
exiting, so a CI/scheduler consumer can tell "an ordinary quiet day" apart from
"the provider response shape drifted" without parsing prose. Each code maps to a
fixed exit code (and, for pead-screener, a log level); an unrecognized/`unknown`
reason falls back to exit 1 in every script.

For earnings-trade-analyzer and both PEAD modes, `history_budget_exhausted`
means that eligible candidates remained but the local `--max-api-calls` limit
(default 200 per run) prevented any price-based decision. This includes a
blocked retry or fallback on the first lookup, or a budget-trimmed run in which
none of the retained price histories could be evaluated. A missing session is
not a measured 0% gap. Both scripts exit 1 before writing reports. An FMP
quota or HTTP 429 alone does not trigger this code.
Spending the last call on usable prices is valid, even if the gap filter then
rejects every evaluated candidate. Existing selection reasons take precedence
when no candidate is eligible.

**earnings-trade-analyzer** (`analyze_earnings_trades.py`, `_ZERO_RESULT_MESSAGES`;
falsy/non-list calendar bodies evaluated first in `classify_empty_calendar`;
budget stops handled in `main()`, empty selections in `explain_empty_selection`
in fixed order, first match wins):

| Code | Condition | Exit |
|---|---|---|
| `no_earnings_rows` | the calendar returned `[]` for an inclusive date window containing zero XNYS sessions, or a non-empty response had no row carrying a `symbol` | 0 |
| `calendar_fetch_failed` | the calendar fetch returned no usable body (`None` on transport/HTTP/rate-limit failure, or a non-list body) | 1 |
| `earnings_calendar_empty_with_market_sessions` | the calendar returned a clean `[]`, but the identical inclusive date window sent to FMP contains at least one XNYS session; possible silent provider drop | 1 |
| `market_calendar_unavailable` | the shared XNYS calendar could not classify a clean `[]`; query failure is not treated as a quiet window (a missing `pandas-market-calendars` package is not a zero-result reason: it exits 2 with a requirements.txt hint) | 1 |
| `profiles_budget_exhausted` | profile fetching raised `ApiCallBudgetExceeded` (including after partial retrieval), or profiles came back empty and the budget is exhausted (`api_stats["budget_remaining"] == 0` or `rate_limit_reached`) | 1 |
| `history_budget_exhausted` | no local budget for history after selection, or `ApiCallBudgetExceeded` during history retrieval before any evaluation | 1 |
| `no_profiles_returned` | ≥1 earnings symbol, but `get_company_profiles` returned nothing | 1 |
| `profiles_missing_required_field:marketCap` | ≥1 profile came back, but none has a usable numeric `marketCap` (non-bool `int`/`float`, finite) | 1 |
| `profiles_missing_required_field:exchange` | ≥1 usable market cap exists, but none of those profiles has a string `exchange` | 1 |
| `all_below_market_cap_floor` | every usable profile's market cap is below `--min-market-cap` | 0 |
| `all_non_us_exchange` | every usable profile's exchange is a non-US exchange (not in `FMPClient.US_EXCHANGES`) | 0 |
| `mixed_filters_rejected_all` | usable profiles exist and were all rejected, but by a *mix* of the cap-floor and exchange filters rather than one uniform cause — treated as an ordinary empty day, not schema drift | 0 |
| *(fallback)* `unknown` / any other reason not in the table | none of the above matched | 1 |

For earnings-trade-analyzer, `profiles_budget_exhausted` exits 1: a daily 429
limit or an aborted profile fetch leaves an incomplete profile set (possibly
none at all), so no scored report can be produced — that is not a benign empty
day.

**pead-screener** (`screen_pead.py`, `_ZERO_RESULT_REASONS` / `_get_candidates_mode_a`
+ `_get_candidates_mode_b`, both return `(candidates, reason)` with `reason is None`
when `candidates` is non-empty):

| Code | Condition | Exit | Level |
|---|---|---|---|
| `no_earnings_rows` | Mode A: the FMP earnings calendar returned no rows (or no rows carried a `symbol`) for the lookback window | 0 | WARNING |
| `calendar_fetch_failed` | Mode A: the calendar fetch returned no usable body (`None` on transport/HTTP/rate-limit failure, or a non-list body); non-dict rows are ignored, never dereferenced | 1 | ERROR |
| `calendar_budget_exhausted` | Mode A: the per-day calendar fetch (`lookback_days + 1` calls) raised `ApiCallBudgetExceeded`; raise `--max-api-calls` or lower `--lookback-days` | 1 | ERROR |
| `profiles_budget_exhausted` | Mode A: profile fetching raised `ApiCallBudgetExceeded` (including after partial retrieval), or profiles came back empty and the budget is exhausted (`budget_remaining == 0` or `rate_limit_reached`) | 1 | ERROR |
| `history_budget_exhausted` | Both modes: no local budget for history after selection, or `ApiCallBudgetExceeded` during history retrieval before any evaluation | 1 | ERROR |
| `no_profiles_returned` | Mode A: ≥1 symbol, but `get_company_profiles` returned nothing and the budget is not exhausted | 1 | ERROR |
| `profiles_missing_required_field:marketCap` | Mode A: no candidate passed the cap filter **and** no profile has a coercible `marketCap` *or* `mktCap` — see the value-based nuance below | 1 | ERROR |
| `all_below_market_cap_floor` | Mode A: at least one profile has a usable market cap, but every candidate's cap is below `--min-market-cap` | 0 | INFO |
| `no_input_candidates` | Mode B: no record in the input JSON met the `--min-grade` filter | 0 | INFO |
| *(fallback)* `unknown` / any other reason not in the table | none of the above matched | 1 | ERROR |

**PEAD history selection.** Mode A requests unresolved profiles in symbol
order and prioritizes eligible symbols by descending market cap, then ascending
symbol. Mode B keeps input order after grade filtering. Tied stages and scores
retain this order. JSON `metadata` and Markdown report `candidates_eligible`,
`candidates_retained` and `candidates_omitted_by_budget` before gap filtering and
`--top`. A local budget stop during a lookup counts that candidate and the
remaining suffix as omitted. `budget_status` is `partial` for any omissions,
otherwise `complete`. Timing counters cover retained candidates in Mode A
and remain null in Mode B. These counts describe request selection only.
Missing prices can still prevent evaluation of a retained candidate, so
[evaluation coverage](evaluation-coverage-contract.md) is a separate measure.

**pead-screener's `marketCap` check is value-based, not just key-presence.**
`_coerce_market_cap()` treats a present-but-`null` (or non-numeric, or
non-finite) `marketCap`/`mktCap` as "no usable cap" — the same as the key being
absent entirely. So a lookback window where every returned profile has
`"marketCap": null` (key present, value null) is indistinguishable from one
where the key is missing outright: both set `any_usable_cap = False` for every
symbol and exit 1 with `profiles_missing_required_field:marketCap`, on the
assumption that a batch of all-null market caps is more likely provider drift
than 100% coincidental missing fundamentals data. Contrast this with
`profile_market_cap()` (used only once a profile has already passed that
value-based usability check), which collapses a missing/null/non-numeric cap to
`0.0` so the plain `<` floor comparison never raises — that fallback is for a
*single* bad profile among otherwise-usable ones, not the "everything is null"
signal above. In Mode A a `/stable/company-screener` row whose cap is unusable
is treated like an absent symbol and re-fetched through `/stable/profile`, so
the bulk and per-symbol paths select the same candidates; only a symbol whose
re-fetch also yields no usable cap falls to that `0.0` fallback.

**vcp-screener `--universe-us`** (`screen_vcp.py`, `_ZERO_RESULT_REASONS`;
universe codes from `explain_empty_universe` in `us_universe.py`, later-stage codes
from `explain_empty_us_result`; only `--universe-us` emits a code, the S&P 500 and
custom `--universe` paths are unchanged). The universe-stage codes exit before any
report is written; the later-stage codes are emitted after the JSON/Markdown reports
are written, so an exit-1 run still leaves its reports (with `evaluation_coverage`)
on disk. First match wins in the order below:

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | `fetch_us_universe` returned `None` (HTTP/tier/network failure or a non-list body) | 1 |
| `universe_empty` | the endpoint returned `[]`; a whole-US universe is never genuinely empty | 1 |
| `universe_missing_required_field:symbol` / `:exchange` / `:price` / `:volume` | rows exist but none carries a usable value for that field (`symbol`/`exchangeShortName`-or-`exchange` non-blank text; `price`/`volume` finite numbers). Checked in that order, value-based like pead-screener's `marketCap` check | 1 |
| `universe_all_filtered` | every required field is usable somewhere, yet `select_us_universe` rejected every row (exchange, ETF/fund, inactive, price/volume floors). Exit 1 because the server-side params already pin those rules, so a zero here means the provider ignored them | 1 |
| `no_quotes_returned` | universe OK, but the batch quote fetch returned nothing | 1 |
| `incomplete_evaluation` | quotes came back, but the run's `evaluation_coverage` verdict is not `complete`: at least one selected symbol never reached a decision (malformed universe row, missing or invalid quote, unusable or stale history or price bars, unusable SPY benchmark that a candidate needed, plan-gated or failed fetch). Decided from the coverage the script already writes to the report, not from intermediate lists, so one completed rejection cannot hide a missing quote and an irrelevant benchmark gap cannot fail a run whose symbols were all decided | 1 |
| `all_rejected_by_prefilter` | coverage is `complete` and no symbol passed the quote pre-filter (price, volume, 52-week low/high rules) | 0 |
| `no_vcp_candidates` | coverage is `complete`, but no stock passed the Trend Template / VCP stages (or `--strict` / `--mode prebreakout` removed the rest); an ordinary quiet day | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

An exit-0 code still writes the reports exactly as before; the line only labels
why the list is empty. `incomplete_evaluation` is deliberately one code: the
coverage's per-symbol reasons are already in the report, and mapping them to
separate codes would need heuristics. Partial failures (some symbols plan-gated or
missing) do not emit a code when at least one stock reaches the final result.

**downtrend-duration-analyzer** (`analyze_downtrends.py`, `_ZERO_RESULT_REASONS`;
universe codes from `fetch_stock_list(..., on_reason=...)`, run codes from
`explain_empty_run`). Universe-stage codes exit before any report is written;
a run that stops on a 429/401/402/403 with nothing evaluated also exits before any
report is written; the other run-stage codes follow the JSON/Markdown reports, so
those exit-1 runs still leave their reports (with `evaluation_coverage`) on disk:

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the company screener returned no usable body: HTTP failure including a 402/403 plan refusal, a non-list body, or an unusable row list | 1 |
| `universe_empty` | the screener returned `[]`. Exit 1 even with `--sector`, because a mistyped sector filter is indistinguishable from a provider that dropped the filter | 1 |
| `universe_missing_required_field:symbol` | rows exist but a row has no non-blank string `symbol`. The skill already rejects the whole response in that case; only `symbol` is required (`sector` and `marketCap` default to `Unknown`) | 1 |
| `incomplete_evaluation` | no downtrend was found and the `evaluation_coverage` verdict is not `complete` (some symbol had insufficient or failed history), or the run stopped on a 429/401/402/403 with nothing evaluated | 1 |
| `no_downtrends_found` | no downtrend was found and every selected symbol was evaluated (`complete`) | 0 |

**institutional-flow-tracker** (`track_institutional_flow.py`,
`_ZERO_RESULT_REASONS`; `explain_empty_universe` and `explain_empty_analysis`;
the line is emitted after the optional `--output` JSON and the markdown report, so
an exit-1 run still writes an empty `[]` file):

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the screener fetch failed or returned a non-list body | 1 |
| `universe_empty` | the screener returned `[]` (also what a `--min-market-cap` above every listed company produces) | 1 |
| `universe_missing_required_field:symbol` | rows exist but none has a non-blank `symbol` | 1 |
| `universe_missing_required_field:sector` | `--sector` was given but no row has a non-blank `sector`. Checked before the sector filter | 1 |
| `incomplete_evaluation` | nothing qualified and at least one analyzed stock got no well-formed summary answer: None (HTTP error, 429, exception) or a non-list body such as a 200 error object. Only a list body is a decision, and a clean `[]` means no 13F filing for that quarter and counts as evaluated. A more recent quarter than the one analyzed whose last attempt failed also leaves the stock unevaluated; a retry that recovers clears it | 1 |
| `no_ownership_data` | nothing qualified and no analyzed stock returned a 13F summary at all. The 13F endpoint is empty on a Basic key, so this is treated as a plan or provider problem | 1 |
| `no_stocks_in_sector` | rows exist but no usable row matches `--sector`. Rows that are not objects or lack a non-blank text `symbol` are skipped before the filter, and a non-text `sector` never matches | 0 |
| `no_tradable_stocks` | every row is an ETF, fund or inactive listing | 0 |
| `no_stocks_meeting_criteria` | at least one stock had a 13F summary, every analyzed stock was evaluated, and none passed grade C, `--min-change-percent` or `--min-institutions` | 0 |

**pair-trade-screener** (`find_pairs.py`, `_ZERO_RESULT_REASONS`;
`explain_empty_universe`, `explain_too_few_series`, `explain_empty_pairs`).
The sector screener is now read through `_rate_limited_get` before the symbol
filter, with the same URL and parameters as `fetch_pair_screener_rows`, so a failed
fetch, an empty list and symbol-less rows stay distinct. `--symbols` runs skip the
universe stage. `fetch_price_data_batch` returns a `PriceBatch` (a `dict`) whose
`provider_failures` lists symbols whose history fetch failed or was skipped after
the daily limit. A history with under 250 bars prevents a pair decision even
when the fetch succeeded. [Pair coverage](evaluation-coverage-contract.md#twelfth-producer-pair-screening)
also counts unavailable comparisons between usable histories. With fewer than
two usable histories the CLI prints coverage on stdout and exits without writing
a file. Otherwise it writes the JSON report before emitting a zero-pair code.

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the sector screener failed or returned a non-list body | 1 |
| `universe_empty` | the sector screener returned `[]` | 1 |
| `universe_missing_required_field:symbol` | rows exist but none has a non-blank `symbol` | 1 |
| `incomplete_evaluation` | too few usable series after a failed fetch or no matches with incomplete pair coverage (including short histories and analysis failures) | 1 |
| `insufficient_price_history` | fewer than two symbols reached 250 bars and no fetch failed | 1 |
| `no_cointegrated_pairs` | all requested pairs reached a decision and none qualified | 0 |

**us-undervalued-growth-screener** (`run_pipeline.py`, `_ZERO_RESULT_REASONS`).
This skill already has its own fail-closed verdict, so the codes reuse it instead
of adding a second one: a no-candidate status is only set when the pool was
exhausted with every row resolved (scoped) or the full listing universe was covered
(market-wide). The line is printed on stderr after the JSON summary on stdout, and
exit codes keep their existing meaning, including `2` for "continue the same
execution". Only `run_pipeline.py` emits codes; `evaluate_candidates.py`,
`prepublish_audit.py` and `manage_run_state.py` are unchanged. The
`provider_budget_exhausted` exit 2 is not labelled.

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the listing universe is empty and a company-screener failure was recorded (HTTP 402/403/5xx, request error, or an unusable body) | 1 |
| `universe_empty` | the listing universe is empty, no screener failure was recorded, and no raw row came back | 1 |
| `universe_missing_required_field:price` / `:marketCap` | raw rows came back but `normalize_listing` dropped all of them, because no single row had both a finite `price` (or `last`) and a finite `marketCap`. The code names the field usable in fewer rows, `price` on a tie. `universe_empty` is only used when no raw row came back | 1 |
| `incomplete_evaluation` | summary status `needs_enrichment` with no selected symbol | 2 |
| `no_candidates_in_scoped_pool` | summary status of the bounded `discover` stage: `candidate_pool_status` is `no_qualifying_candidates` with no selected symbol | 0 |
| `no_candidates_in_marketwide_snapshot` | summary status of `screen-full-snapshot`: final market-wide scope and `no_qualifying_candidates` | 0 |

**value-dividend-screener** (`screen_dividend_stocks.py`, `_ZERO_RESULT_REASONS`;
`explain_empty_universe` / `explain_empty_screen`, `_finish_empty_run`). The universe
codes apply to the FMP-only company-screener path (`FMPClient.screen_stocks`); the
evaluation-stage codes also apply to `--use-finviz` runs. Rows are checked value-based for
the fields the script reads: `symbol`, `price`, `lastAnnualDividend` (`marketCap` only sorts
and the server-side floor already applies, so it is not required). Before this change every
empty run exited 1 with only "No stocks found matching all criteria", including a quiet day.

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the company-screener call returned `None` or a non-list body (HTTP/tier/network failure); a plan-restricted answer exits 1 with this code too | 1 |
| `universe_empty` | the endpoint returned `[]`; a NASDAQ/NYSE universe above the market-cap floor is never genuinely empty | 1 |
| `universe_missing_required_field:symbol` / `:price` / `:lastAnnualDividend` | rows exist but none carries a usable value for that field (non-blank text; finite number, `0` counts as present). Checked in that order | 1 |
| `incomplete_evaluation` | the universe was usable, but at least one candidate never reached an explicit threshold decision: a symbol counts as evaluated only if a named criterion (P/E and P/B on usable values, income-statement depth, dividend CAGR on usable eligible dividend rows, yield, revenue, EPS or dividend stability) rejected it or it qualified. A failed, empty, error-object or wrongly shaped response, a rate-limit stop, a plan-restricted endpoint, or a `--use-finviz` symbol without a usable quote therefore all land here | 1 |
| `all_candidates_rejected` | the universe was usable and every candidate was rejected by a named criterion on usable data; an ordinary quiet day. No output file is written, as before. | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

Missing/null/invalid eligible dividend amounts are unresolved rather than measured CAGR failures. In Gate 1, missing/invalid price or annual dividend marks the screen incomplete; reported zero remains measured. Revenue growth requires four finite numeric revenue observations before comparison. A history of fewer than four periods is an income-statement depth rejection only when every returned period carries a finite numeric revenue; otherwise it is unresolved. A valid empty dividend history remains a measured rejection. These checks cover the four paths in #1000; they are not an audit of every optional analyzer field.

The `--use-finviz` pre-screen failure ("FINVIZ pre-screening failed or returned no
results") is not a company-screener failure and keeps its existing ERROR and exit 1 with
no reason line.

**dividend-growth-pullback-screener** (`screen_dividend_growth_rsi.py`,
`_ZERO_RESULT_REASONS`; `explain_empty_universe`, `_explain_empty_run`,
`_finish_empty_run`). Same split as value-dividend-screener: universe codes for the
FMP-only company-screener path, evaluation-stage codes for both modes. Required universe
fields: `symbol` and `price` (`companyName` and `marketCap` are display-only). The reason
line is emitted after the (possibly empty) JSON and Markdown reports are written, as those
were always written. Before this change an empty run always exited 0, including a
screener fetch failure, so a provider outage looked like a quiet day. A row with a null
`price` used to raise `TypeError`; it is now rejected like any non-positive price.

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the company-screener call returned `None` or a non-list body; a plan-restricted answer exits 1 with this code too | 1 |
| `universe_empty` | the endpoint returned `[]`; a universe above the $2B market-cap floor is never genuinely empty | 1 |
| `universe_missing_required_field:symbol` / `:price` | rows exist but none carries a usable value (non-blank text; finite number) for that field. Checked in that order | 1 |
| `incomplete_evaluation` | the universe was usable, but at least one candidate never reached an explicit threshold decision: a symbol counts as evaluated only if a named criterion (dividend CAGR or yield on usable eligible dividend rows, RSI, revenue or EPS growth, a measured financial-health failure) rejected it or it qualified. A failed, error-object or wrongly shaped response, a missing price or price history, a rate-limit stop, a plan-restricted endpoint, or a `--use-finviz` symbol without a usable quote therefore all land here. A well-shaped `{"historical": []}` is a non-payer and a real rejection | 1 |
| `all_candidates_rejected` | the universe was usable and every candidate was rejected by a named criterion on usable data; an ordinary quiet day. | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

Missing/null/invalid eligible dividend amounts are unresolved. Missing debt/equity or unavailable current-ratio evidence alone keeps financial health unresolved, without adding to `health_excluded`. A measured non-positive equity, high D/E or low current ratio still rejects the candidate, even if another health measurement is unavailable (#1000).

The `--use-finviz` "No stocks found in FINVIZ pre-screening" ERROR keeps its exit 1 with no
reason line.

**stockbee-exhaustion-hammer-screener and stockbee-momentum-burst-screener
`--fmp-universe`** (`screen_exhaustion_hammer.py` / `screen_momentum_burst.py`,
`_ZERO_RESULT_REASONS`, `explain_empty_universe`, `explain_empty_result`; both skills
share the table, and only the quiet-day code name differs). Only `--fmp-universe` emits
a code; `--symbols`, `--universe-file` and `--prices-json` runs are unchanged. The
universe-stage codes exit before any report is written (the existing plan-gate message
is still printed); the later-stage codes are emitted after both reports are written.
`symbol` is the only screener field checked, because it is the only one whose absence
empties the universe (`marketCap` only orders the rows, `isEtf`/`isFund`/
`isActivelyTrading` only drop rows). First match wins in the order below:

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the company-screener call returned `None` (HTTP, plan-gate, network failure or a non-list body) | 1 |
| `universe_empty` | the endpoint returned `[]`. The thresholds are user flags, but a zero-row answer is indistinguishable from a provider that dropped its rows, so it is treated as a failure | 1 |
| `universe_missing_required_field:symbol` | rows exist but none has non-blank text in `symbol` | 1 |
| `universe_all_filtered` | `symbol` is usable, yet every row was an ETF or fund (momentum-burst also drops `isActivelyTrading: false`). Exit 1 because the requested universe is whole-market | 1 |
| `incomplete_evaluation` | no non-rejected candidate and the run's `evaluation_coverage` verdict is not `complete`: a symbol's history was missing, invalid, plan-gated, rate-limited, too short, stale or not requested after the API budget ran out. Covers the all-fetches-failed case (`not_evaluable`) too | 1 |
| `no_exhaustion_hammer_candidates` / `no_momentum_burst_candidates` | coverage is `complete` and every symbol was rejected by the setup rules; an ordinary quiet day | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

Before this change an `--fmp-universe` run that ended with no candidate exited 0 in
the `incomplete_evaluation` case (the report said "Result undetermined" but the exit
code did not). The universe-stage cases already exited 1, with no code.

**stockbee-20pct-study `scan --fmp-universe`** (`run_20pct_study.py`,
`_ZERO_RESULT_REASONS`, `explain_empty_universe`, `explain_empty_scan`; the other
subcommands and `--prices-json` / `--symbols` scans emit no reason line). The reason
line is printed after the event/state files are written, when the scan detected no
event. Completeness now comes from the top-level `evaluation_coverage` block
([contract](evaluation-coverage-contract.md#thirteenth-producer-stockbee-20-study-scanning)):
symbols whose history never arrived (empty, failed or invalid answer) and symbols
with no bar on or before `--as-of` are not evaluated. Short histories
(`skipped.insufficient_lookback`) are legitimate decisions and do not make a run
incomplete. First match wins:

| Code | Condition | Exit |
|---|---|---|
| `universe_fetch_failed` | the company-screener call returned `None` (HTTP/plan-gate/network failure or a non-list body) | 1 |
| `universe_empty` | the endpoint returned `[]` | 1 |
| `universe_missing_required_field:symbol` / `:price` | rows exist but none has a usable `symbol`, or none has a positive `price` (the scan filters `price <= 0`). Checked in that order. `exchangeShortName`/`type` are not checked: a missing value does not drop a row | 1 |
| `universe_all_filtered` | `symbol` and `price` are usable, yet every row was an ETF/fund or on a non-US exchange | 1 |
| `incomplete_evaluation` | the universe was selected but the `evaluation_coverage` verdict is not `complete`: at least one symbol's history was unavailable or had no bar on or before `--as-of` | 1 |
| `no_20pct_events` | coverage is `complete` and none met the move, price and dollar-volume thresholds; an ordinary quiet day | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

Before this change `scan --fmp-universe` exited 0 in every empty case above and
printed only "Wrote ..." lines. Reports and state are still written on exit 1.

**earnings-calendar** (`fetch_earnings_fmp.py`, `_ZERO_RESULT_REASONS`,
`_no_output_reason`). Each distinct symbol needs a finite numeric `marketCap`.
Symbols below $2B are excluded even if their exchange is missing. At or above the
floor, US-only filtering also requires a nonblank string `exchange`. Both passing
and rejected symbols count as evaluated.

If any symbol remains unevaluated, the fetcher exits 1 and reports the count on
stderr. When some rows would pass, it withholds the partial list and leaves stdout
empty (#1095). A failed calendar fetch also leaves stdout empty. Both rules apply
with or without `--with-provenance`. Whenever the fetcher writes JSON, it returns
an array by default. With `--with-provenance`, it places that array in `results`
alongside `data_provenance`. If no rows pass after a successful calendar fetch,
the array is empty and the existing reason codes apply (#969). A complete
non-empty run emits no reason line. Generate reports only on exit 0.

| Code | Condition | Exit |
|---|---|---|
| `calendar_fetch_failed` | the calendar fetch returned no usable body (`None` on transport/HTTP/rate-limit failure, an `Error Message` body, or a non-list body) | 1 |
| `earnings_calendar_empty_unverified` | the calendar returned a clean `[]`. Unlike earnings-trade-analyzer, this skill does not consult the XNYS session calendar (that would add a generated module and `pandas-market-calendars` to a requests-only skill), so a quiet window cannot be told from a silent provider drop; it is reported as quiet, exit 0, under a distinct code so a scheduler can still tell it apart | 0 |
| `no_earnings_rows` | rows came back but none carries a `symbol` | 0 |
| `no_profiles_returned` | every earnings symbol is missing its profile | 1 |
| `profiles_missing_required_field:marketCap` | every symbol has a profile but none has a usable `marketCap` | 1 |
| `profiles_missing_required_field:exchange` | every symbol clears the cap floor on usable data but none has a nonblank string `exchange` | 1 |
| `incomplete_profile_evaluation` | some symbols passed or were rejected on usable data and others were not evaluated, or the unevaluated symbols fail for different reasons | 1 |
| `all_below_market_cap_floor` | every symbol was evaluated and rejected by the $2B floor | 0 |
| `all_non_us_exchange` | every symbol cleared the floor and was rejected by the US-exchange filter | 0 |
| `mixed_filters_rejected_all` | every symbol was evaluated and rejected, by a mix of both filters | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

**cot-contrarian-detector** (`screen_cot_crowding.py`, `_ZERO_RESULT_REASONS`,
`explain_empty_screen`). Each skipped market in the JSON `skipped` list now carries a
`skip_code` (`fetch_failed`, `missing_required_field`, `insufficient_history`,
`flat_window`) next to its `reason`. A market counts as evaluated only if it reached a
COT Index classification (`status: ok`). The reason line is printed after the reports
are written, when no market is `CROWDED_LONG`/`CROWDED_SHORT`; a run with at least one
crowded market emits no line and keeps exit 0 even if other markets were skipped. The
universe codes exit before any report is written. `compute_net_position` is unchanged
(a missing field still counts as 0 for a row); the consumer instead skips a market
whose rows all lack a numeric `noncommPositionsLongAll` or `noncommPositionsShortAll`,
which previously surfaced as a flat window. A flat window over a full lookback is
treated as unevaluated, not as a quiet market, because real positioning never stays
constant for years and a constant series is the signature of a coerced or renamed field.

| Code | Condition | Exit |
|---|---|---|
| `universe_empty` | the resolved symbol list is empty (empty `--symbols`, or the COT market list returned no rows with a `symbol`) | 1 |
| `universe_fetch_failed` | the COT market list request failed (HTTP, plan restriction, invalid JSON) | 1 |
| `all_fetch_failed` | every market's report fetch failed or returned no rows; the message names the FMP Premium+ plan requirement (HTTP 402/403 is a plan restriction) | 1 |
| `missing_required_field:noncommPositions` | every market was skipped because no row carries numeric `noncommPositionsLongAll` and `noncommPositionsShortAll` | 1 |
| `insufficient_history_all_markets` | every market was skipped for too little history; exit 1 because it cannot be told from a schema problem | 1 |
| `incomplete_evaluation` | no crowded market and at least one market was skipped for a data reason (mixed causes, a flat window, or some markets analyzed and others skipped) | 1 |
| `no_crowded_markets` | every market was analyzed and none is crowded; an ordinary quiet week | 0 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

**parabolic-short-trade-planner** (`screen_parabolic.py`, `_ZERO_RESULT_REASONS`,
`explain_empty_result`). The fail-closed live paths keep their `SystemExit` message and
exit status 1 and print their code first; the missing `FMP_API_KEY` and usage errors
(`--universe finviz-csv` without `--universe-csv`) are configuration errors and carry no
code. The remaining codes are emitted after the JSON and Markdown reports are written,
when the final candidate list (after `--watch-min-grade` and `--top`) is empty, and are
decided from per-symbol outcomes recorded by `screen_one_candidate`: `rejected` (a named
criterion on usable data), `insufficient_history`, a price-fetch failure reason
(`provider_error`, `plan_gated`, `rate_limited`, `missing_data`, `invalid_data` or
`stale_price_data`), `not_attempted` (never reached because `--max-api-calls` stopped the loop) or reaching
scoring. Both `--dry-run` and live runs emit these codes. First match wins in the order
below. A candidate with missing profile evidence is not a price-fetch failure and keeps
its existing zero-result classification. The top-level `evaluation_coverage` block
([contract](evaluation-coverage-contract.md#fifteenth-producer-parabolic-short-screening))
is authoritative for evaluation coverage; `data_quality` retains its legacy attempted /
price-fetch-failure meaning.

| Code | Condition | Exit |
|---|---|---|
| `universe_unavailable` | live: the universe fetch returned no symbols (provider failure and empty universe are not distinguishable here) | 1 |
| `earnings_calendar_fetch_failed` | live: the earnings calendar is `None` or a non-list body | 1 |
| `earnings_calendar_malformed_rows` | live: the calendar has unparsable rows | 1 |
| `earnings_calendar_incomplete` | live: the calendar is empty for the whole window, or a single day is at the 4,000-row provider cap | 1 |
| `max_api_calls_exhausted` | live: the budget ran out before the calendar was complete or before any price fetch | 1 |
| `price_fetch_failed_all` | live: every attempted price fetch failed or returned a malformed or stale history | 1 |
| `price_fetch_incomplete` | empty result and at least one price fetch failed with `provider_error`, `plan_gated`, `rate_limited`, `missing_data`, `invalid_data` or `stale_price_data` (also recorded in `data_quality`) | 1 |
| `universe_truncated_by_budget` | empty result and `--max-api-calls` stopped the loop before every symbol was attempted | 1 |
| `insufficient_history` | empty result and a symbol could not be evaluated: fewer than 21 usable bars, a dry-run symbol with no bar on or before `--as-of`, or an undefined ATR | 1 |
| `all_filtered_by_watch_grade` | symbols were scored but `--watch-min-grade` removed every one | 0 |
| `all_truncated_by_top` | symbols passed `--watch-min-grade` but `--top` (<= 0) emptied the list | 0 |
| `all_rejected_by_thresholds` | every symbol was evaluated and rejected by invalidation rules or the ROC, extension and ATR thresholds; an ordinary quiet day | 0 |
| `no_symbols_evaluated` | nothing was evaluated at all (for example an empty fixture); not a quiet day | 1 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

A run with at least one candidate emits no line and keeps exit 0 even if other symbols
could not be evaluated; those are still listed in `data_quality`. Before this change an
empty run always exited 0.

**canslim-screener** (`screen_canslim.py`, `_ZERO_RESULT_REASONS`). The universe is a
fixed list (`DEFAULT_UNIVERSE` or `--universe`), not the company screener. There is no
threshold rejection: every symbol `analyze_stock` analyzes is ranked, and it returns
`None` only on a data failure, recorded in `not_evaluated`. An empty ranking is
therefore always a data failure, and canslim has no exit-0 zero-result code. The two
market codes keep their existing `ERROR:` message and exit before any report is
written. For an empty ranking the RS price gap early exit also writes no report; any
other empty ranking writes both reports (with verdict `not_evaluable`), then prints the
code and exits 1. A missing API key is a configuration error and carries no code.

| Code | Condition | Exit |
|---|---|---|
| `market_quote_fetch_failed` | the `^GSPC` quote came back empty | 1 |
| `market_quote_missing_required_field:price` | the quote came back but has no usable S&P 500 price | 1 |
| `incomplete_evaluation` | no symbol could be evaluated (includes the RS price gap exit) | 1 |
| *(fallback)* any other reason not in the table | none of the above matched | 1 |

A run with at least one ranked symbol emits no line and exits 0 even when coverage is
partial; the gap is reported in `evaluation_coverage`. Before this change an empty
ranking exited 0.

With canslim-screener covered, every consumer in the #969 inventory either emits these
codes or is recorded as not affected.

## Ownership table (this slice)

| Endpoint | Owners (skills that call it) |
|---|---|
| `profile` | earnings-trade-analyzer, pead-screener, ibd-distribution-day-monitor, parabolic-short-trade-planner, canslim-screener, us-undervalued-growth-screener |
| `quote` | vcp-screener, parabolic-short-trade-planner, ftd-detector, canslim-screener, market-top-detector, us-undervalued-growth-screener, stockbee-exhaustion-hammer-screener (generated client `fetch_quote_row`) |
| `historical-price-eod-full` | 15 generated-client owners: pead-screener, earnings-trade-analyzer, ibd-distribution-day-monitor, vcp-screener, parabolic-short-trade-planner, ftd-detector, canslim-screener, macro-regime-detector, market-top-detector, us-undervalued-growth-screener, plus the five stockbee clients (#495 Batch C): stockbee-20pct-study, stockbee-episodic-pivot-analyzer, stockbee-exhaustion-hammer-screener, stockbee-momentum-burst-screener, stockbee-setup-fluency-trainer |
| `historical-price-eod-dividend-adjusted` | pair-trade-screener (generated client `fetch_pair_history`, tried before `historical-price-eod/full`; falls back to the unadjusted `close` with a stderr warning and a `price_basis` record) |
| `earnings-calendar` | pead-screener, earnings-trade-analyzer, ibd-distribution-day-monitor |
| `sp500-constituent` | vcp-screener, parabolic-short-trade-planner |
| `income-statement` | canslim-screener, dividend-growth-pullback-screener, value-dividend-screener — ad-hoc consumers (their own inline FMP fetch layer) |
| `ratios` | value-dividend-screener — ad-hoc consumer |
| `company-screener` (slice 2a) | dividend-growth-pullback-screener, downtrend-duration-analyzer, institutional-flow-tracker, pair-trade-screener, stockbee-20pct-study, stockbee-exhaustion-hammer-screener, stockbee-momentum-burst-screener, us-undervalued-growth-screener, value-dividend-screener — all nine use generated clients after #495's downtrend slice — plus vcp-screener `--universe-us` (`us_universe.py`, reads rows through the generated client's `_rate_limited_get`, #942). Downtrend uses stable-only screener and explicit-range EOD adapters; malformed symbol rows fail visibly. Its local v3 fallbacks are removed. |
| `income-statement` (this slice) | canslim-screener, dividend-growth-pullback-screener, value-dividend-screener — ad-hoc consumers (their own inline FMP fetch layer) |
| `ratios` (this slice) | value-dividend-screener — ad-hoc consumer |

| `market-breadth-data` (trader-monty) | market-breadth-analyzer (`csv_client.py`), market-top-detector (`breadth_csv_client.py`), breadth-chart-analyst (`fetch_breadth_csv.py`) |
| `market-breadth-summary` (trader-monty) | market-breadth-analyzer (`csv_client.py`) |
| `uptrend-ratio-timeseries` (trader-monty) | uptrend-analyzer (`data_fetcher.py`), sector-analyst (`analyze_sector_rotation.py`), breadth-chart-analyst (`fetch_breadth_csv.py`), theme-detector (`uptrend_client.py`) |
| `uptrend-sector-summary` (trader-monty) | uptrend-analyzer (`data_fetcher.py`), sector-analyst, theme-detector, breadth-chart-analyst |
| `premium-index` (binance, offline-only) | crypto-regime-analyzer (`binance_payloads.py`) |
| `alpaca-assets` (alpaca, offline-only) | parabolic-short-trade-planner (`alpaca_inventory_adapter.py`) |
| `alpaca-account`, `alpaca-positions` (alpaca, offline-only) | portfolio-manager (`check_alpaca_connection.py`) |
| `download-single` (yfinance) | macro-regime-detector (`fmp_client.py`), market-top-detector (`fmp_client.py`), theme-detector (`etf_scanner.py` `_get_cached`) |
| `download-grouped` (yfinance) | theme-detector (`etf_scanner.py` batch metrics) |
| `calendar-usd` (fxmacrodata) | fxmacrodata-calendar (`fetch_calendar.py`) |

Owners are validated against `skills-index.yaml` by `check` — an owner naming a
skill directory that does not exist there is a validation error.

## `company-screener` field-usage inventory (slice 2a prerequisite)

`/stable/company-screener` (legacy alias for callers: v3 `/stock-screener`,
which returns the same fields for legacy keys) is read by 10 call sites — one
per skill, no shared helper — across 10 skills. Recorded below is what each
consumer actually reads from the
response rows, per grep-verified call sites:

| Skill | Fields read from screener rows |
|---|---|
| dividend-growth-pullback-screener | `symbol`, `price`, `companyName`, `marketCap` |
| downtrend-duration-analyzer | `symbol`, `sector`, `marketCap` |
| institutional-flow-tracker | `symbol`, `companyName`, `isEtf`, `isFund`, `isActivelyTrading`, `sector` |
| pair-trade-screener | `symbol`, `companyName`, `marketCap`, `sector`, `exchangeShortName`, `isActivelyTrading` |
| stockbee-20pct-study | `symbol`, `exchangeShortName`, `type` (defaults to `"stock"` — a key `/stable` rows do not carry), `price`, `isEtf`, `isFund` |
| stockbee-exhaustion-hammer-screener | `symbol`, `isEtf`, `isFund`, `marketCap` (defensive fallback `mktCap`) |
| stockbee-momentum-burst-screener | `symbol`, `isEtf`, `isFund`, `isActivelyTrading` (requested as `isActivelyTrading=true` and re-checked client-side), `marketCap` (defensive fallback `mktCap`) |
| vcp-screener (`--universe-us`, `us_universe.py`) | `symbol`, `exchangeShortName` OR `exchange`, `price`, `volume`, `isEtf`, `isFund`, `isActivelyTrading`, `companyName`, `sector` (the server-side params pin exchange, ETF/fund, active, price and volume; `select_us_universe` re-checks them client-side) |
| us-undervalued-growth-screener | `symbol`, `companyName`, `exchange` OR `exchangeShortName`, `sector`, `industry`, `price`, `marketCap`, `volume`, `isEtf`, `isFund`, `isActivelyTrading` (client pins the three flags server-side; `normalize_listing` re-checks them client-side) |
| value-dividend-screener | `symbol`, `price`, `lastAnnualDividend`, `marketCap`, `isEtf`, `isFund` |

Two semantic notes the contract encodes:

- **`exchange` vs `exchangeShortName`.** On `/stable`, `exchange` carries the
  full venue name (`"NASDAQ Global Select"`) and `exchangeShortName` the
  exchange code (`"NASDAQ"`). They are different concepts, not aliases — the
  contract marks `exchange` optional and `exchangeShortName` required, and
  does NOT map one to the other.
- **`type` is absent on `/stable` rows.** Only stockbee-20pct-study reads it,
  and only with a default, so it is left out of `required_fields` (and the
  fixture records what the provider actually returned).

This inventory is slice 2a's deliverable: it is what makes the `company-screener`
contract's `required_fields` auditable, and it is what slice 2b's consumer
zero-result reason codes must reuse.

## Session-aware empty suspicion

The earnings-trade-analyzer is a generated consumer of the shared XNYS
calendar. For a clean HTTP 200 `[]`, it counts sessions over the exact same
inclusive `from` / `to` dates sent to FMP. Zero sessions remains the benign
`no_earnings_rows` result. One or more sessions is a fail-closed
`earnings_calendar_empty_with_market_sessions` anomaly, while a calendar
query failure is `market_calendar_unavailable` (a missing dependency exits 2 with a hint). This avoids the
exchange-holiday false positives of a weekday approximation and keeps the
standalone `.skill` install complete through the generated runtime and pinned
requirement. Non-empty lists whose rows carry no symbol retain the pre-#356
`no_earnings_rows` behavior; session suspicion applies only to the provider's
literal empty list.

## Follow-up issue: `earnings-calendar` `time` field — resolved (2026-09-06)

Previously (verified live 2026-09-05): `/stable/earnings-calendar` with no query
parameters did not return a `time` field, unlike the legacy v3 `earning_calendar`
endpoint (`bmo` / `amc` — before/after market open/close), which
`earnings-trade-analyzer` and `pead-screener` used for timing logic.

Verified live 2026-09-06: the field is not gone — it is gated behind the
`includeReportTimes=true` query parameter (the value must be the literal string
`"true"` or `"false"`; any other value, including a JSON boolean, is HTTP 400).
With that parameter, `/stable/earnings-calendar` returns `time` as `"bmo"`,
`"amc"`, or `null`, plus `periodEnding`, `fiscalPeriod`, `fiscalYear`, and
`confirmed`. About one third of rows on a typical trading day still carry
`null` (the provider has not confirmed a session for that report), so
`unknown` remains a real, expected outcome downstream — it is now backed by an
explicit `null` from the provider rather than an always-missing key.
[Issue #352](https://github.com/tradermonty/claude-trading-skills/issues/352) is
resolved: the client template requests `includeReportTimes=true`,
`earnings-calendar.v2.json` requires `time` (nullable) with an empty
`known_gaps`, and `earnings-trade-analyzer` / `pead-screener` report a
`timing_unknown_count` alongside their results so the residual `null` rate is
visible rather than silently assumed away.

## Manual fixture refresh procedure

There is no `record` subcommand in slice 1 (kept out for coverage + scope reasons).
To refresh a fixture by hand:

```bash
# Query-param auth (consistent with the canary — the FMP key is a query
# parameter, never a header, on some plans/endpoints).
curl --get "https://financialmodelingprep.com/stable/profile" \
  --data-urlencode "symbol=AAPL" \
  --data-urlencode "apikey=$FMP_API_KEY" \
  | jq 'if type == "array" then map(del(.description, .website, .image, .ceo, .phone, .address, .city, .state, .zip)) else . end'
```

For `earnings-calendar`, the `includeReportTimes=true` query parameter is
required to get the `time` field at all (see above):

```bash
curl --get "https://financialmodelingprep.com/stable/earnings-calendar" \
  --data-urlencode "from=2026-09-04" \
  --data-urlencode "to=2026-09-04" \
  --data-urlencode "includeReportTimes=true" \
  --data-urlencode "apikey=$FMP_API_KEY"
```

For `company-screener`, replay the contract's recorded query verbatim:

```bash
curl --get "https://financialmodelingprep.com/stable/company-screener" \
  --data-urlencode "marketCapMoreThan=200000000000" \
  --data-urlencode "exchange=NASDAQ,NYSE" \
  --data-urlencode "limit=5" \
  --data-urlencode "apikey=$FMP_API_KEY"
```

On refresh, re-judge two required fields before lowering their guard rule:
`sector` (nullable:false rests on the US-listed universe; FMP may legitimately
null it for odd listings) and `lastAnnualDividend` (non-payers are observed to
emit `0`, not `null` — a first-ever `null` should flip it to nullable:true with
a re-recorded fixture). See `company-screener.v2.json`'s `tier_notes` for the
same triggers.

Sanitization checklist before pasting the result into a `fixture` array:

1. Strip free-text / PII-adjacent fields: `description`, `website`, `image`,
   `ceo`, `phone`, `address`, `city`, `state`, `zip`.
2. Never include the `apikey` query value or any header in the recorded `query`.
3. Re-diff the new fixture's keys against `required_fields` +
   `legacy_aliases` + `optional_fields` — a genuinely new field goes to
   `optional_fields` (non-breaking); a removed/renamed/retyped required field is a
   **breaking change** and must bump `contract_version`.
4. Update `recorded_on` to the actual capture date.

## Canary: schedule, report shape, promotion criteria

The public CSV canary is a separate workflow, `.github/workflows/public-csv-contract-canary.yml`
(Mondays 12:30 UTC plus `workflow_dispatch`). It runs `canary --provider trader-monty`,
needs no secret and has no preflight job. It is report-only (`continue-on-error: true`)
under the same promotion policy as the FMP canary, so **the run stays green on drift**.
The `::error` / `::warning` annotations and the step summary are the only drift signal
until a promotion issue makes it fail-closed. The report is uploaded as
`public-csv-canary-report` for 30 days. `fmp-contract-canary.yml` is unchanged.

The remainder of this section describes the FMP canary.

`.github/workflows/fmp-contract-canary.yml` runs
`python3 scripts/check_provider_contracts.py canary` weekly (Monday 12:00 UTC) plus
on `workflow_dispatch`. Drift is **report-only**: only the live probe step has
`continue-on-error: true`; setup failures and the operational health gate fail
the job. A contract anomaly does not fail CI on its own today. It is still visible: a `summarize` step
(`if: always()`) writes a per-contract table to the run summary and emits `::error` /
`::warning` annotations (capped at 10 per severity, overflow aggregated as `+N more`).

The always-running, stdlib-only `health` command requires a complete report for
the current FMP contract set, consistent probe exit/status/budget evidence, and
at least one nonempty HTTP 200 response. Missing, malformed, empty, incomplete or
wrong-provider reports, a skipped/crashed probe, all non-200 responses, and all
empty responses fail the run. The probe removes any old report before execution.
Summary write errors also fail the job; available reports are still uploaded.

A nonempty HTTP 200 response is usable **for diagnosing contract drift**, even
when fields are renamed, null or have the wrong type. It does not certify that
the data is suitable for trading. Partial endpoint availability remains
report-only: if one endpoint supplies that evidence, failures of other endpoints
remain visible in the summary and annotations. This gate does not promote all
contract drift to a blocking failure. The public CSV workflow's policy is unchanged.

To inspect an FMP report offline after a probe (whose exit code is 0 for no fatal
anomalies or 1 for anomalies), run:

```bash
python3 scripts/check_provider_contracts.py health \
  --report reports/fmp-canary-report.json \
  --probe-outcome success --probe-exit-code 0
```

Use `--probe-outcome failure --probe-exit-code 1` when the probe returned 1.
The health command needs only Python's standard library, so it can report missing
evidence even after dependency setup failed. For a failed run, check setup logs,
the probe's recorded exit code, then its retained report; do not treat an empty
summary table or a missing artifact as a successful live check. Local fault tests
simulate these workflow paths without provider requests or real credentials.

The workflow has two jobs and three visible states, so "not configured" can never look
like a pass:

| State | Condition | `preflight` result |
|---|---|---|
| configured | `secrets.FMP_API_KEY` is set | passes; `canary` probes |
| disabled | secret unset and repository variable `FMP_CANARY_ENABLED` is `false` or `0` (any case) | passes with a `::notice`; `canary` is skipped |
| not configured | secret unset, no opt-out | **fails** with `::error` and a step-summary how-to; the run turns red |

A configured `FMP_API_KEY` secret takes precedence over
`FMP_CANARY_ENABLED=false`. The repository variable opts out only when the secret
is absent. Shell steps receive secrets only via `env`; tests reject key-variable
references in `run` bodies except the exact preflight nonempty check, and reject
environment-dump commands.

Setup: add a repository secret `FMP_API_KEY` (a dedicated low-quota key is
recommended), or opt out explicitly with the repository variable
`FMP_CANARY_ENABLED=false`. `preflight` carries a repository guard
(`github.repository == 'tradermonty/claude-trading-skills'`) so forks with schedules
enabled are not red every Monday; update the slug if the repository is renamed or
transferred. If `preflight` is skipped or fails, `canary` does not run.

Report (`reports/fmp-canary-report.json` in CI, uploaded as an artifact for 30
days; default local path `reports/fmp_canary_<YYYY-MM-DD>.json`, override with
`--report`):

```json
{
  "generated_at": "2026-09-05T12:00:00+00:00",
  "budget": {"max": 5, "used": 5},
  "ok": true,
  "contracts": {
    "profile": {
      "status": 200,
      "rows": 1,
      "anomalies": [],
      "deprecations": [],
      "ok": true
    }
  }
}
```

Top-level `budget.max` is the effective `--max-calls` ceiling (default: the number
of loaded contracts), `budget.used` is the number of live fetch calls actually made
(one per contract), and top-level `ok` is true only when every contract's own `ok`
is true.

The key is sent only as a `requests` `params=` value, never string-formatted into a
URL. `scripts.provider_contracts.redact_url()` is applied to the report path printed
to stdout and to transport-level error strings (a
`requests.exceptions.RequestException` message can embed the full request URL,
`apikey` included) before anything is written to the report or printed to
stdout/stderr — so a captured exception never leaks the key either.

**Promotion criteria** (making the canary fail-closed on a schedule, or gating a
PR on it) is explicitly deferred — see "Out of scope" below and the plan's
resolved review notes. Promote only after a period of the canary running green
(or with well-understood/acceptable anomalies) with no false positives.

### Generated client stderr redaction (#357)

The redaction above covers only the canary CLI. All 10 vendored `fmp_client.py`
files (rendered from `scripts/fmp_client/core_template.py.tmpl` and the four
`scripts/fmp_client/specials/*.py.tmpl`) mask `apikey=`/`api_key=` at every site
that can echo provider text. The nine clients rendered from
`core_template.py.tmpl`, `canslim.py.tmpl`, `macro.py.tmpl`, and
`market_top.py.tmpl` mask a non-200 HTTP response body and a
`requests.exceptions.RequestException` message before storing it in
`self._last_error` (the six core-family clients only) and before printing it
to stderr. The GARP client (`us-undervalued-growth-screener`) never reads
`response.text` on a non-200 response — its non-200 `WARN` lines only
interpolate the request `url`, which never carries the key since the client
injects `apikey` into the request `params` dict rather than the `url` string
— so it instead masks its request-exception `{exc}` interpolation and, for
future-proofing, the `url` interpolation in every other `WARN` line, even
though none of them can carry the key today. Because generated clients are
vendored standalone (packaged without `scripts/`), they cannot import
`scripts.provider_contracts.redact_url()`; each template instead carries a
verbatim, module-level mirror (`_APIKEY_RE` + `_redact_key()`) with a comment
naming that function as the source of truth. `scripts/tests/test_generate_fmp_client.py`
asserts the regex literal is identical across all five templates' rendered
output, so the five copies cannot silently drift apart, and
`scripts/tests/test_fmp_client_redaction.py` exercises all 10 vendored clients
at runtime to confirm a fake key never reaches stdout or stderr.

## FMP endpoint inventory (`/stable/...` paths found in `skills/*/scripts`)

Discovered via `grep -rhoE '/stable/[A-Za-z0-9_/-]+' skills/*/scripts`. `/stable/x`
and `/stable/some-bulk-endpoint` are test-fixture placeholder strings, not real
endpoints, and are excluded.

| `/stable/...` path | Recorded contract | Owners (grep-discovered) | Deferred to |
|---|---|---|---|
| `profile` | ✅ `profile.v2.json` | see ownership table above | — |
| `quote` | ✅ `quote.v2.json` | see ownership table above | — |
| `historical-price-eod/full` | ✅ `historical-price-eod-full.v2.json` | see ownership table above | — |
| `historical-price-eod/dividend-adjusted` | ✅ `historical-price-eod-dividend-adjusted.v2.json` | pair-trade-screener (SPY fixture window 2026-10-26..2026-10-30; plan-tier availability unverified) | — |
| `earnings-calendar` (v3 alias: `earning_calendar`) | ✅ `earnings-calendar.v2.json` | pead-screener, earnings-trade-analyzer, ibd-distribution-day-monitor, parabolic-short-trade-planner call `get_earnings_calendar`; vcp-screener vendors the same v3→stable compat rename but does not call it | — |
| `company-screener` | ✅ `company-screener.v2.json` | dividend-growth-pullback-screener, downtrend-duration-analyzer, institutional-flow-tracker, pair-trade-screener, stockbee-20pct-study, stockbee-exhaustion-hammer-screener, stockbee-momentum-burst-screener, us-undervalued-growth-screener, value-dividend-screener, vcp-screener `--universe-us` — the stockbee three are generated-client consumers (`fetch_screener_rows`, stable-only, no v3 fallback) | consumer reason codes → slice 2b |
| `sp500-constituent` (v3 alias: `sp500_constituent`) | ✅ `sp500-constituent.v1.json` | vcp-screener, parabolic-short-trade-planner call `get_sp500_constituents`; pead-screener/earnings-trade-analyzer/ibd-distribution-day-monitor vendor the compat rename but do not call it | covered |
| `income-statement` | ✅ `income-statement.v2.json` | canslim-screener, dividend-growth-pullback-screener, value-dividend-screener — ad-hoc consumers (their own inline FMP fetch layer) | — |
| `ratios` | ✅ `ratios.v2.json` | value-dividend-screener — ad-hoc consumer | — |
| `profile-bulk` | ⛔ plan-gated, see "Plan-gated FMP endpoints (#967)" | parabolic-short-trade-planner (`get_profile_bulk`, no caller in `skills/*/scripts`) | no contract until a plan serves it |
| `aftermarket-quote` | ✅ `aftermarket-quote.v1.json` | parabolic-short-trade-planner (client method; not wired into pre-market planning) | — |
| `institutional-ownership/symbol-positions-summary` | ⛔ plan-gated, see "Plan-gated FMP endpoints (#967)" | canslim-screener, institutional-flow-tracker | no contract until a plan serves it |
| `etf/holdings` | ⛔ plan-gated, see "Plan-gated FMP endpoints (#967)" | theme-detector | no contract until a plan serves it |
| `economic-calendar` | ✅ | economic-calendar-fetcher | recorded contract + consumer validation; #332 economic-calendar slice |
| `historical-price-eod/light` | ✅ | news-reaction-failure-analyzer | recorded SPY window; finite price contract |
| `commitment-of-traders-report` | ✅ `commitment-of-traders-report.v1.json` | cot-contrarian-detector (`get_report`; the market list `commitment-of-traders-list` is a separate endpoint with no contract) | recorded 2026-12-16, fixed ES window |

This table defines slice 2's completion criteria: every row needs either its own
contract file (✅) or a recorded plan-gating decision (⛔). No row may stay ❌;
`scripts/tests/test_fmp_endpoint_inventory.py` enforces this. `company-screener` (✅ as of slice 2a)
also carries the field-usage inventory across its ten ad-hoc consumers, and the
headings above now name the two remaining deferred pieces for that endpoint:
consumer zero-result reason codes (slice 2b) and the former ❌ rows. Those are now
either contracted (`commitment-of-traders-report`, recorded over a fixed historical
window like `economic-calendar`) or recorded as plan-gated (see the section at the
end of the Issue #967 notes).

## All-null detection follow-up (#332)

The profile contract now detects all-null `marketCap` responses in the offline
fixture gate and the canary report, while preserving per-row nullability. This
adds a probe policy without changing the recorded provider shape, fixture capture
date, or contract version. Tests use synthetic mutations of the recorded fixture;
this follow-up does not claim a new live capture or live canary run.

## `income-statement` + `ratios` contract notes (#332 slice)

Authenticated `/stable/income-statement` (query `symbol=JNJ, limit=5`) and
`/stable/ratios` (query `symbol=JNJ, limit=3`) probes recorded 2026-10-03 and
sanitized to the fields the consumers read. Both endpoints return a flat list of
period records (one dict per reporting period), so the contract fixture is a
flat list of record dicts and `non_empty.min_rows=1` applies.

- `income-statement` `required_fields`: `symbol`/`date` non-nullable (str),
  `revenue` non-nullable (number); `netIncome` and `eps` nullable because a given
  period can legitimately report null for one, and `canslim-screener` falls back
  to `epsdiluted`. `dividendsPaid` is intentionally NOT on this contract — it is a
  cash-flow-statement field (exposed via the `netDividendsPaid` stabilize shim in
  the ad-hoc consumers), and listing it here would FATAL `missing_required_field`.
- `ratios` `required_fields`: `symbol`/`date` non-nullable; `priceToEarningsRatio`
  and `priceToBookRatio` are nullable with `reject_all_null` so a probe losing both
  is flagged while an individual null (negative-EPS / zero-book-value name) is not
  — matching the consumer's own `if pe is None or pb is None: continue` guard.
  `returnOnEquity` etc. are optional (observed null on the recorded fixture).

Issue #332 remains open: the remaining non-FMP providers, the remaining FMP endpoint contracts,
other consumer reason codes, and canary promotion remain outstanding. The
scheduled canary remains report-only. Slice 2a (`company-screener` contract +
its field-usage inventory) has landed; slice 2b is the consumer reason codes for
the nine `company-screener` consumers.

## Public CSV reader failure behaviour (#968)

market-top-detector, breadth-chart-analyst, sector-analyst and theme-detector give no result and
state the reason when a column they need is missing or renamed, or when a row they check has an
invalid date or a non-numeric or non-finite number. One bad row rejects the file, so an older row
is never published as the latest. `ma_10` and `slope` may be blank. Dates must be strictly
ascending (per worksheet for the timeseries), except in sector-analyst, which only takes the
newest date.

| Skill | Unavailable state |
|---|---|
| market-top-detector | auto breadth is `None`; the report labels the source `unavailable` |
| breadth-chart-analyst | exit 1 with `ERROR: Data analysis failed: <reason>` |
| sector-analyst | `freshness.date` is `null` with a `Freshness unavailable` warning |
| theme-detector | no sector uptrend data; `data_sources.uptrend_error` holds the reason |

## Out of scope (this slice)

Binance funding has a registered offline-only contract (see "Binance funding contract"
below) and no canary. It also has consumer-side selected-batch and cache validation in
`crypto-regime-analyzer`: malformed selected rates cannot publish/cache a valid
prefix, and cached keys/rates must match the requested cohort and numeric bounds.
Its fixtures are explicitly synthetic, not recorded live responses. A single
keyless acquisition attempt for this change returned HTTP 451; no restriction
was bypassed. Binance has no recorded real response and no scheduled canary,
by decision, not by omission.

- Providers still without contracts: none of the providers listed in #966. Binance (offline-only, see "Binance funding contract"), Alpaca (offline-only, see "Alpaca contracts"), yfinance and FXMacroData (see "yfinance download contracts" and "FXMacroData calendar contract") are covered. CoinGecko coverage includes the three endpoints consumed by crypto-regime-analyzer: coins/markets, global and bitcoin market_chart. Other providers and cross-asset/operational acceptance remain separate.
- The three plan-gated `/stable` endpoints above (⛔); they need a plan that serves them before a real contract can be recorded.
- Fixing the `earnings-calendar` `time` gap (#352) — only documented here.
- Promoting the canary to fail-closed.
- `skills-index.yaml` schema changes.
- A separate, smaller, pre-existing gap (not touched by this PR):
  `us-undervalued-growth-screener` is missing from the `ci.yml` /
  pre-commit FMP package-drift skill lists.

## CLI reference

```bash
# Offline CI gate — validates every contract file + fixture, checks owners
# against skills-index.yaml. Zero network. Exit 1 on any error.
python3 scripts/check_provider_contracts.py check

# Live probe. --provider fmp (default) needs FMP_API_KEY and makes one GET per
# contract (query-param auth). --provider trader-monty probes the keyless public
# CSVs. --provider coingecko probes the keyless JSON universe endpoint.
# --provider yfinance makes one yf.download call per contract and skips with a SKIP message when yfinance is not installed.
# --provider fxmacrodata makes one keyless GET of the USD calendar (no key is ever sent).
# --provider all runs every provider. Scores each response, writes a JSON report
# (default reports/<provider>_canary_<date>.json) with a top-level "provider"
# key, and exits 1 if any contract is not ok.
python3 scripts/check_provider_contracts.py canary [--provider {fmp,trader-monty,coingecko,yfinance,fxmacrodata,all}] [--max-calls N] [--report PATH]

# Render a canary report as markdown (stdout, or appended to --summary-file such as
# $GITHUB_STEP_SUMMARY). --github also prints ::error / ::warning annotations to
# stdout. Stdlib only. Exits 0 for missing/malformed reports (report problems never gate);
# argument or write errors exit non-zero.
python3 scripts/check_provider_contracts.py summarize --report PATH [--provider {fmp,trader-monty,coingecko,yfinance,fxmacrodata,all}] [--summary-file PATH] [--github]
# A report's own "provider" key picks the titles: absent or fmp uses FMP titles,
# trader-monty uses Public CSV titles, coingecko, yfinance, fxmacrodata or all uses Provider titles.
# --provider only chooses the title when the report is missing.
```

## S&P 500 constituent recording and consumer boundary

The 2026-10-03 authenticated `/stable/sp500-constituent` probe returned HTTP
200 and 504 rows. The contract retains the first five public company records,
without credentials or request URLs. The key's subscription tier was not
established; this recording does not demonstrate free-tier availability.
Membership count is variable, so the contract requires only one or more rows.

Both owners consume `symbol` for universe membership. VCP also reads `name` and
`sector` for report labels. Although VCP defaults missing labels at runtime,
these three fields are required non-null strings in the raw provider contract
to detect label degradation. `subSector`, `headQuarter`, `dateFirstAdded`,
`cik`, and `founded` are optional; their fixture values are retained for context.

The generated clients retain their public CSV fallback when FMP is unavailable
or empty, including symbol dot-to-hyphen normalization and caching. Offline
tests cover both owners' clients with the recorded response and simulated tier
denials; these denied statuses are test scenarios, not live tier observations.
The raw canary has no CSV fallback: it requires HTTP 200 as well as valid rows.
Other statuses produce a fatal `http_status:<status>` anomaly even if their
payload matches the schema; HTTP 200 with no rows retains `empty_response`.
The existing weekly report-only workflow discovers all loaded contracts and makes
one request per contract with its dynamically computed call budget.

This endpoint completes another part of Issue #332. Other uncovered endpoints
in the inventory, cross-provider contracts, and production consumer reason
codes remain separate work; this change does not close the Issue.


## Light EOD endpoint contract (#332)

`historical-price-eod-light.v1.json` records five SPY rows returned by one
HTTP 200 `/stable/historical-price-eod/light` GET on 2026-11-06 UTC for
2026-10-26 through 2026-10-30. Only public `symbol`, `date`, `price`, and
`volume` values are retained. The subscription tier was not established;
this observation proves neither free-tier availability nor futures coverage.
HTTP denials and malformed response cases in tests are synthetic.

The sole owner is `news-reaction-failure-analyzer`. Its required fields are
non-null `date` (string) and `price` (int/float); `symbol` and `volume` are
informational. The light endpoint uses `price`. A synthetic rename to `close`
is rejected; `close` is not claimed as a historical provider alias. The
existing generic series helper still supports full-endpoint `close` rows.

The additive field rule `finite: true` requires numeric-only declared types
and rejects NaN, infinity, and integers outside finite float range with fatal
`non_finite_required_field:<field>`. Non-boolean policies or use with nonnumeric
types produce `invalid_contract_rule:<field>:finite`, including on empty bodies.
Existing contracts without this opt-in retain their current behavior. Nullable
fields, if any, still follow their separate nullability rule.

The contract's `date` field opts in to `iso_date: true`, so the canary flags a
row dated `10/30/2026` with `invalid_date_format:date`, matching the consumer.
The consumer additionally checks canonical ISO dates before sorting and strips
any extra `close` field so it cannot override the validated light `price`. Malformed
bodies, rows, or required fields return static `schema_drift:<reason>` errors;
values are not echoed. Information cutoff: a row whose `date` parses as canonical
ISO and is strictly after `as_of` is ignored by validation and dropped before
analysis, so a malformed bar the run would discard cannot change which source is
used. A row whose date cannot be parsed still counts as drift, because it cannot
be placed relative to the cutoff. Non-list bodies and non-object rows are always
drift, and any malformed row dated at or before `as_of` rejects the whole source.
The reason is reported in `run_context.price_attempts` (JSON) and a `Price attempts`
line (Markdown) as a static code: `schema_drift:<reason>`, `http_<NNN>`,
`invalid_json`, `request_exception`, `0 rows`, `no_rows_before_as_of` or `ok`.
Response text and the API key are never emitted. A literal empty list retains
attempt status `0 rows`.
A valid series containing only dates after `as_of` reports
`no_rows_before_as_of`. Both cases advance the source chain; exhausting it
retains `no_price_source` and the existing insufficient-evidence verdict.

The scheduled FMP canary discovers the new contract and adds one GET to its
computed budget. It reuses the fixed recorded SPY window to test shape and
nonemptiness, without holiday-dependent empty windows; it does not measure
current-data freshness. Probe errors remain unmasked by consumer fallbacks.
The existing operational-health versus report-only schema-drift policy is
unchanged. No workflow was dispatched or repository secret configured here.

Issue #332 remains open for other uncovered endpoints/providers, broader
consumer reason codes and remaining operational acceptance.


## Persistent fatal-drift tracking (#659)

`quote.v2` accepts finite `int` or `float` volume. FMP returned float volume in
weekly canaries; the declared clients preserve numeric values. VCP's liquidity
filter compares numeric volume with a threshold, and CANSLIM's new-high calculator
uses a volume ratio. Exhaustion-hammer normalizes via `int(float(volume))`, and
UGS normalizes the numeric value before filtering. These consumers accept float
volume. Contract tests
exercise float propagation through the shared quote clients. Booleans, strings,
null, NaN and infinity remain fatal. The recorded fixture and `recorded_on` date
are historical evidence and are unchanged; this is not a new live capture.

After operational health succeeds, `notify_provider_drift.py --apply` records
fatal anomalies from the canonical FMP report. Drift remains report-only at the
probe step. Healthy/deprecation-only reports make no GitHub calls and do not close
existing tickets. Notification or invalid-report failures fail the job visibly;
the existing health gate fails when no contract returns usable response evidence.
Mixed reports may contain HTTP or transport failures alongside actual drift. The
notifier validates every entry (including status -1), but publishes anomalies only
from HTTP 200 contracts; non-200 error-body shape errors are infrastructure
evidence, not contract drift. Real canonical rename codes (`legacy->canonical`)
are accepted without allowing arbitrary Markdown or workflow-command content.

One tracking issue per `(contract, anomaly code)` is found by exact SHA256 managed
markers, using paginated all-state issue listing (PRs excluded). Only issues
authored by `github-actions[bot]` with user type `Bot` are trusted; copied markers
in other users' issues cannot suppress or redirect notifications. New issues are
assigned to the repository's User owner, so creating a report also notifies a
maintainer. Organization-owned repositories require an explicit notification
policy before this script can create tickets; it fails visibly rather than
silently leaving an unassigned ticket. Repeated new runs add one observation
comment and update the managed region. Maintainer notes outside that region,
labels and assignees are preserved. A new fatal run reopens a closed issue;
retrying the same or an older run preserves manual closure and newer evidence. Healthy runs never auto-close.

Comments precede body updates. If a comment fails, retry can post it; if the body
update fails after a successful comment, retry finds the bot-authored observation marker and
updates without another comment. A failed create with an unknown response can be
retried: the issue listing finds its managed marker. Duplicate tracking markers
or damaged managed regions require manual reconciliation and fail visibly.
Workflow concurrency serializes scheduled and manual runs without cancellation;
do not run multiple manual `--apply` processes concurrently. GitHub may coalesce
queued workflow runs; this is persistent triage, not a lossless event ledger.

The workflow retains top-level `contents: read`; only the trusted canary job gets
`issues: write`. Checkout sets `persist-credentials: false`; the workflow token
is passed as `GH_TOKEN` only to the notification step. Fork guards and explicit
disable behavior are unchanged. The script pins `gh api` to `github.com`, uses
JSON stdin with no shell, and never prints raw API errors, rows or credentials.
Only validated identifiers, counts and a repository-bound run link are published.

Local validation is read-only by default, requires no token and calls no API:

```bash
python3 scripts/notify_provider_drift.py --report reports/fmp-canary-report.json
```

Applying is supported only in Actions with `--apply`, the `github-actions[bot]`
workflow token as `GH_TOKEN`, and `GITHUB_REPOSITORY`/`GITHUB_RUN_ID` (or explicit
`--repository`/`--run-url`). Run URLs must identify an Actions run in the target
repository. For a manual probe, use `workflow_dispatch`; keep direct local runs
read-only. User PATs create user-authored issues that the bot-only trust matcher
intentionally ignores, so they are unsupported for apply and can cause duplicates. Tests use fake API/gh responses only; local green tests
do not establish that a future scheduled notification reached a maintainer.


## CoinGecko universe contract (Issue #332)

`config/provider-contracts/coingecko/coins-markets.v1.json` records a keyless
HTTP-200 `/api/v3/coins/markets` capture of three public rows, projected to the
`id` and `symbol` fields consumed by `crypto-regime-analyzer`. The UTC capture
date is in `recorded_on`. It does not certify the full universe, price history,
BTC dominance, funding, or future API availability. The following section extends
the recorded endpoint checks to global and market_chart; other providers in #332
remain outstanding.

The required string policy `non_blank: true` rejects empty/whitespace-only values
with fatal `blank_required_field:<field>`. It is opt-in, accepts only boolean
policy values and string-only field types, and leaves existing contracts unchanged.
Missing/null/renamed/retyped fields and an empty response remain fatal. The
production universe consumer independently validates the same consumed fields,
rejects unsafe coin IDs before URL/cache use, validates same-day cached rows,
and rejects an empty post-exclusion universe. Invalid inputs never create an
empty-universe cache or a normal regime report. Valid newly-excluded caches
still refresh; a failed refresh preserves their previous bytes. `top_n` must
be a positive integer.

The provider CLI now accepts `--provider coingecko` for canary, summary and
health. Its reviewed path and small fixed string query are allowlisted in
`provider_contracts.py`. The keyless fetch makes exactly one request per contract, with a
30-second timeout, a 2 MiB decompressed-body cap, disabled redirects, response
cleanup, no retries and fixed error codes without raw provider/error contents.
It sends no FMP credential and leaves default FMP and public-CSV behavior intact;
`--provider all` dispatches each provider separately and still requires FMP's key.
Offline `check` validates all recorded contracts without requests installed.

```bash
python3 scripts/check_provider_contracts.py check
python3 scripts/check_provider_contracts.py canary --provider coingecko --max-calls 3 --report reports/coingecko-canary-report.json
```

The weekly read-only `coingecko-contract-canary.yml` workflow uses this three-call
budget, removes stale reports, publishes a JSON artifact and summary, and has a
five-minute job limit. Only the probe step is allowed to fail for schema drift;
the existing operational-health gate remains mandatory and fails on missing,
skipped or unusable response evidence. Nonempty HTTP-200 schema drift remains
report-only, with annotations. The workflow supports manual probes through
`workflow_dispatch` as well as the weekly schedule. The local validation above
did not dispatch an Actions run; scheduled/manual Actions acceptance and live
consumer full-run acceptance remain separate. This slice adds no persistent
notification issue or security certification.


## CoinGecko global and price-series contracts (Issue #332)

The `global.v1.json` and `market-chart.v1.json` records extend the existing
universe contract. Their UTC capture dates and public projected raw responses
are recorded in `response_fixture`; `fixture` holds the exact normalized rows.
The chart fixture retains the final seven unchanged pairs from an observed
366-pair BTC/USD response for `days=365`, including the final live observation.
A seven-pair fixture is not a complete lookback. The official shape references
are [global](https://docs.coingecko.com/reference/crypto-global) and
[market_chart](https://docs.coingecko.com/reference/coins-id-market-chart).
Those pages' Pro examples do not establish keyless entitlement: the actual
keyless HTTP-200 captures are separate evidence and not a future access promise.

`coingecko_payloads.py` is the single stdlib implementation used by the packaged
production consumer and the repository contract probe. The root bridge lazily
loads only that fixed repository-owned file under a unique module name. It does
not load code selected by a contract, response, credential or optional SDK.
Offline `check` normalizes each raw fixture, compares its exact projected rows
with `fixture`, and validates their declared fields.

Global normalization requires `data.market_cap_percentage.btc` to be a finite,
non-bool number in `(0, 100]`; the normalized field is `btc_dominance`.
Chart normalization requires a nonempty `prices` array of exact two-element
pairs, finite positive non-bool timestamps and prices, and strictly increasing
timestamps. Each timestamp is checked before ordering, even in a singleton.
Duplicate/reversed rows are rejected, not sorted/dropped; the consumer returns
prices in original order. There is no resampling, calendar-gap, freshness,
full-lookback, price-accuracy or point-in-time certification.

Invalid live data is rejected before either endpoint's cache write; an invalid
global value cannot append to dominance history. Existing close-only and scalar
caches remain compatible, but null/empty/malformed/nonnumeric/nonfinite cached
values fail explicitly and remain untouched. Close-only caches have no timestamp
evidence and cannot retrospectively prove chronology. A missing cache fetches
normally. Existing optional-component behavior remains: unavailable dominance
is explicitly `data_available: false`, while missing valid BTC history prevents
a normal CLI report. Scoring/weighting formulas are unchanged.

The scheduled/manual CoinGecko workflow now probes all three fixed allowlisted
paths with a three-request budget (no retries). Each request retains its
30-second timeout, disabled redirects, 2 MiB decompressed cap, cleanup and fixed
safe diagnostics. A budget below three refuses before network calls.
`FetchResult.observed_rows`, when supplied, is validated as a nonnegative integer
excluding booleans and is response evidence, not a count of successfully
normalized market observations. Nonempty HTTP-200 malformed global/chart bodies
retain their observed count and a fatal normalization code, so schema drift can
remain report-only. Empty price arrays, null/empty bodies, parse/transport errors
and non-200 responses are unusable acquisition evidence. Every CoinGecko endpoint
must provide nonempty HTTP-200 evidence for `health --provider coingecko` to pass;
a responding endpoint cannot hide another endpoint's outage. The generic
FMP/CSV/`all` health policy is unchanged. Hosted/scheduled acceptance, other
providers and other #332 work remain open; no notification Issue or workflow
was dispatched by these local tests.

## Aftermarket quote slice (Issue #967)

`aftermarket-quote.v1.json` records the public AAPL response returned by the
connected FMP quote tool on 2026-12-08. The tool exposes the response payload,
not raw HTTP status or subscription tier; this is response-shape evidence, not
a direct HTTP or freshness check. The fixture keeps the recorded field names
and types; its numeric values are fictional. Only `bidSize` and `askSize` are optional
observed fields. Required `symbol`, `bidPrice`, `askPrice`, `volume` and
`timestamp` describe the representative AAPL probe. Numeric fields require
finite JSON numbers (integers or floats); missing, null, renamed or wrong-type
required values and an empty probe response are fatal contract anomalies.
This minimum is probe-specific and does not establish all-symbol availability.

The standalone client maps `bidPrice` / `askPrice` to `bid` / `ask`, preserving
legacy aliases only when the canonical key is absent. `price`, `high` and `low`
are absent in the recording and remain `None`; no last-trade price or intraday
range is synthesized from quotes. The Phase 2 pre-market planner does not yet
call this method, so this fixes a client normalization defect without claiming
an observed change to current plan output. A local fixture makes the consumer
regression test runnable without repository-level configuration. Root tests
ensure that fixture agrees with the recorded contract and mutate required
fields to verify the contract/canary drift alarms. The standalone client does
not import or enforce the repository-level contract at runtime.

The canary automatically discovers the new contract: one GET per endpoint,
no retries or slack. Its default FMP budget grows from 11 to 12 requests; an
explicit `--max-calls` below the loaded contract count still refuses before
any network request. The weekly workflow and its configured API key are
unchanged. Direct entitlement has not been verified locally; HTTP denials and
empty responses are reported as anomalies, never counted as successful skips.

Issue #967 is completed by the following two changes, recorded 2026-12-16.

`commitment-of-traders-report` has a recorded contract,
`config/provider-contracts/fmp/commitment-of-traders-report.v1.json`. It was recorded
by a direct HTTP call with `FMP_API_KEY`: HTTP 200, 13 weekly rows for `symbol=ES`,
`from=2026-09-01`, `to=2026-12-01`. The twelve required fields are the eleven fields
`cot-contrarian-detector` reads from report rows, plus `symbol` as the row's identity.
The fixture is the three newest rows, trimmed to those fields. The consumer test is
`skills/cot-contrarian-detector/scripts/tests/test_cot_report_contract.py` and the
root test is `scripts/tests/test_cot_report_provider_contract.py`. The canary
discovers the contract on its own: one GET per endpoint, and the default FMP budget
grows from 12 to 13 requests. The same key returned the data, but its plan tier was
not checked, so the index's Premium+ note is neither confirmed nor refuted. The market
list endpoint `commitment-of-traders-list` is not covered by any contract.

### Plan-gated FMP endpoints (#967)

Three endpoints could not be recorded because the available key is refused. On
2026-12-16 each returned HTTP 402 "Restricted Endpoint ... not available under your
current subscription" for the query shown. No contract, fixture or canary probe is
added for them, because a synthetic fixture would pass as a recording. Their inventory
rows are marked ⛔, and `scripts/tests/test_fmp_endpoint_inventory.py` fails if any
row is ❌ or if a ⛔ endpoint gains a contract file without the row being updated.

| Endpoint | Query probed | Consumer behaviour when refused |
|---|---|---|
| `profile-bulk` | `part=0` | `get_profile_bulk` returns `None` on a non-list or empty answer (`skills/parabolic-short-trade-planner/scripts/fmp_client.py:594`). Nothing under `skills/*/scripts` calls it, so a refusal changes no report. |
| `institutional-ownership/symbol-positions-summary` | `symbol=AAPL&year=2025&quarter=3` | canslim-screener's client sets `_last_error = "plan_gated"` on HTTP 402 (`skills/canslim-screener/scripts/fmp_client.py:276`) and tries four quarters, so a refused key spends four calls per stock. It then tries the v3 holder list, whose failure overwrites `_last_error`, so the recorded reason is not necessarily `plan_gated`, and returns `None`. The I component continues with the Finviz fallback (`skills/canslim-screener/scripts/calculators/institutional_calculator.py:98-106`), and `screen_canslim.py:406-413` records the reason as unavailable for I when no ownership percentage is found. institutional-flow-tracker reads the same endpoint (`skills/institutional-flow-tracker/scripts/track_institutional_flow.py:143`). A refused summary fetch counts the stock as failed, so the run exits 1 with `incomplete_evaluation` (`track_institutional_flow.py:93-94`). |
| `etf/holdings` | `symbol=SPY` | theme-detector's `fetch_theme_data` returns `None`. `_fetch_etf_holdings` logs a warning, records an FMP failure and returns an empty list (`skills/theme-detector/scripts/representative_stock_selector.py:563-565`). After three consecutive failures the FMP source is disabled (`:31`, `:755`), and the selector falls back to `static_stocks` (`:389-391`). |

To replace a ⛔ row with a real contract, the key must be on a plan that serves the
endpoint. Record the live response, add the contract, consumer test and root test as
for `commitment-of-traders-report`, and change the row to ✅.

## Binance funding contract (Issue #966)

`config/provider-contracts/binance/premium-index.v1.json` contracts the USDS-M futures
`GET /fapi/v1/premiumIndex` array read by `crypto-regime-analyzer`
(`binance_payloads.py` `funding_from_response`). Only the two fields the consumer reads
are contracted: `symbol` (non-blank string) and `lastFundingRate` (string in the
documentation; the consumer also accepts int and float). The other documented row
fields appear only in `response_fixture`, which shows the row shape.

The fixture is **not a live recording**. It is built from the official documentation
(https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Mark-Price,
read 2026-12-09) with fictional symbols and rates. The documentation page shows the
single-symbol object and gives no array example, so the array shape is taken from the
consumer and the object schema. A live capture would replace it, so the fixture does
not certify live compatibility.

**Decision: no live probe.** The contract sets `offline_only`, a required reason string
for this provider. A keyless GET from the maintainer's region returned HTTP 451 on
2026-12-05 (#332), and GitHub-hosted US runners are geo-blocked too, so a canary could
only report a regional block, never contract drift. No restriction is bypassed.
`_select_contracts` skips offline-only contracts, so `canary --provider all` and
`health` neither probe nor expect them, and `--provider binance` is not a valid choice.
`check` still validates the contract. Revisit if a permitted runner region or a
different public endpoint becomes available.

`scripts/tests/test_binance_contracts.py` runs the recorded shape through the real
consumer and fails when `symbol` or `lastFundingRate` is renamed or changes type.
Consumer and cache validation remain covered by #960.

## Alpaca contracts (Issue #966)

Three offline-only contracts cover the Alpaca trading-API responses that repository
code parses over HTTP. `contract.offline_only` is a required reason string for this
provider; `_select_contracts` skips such contracts, so `canary --provider all` and
`health` neither probe nor expect them, and `--provider alpaca` is not a valid choice.
`check` still validates them.

| Contract | Endpoint | Consumer | Contracted fields |
|---|---|---|---|
| `alpaca-assets` | `GET /v2/assets/{symbol}` | parabolic-short-trade-planner, `alpaca_inventory_adapter.py` | `shortable` |
| `alpaca-account` | `GET /v2/account` | portfolio-manager, `check_alpaca_connection.py` | `status`, `account_number`, `equity`, `cash`, `buying_power`, `portfolio_value` |
| `alpaca-positions` | `GET /v2/positions` | portfolio-manager, `check_alpaca_connection.py` | `symbol`, `qty`, `avg_entry_price`, `current_price`, `market_value`, `unrealized_pl`, `unrealized_plpc` |

**Decision: no live probe.** Every call needs an account key id and secret. The
contract check never reads, requires or prints them, and neither the scheduled canary
nor GitHub-hosted runners hold Alpaca secrets. Revisit if a paper-account secret is
provisioned under the FMP canary's secret-handling rules.

The fixtures are **not recordings**. They are built from the official documentation
(https://docs.alpaca.markets/reference/get-v2-assets-symbol_or_asset_id,
https://docs.alpaca.markets/reference/getaccount-1 and
https://docs.alpaca.markets/reference/getallopenpositions, all read 2026-12-09) with
fictional values and a fictional account number. Only the fields the consumer code
reads are contracted.

Not contracted: `normalize_alpaca_positions.py` and the portfolio-manager analysis
read positions saved from the Alpaca MCP server, not an HTTP response, so no HTTP
contract applies. The market-data host calls (`/v2/stocks/.../quotes/latest` in
`check_alpaca_connection.py` and `/v2/stocks/{symbol}/bars` in
`alpaca_market_data_adapter.py`) are not covered by this change and stay open.

Borrow fields (#1009): a read-only paper-account check on 2026-12-11 (AAPL, GME, SPY)
returned both the documented `borrow_status` string and a boolean `easy_to_borrow`.
`alpaca_inventory_adapter.py` reads whichever is present. An asset is easy to borrow
only when every present field says so: `borrow_status == "easy_to_borrow"` and
`easy_to_borrow is true`. Disagreeing fields, neither field, or an unknown value fail
closed. Only a JSON boolean `true` counts as `shortable`; a string such as `"false"` is
not shortable. Both borrow fields stay optional in the contract.

`scripts/tests/test_alpaca_contracts.py` runs the documented shapes through the real
consumers and fails when a consumed field is renamed or changes type.

## yfinance download contracts (Issue #966)

yfinance is a Python library, not a REST endpoint, so these contracts describe the
DataFrame layout the consumers read from `yf.download`, not an HTTP response. The
contract files use `path: "yfinance.download"` and put the call arguments in `query`.
`response_fixture` is a split projection of the real frame (`column_levels`,
`columns`, ISO `index`, `data`), produced by `frame_to_payload` in
`scripts/provider_contracts.py`. `fixture` holds the flat per-day, per-symbol rows
(`date`, `symbol`, `open`, `high`, `low`, `close`, `volume`) that `normalize_yfinance`
derives from it. Both were recorded on 2026-12-09 with yfinance 1.8.0, kept to three
trading days and the five consumed price columns, with every numeric value replaced by a fictional value of the same type, because real prices are not redistributed.

Live paths, confirmed in `skills/*/scripts` (non-test code):

| Consumer | Call | Reads | Reached when |
| --- | --- | --- | --- |
| macro-regime-detector `fmp_client.py` `_get_from_yfinance` | `yf.download(sym, start, end, auto_adjust=True)` | `Open/High/Low/Close/Volume` after `droplevel(1)` of `(Price, Ticker)` columns | No FMP key (always), or FMP returns no usable history |
| market-top-detector `fmp_client.py` `_get_hist_from_yfinance` (also `_get_quote_from_yfinance`) | same call | same columns | FMP returns no usable history or quote, for example gated indexes |
| theme-detector `etf_scanner.py` `_get_cached` | `yf.download(sym, period/start/end)` | `Volume` (volume ratio) | No FMP key, or FMP returns no volume |
| theme-detector `etf_scanner.py` `_batch_stock_metrics_yfinance` | `yf.download(list, group_by="ticker", threads=True)` | `data[sym]["Close"/"High"/"Low"]` of `(Ticker, Price)` columns | FMP RSI/range metrics missing for a symbol |

Not contracted: `Ticker(sym).info["trailingPE"]` in theme-detector is a separate
yfinance call. A missing value already degrades to `None` with a warning.

| Endpoint | Layout | Owners |
| --- | --- | --- |
| `download-single` | `(Price, Ticker)`, one symbol (`SPY`) | macro-regime-detector, market-top-detector, theme-detector |
| `download-grouped` | `(Ticker, Price)` with `group_by="ticker"` (`SPY`, `XLK`) | theme-detector |

`normalize_yfinance` fails on swapped or missing column levels, a missing symbol or
price column, an index that is not canonical `YYYY-MM-DD`, ragged data and any
non-numeric, boolean, `None`, NaN or infinite cell. Extra columns such as `Adj Close`
are tolerated. `scripts/tests/test_yfinance_contracts.py` also feeds the recorded
frame, rebuilt as a real pandas DataFrame, through the real consumers, and checks that
a renamed column makes each consumer return `None` or null metrics.

The single-symbol `_get_etf_volume_ratio_yfinance` in theme-detector normalizes
`(Price, Ticker)` columns on a local frame before selecting the Volume Series
(#1008). The cache retains its original columns. Ambiguous multiple/duplicate
Volume columns remain unavailable. The recorded-layout regression in
`test_yfinance_contracts.py` is a passing test; its former strict `xfail` is removed.

Canary: `check_provider_contracts.py canary --provider yfinance` makes one
`yf.download` call per contract (two in total), with `period="5d"`, `interval="1d"`,
`progress=False` and a 10-second timeout. yfinance is imported only inside the probe.
When it is not installed, the run prints a `SKIP` message, writes a report with
`"skipped": {"provider": "yfinance", "reason": "yfinance_not_installed"}` and exits 0,
and `--provider all` drops the yfinance contracts and runs the rest. yfinance needs no
key. No scheduled workflow is added, because Yahoo access from shared CI runners is
unreliable and yfinance is unofficial; the canary is run on demand where the library is
installed. The recording is not a guarantee for other yfinance versions or a future
entitlement.

## FXMacroData calendar contract (Issue #966)

`config/provider-contracts/fxmacrodata/calendar-usd.v1.json` records the keyless
`GET /v1/calendar/usd?limit=3` response read by `fxmacrodata-calendar`
(`fetch_calendar.py`). The capture date is 2026-12-09. `response_fixture` is the
live HTTP-200 body projected to the fields the consumer reads, kept unchanged:
`currency`, `timezone`, the `data_quality` fields it checks or reports, and
`data[].announcement_datetime`, `release` and `market_tier`. Every other provider
field, including source names, URLs and event titles, is omitted. `fixture` holds
the normalized event rows, and the row contract requires an integer
`announcement_datetime`, a non-blank string `release` and an integer `market_tier`.

`normalize_fxmacrodata` in `provider_contracts.py` calls the packaged consumer's own
`_validate_calendar_payload`, loaded from a fixed repository path, so the contract
cannot disagree with the consumer. The probe is keyless, so it accepts
`point_in_time_safe: false` as the consumer does without `FXMACRODATA_API_KEY`. It
rejects every other unsafe or malformed `data_quality` field, a wrong `currency`,
a missing or non-array `data`, an empty calendar and any event with a missing or
mistyped consumed field. `scripts/tests/test_fxmacrodata_contracts.py` fails when
any of those fields is renamed or changes type.

`--provider fxmacrodata` makes exactly one GET with a 30-second timeout, a 2 MiB
decompressed-body cap, disabled redirects, no retries and fixed error codes. It
never reads or sends `FXMACRODATA_API_KEY`. The recording is not a future
entitlement guarantee, and a `limit=3` sample does not certify freshness,
completeness or point-in-time safety. No scheduled workflow is added; the canary is
run on demand.
