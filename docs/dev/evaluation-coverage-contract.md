# Common Trading Data Contract — `evaluation_coverage`

Schema version **1.0**, alongside [data provenance](data-provenance-contract.md).
Source: issue #711. Shared implementation: `scripts/evaluation_coverage.py`;
identical standalone copies ship in VCP Screener, Exposure Coach,
Downtrend Duration Analyzer, Stockbee Momentum Burst Screener,
Stockbee Exhaustion Hammer Screener, Market Breadth Analyzer,
Uptrend Analyzer, CANSLIM Screener, Dividend Growth Pullback Screener,
Earnings Trade Analyzer, PEAD Screener, Value Dividend Screener, Pair Trade Screener,
Stockbee 20% Study, Kanchi Dividend SOP, Parabolic Short Trade Planner,
Theme Detector and US Undervalued Growth Screener.

```json
{
  "evaluation_coverage": {
    "schema_version": "1.0",
    "universe_size": 3,
    "evaluated": 1,
    "not_evaluated": 2,
    "not_evaluated_reasons": {"missing_data": 1, "plan_gated": 1},
    "verdict": "partial"
  }
}
```

Counts are nonnegative integers, never booleans. `evaluated + not_evaluated`
must equal `universe_size`. Each unevaluated member has exactly one terminal
reason; positive reason counts sum to `not_evaluated`. Reasons are extensible.

- `complete`: a nonempty universe with every member evaluated.
- `partial`: some members evaluated and some not evaluated.
- `not_evaluable`: no members evaluated, including an empty universe.

An evaluated member reached a supported terminal screening decision. A valid
filter rejection counts as evaluated; missing evidence never counts as a
negative decision. Coverage describes the declared universe and configured
screen, not provider accuracy, freshness, profitability or point-in-time validity.
Keep `data_provenance` separate; this block does not replace it.

## First producer: cross-sectional VCP screening

VCP counts unique requested symbols. A complete quote rejected by the pre-filter
is evaluated without fetching history. A member passing that filter needs 253
usable stock and benchmark closes (252-session return plus initial close), and
finite positive stock highs/lows and nonnegative volume. This also covers the
200-session moving-average comparison with 22 earlier sessions. Missing or
non-finite observations are not replaced by zero. Calculator logic is unchanged.

Reasons in this slice: `missing_data`, `invalid_data`, `provider_error`,
`plan_gated`, `insufficient_history`, `duplicate_sessions`, `unordered_history`,
`price_bar_gap`, `stale_price_data`, `benchmark_unavailable`, `candidate_limit`
and `analysis_failed`. An observed HTTP 402 survives a later failed legacy
fallback as `plan_gated`; a successful fallback is not a coverage failure.
Only reason codes enter the report, never response bodies or credentials.

A candidate whose newest session is more than 7 calendar days older than the
benchmark's is `stale_price_data`; when the benchmark is the older one, the reason
is `benchmark_unavailable`. This compares the two histories only: a feed that is
old for every symbol is not detected. Universe rows without a text symbol, US
screener rows with an unreadable exchange, price or volume, and symbols that are
unsafe to request count as `invalid_data`. Rows rejected by a readable universe
rule stay outside the universe.

The default candidate cap can leave coverage partial even when all quotes were
fetched. `--top` and output-mode filters do not change evaluation counts.
Historical single-ticker scanning is outside this cross-sectional contract.

JSON carries the block at the top level. Markdown and stdout display evaluated /
total beside the result; incomplete zero-candidate reports say **undetermined**.
Candidate lists in partial reports describe only evaluated members. Exit zero
means reports were generated, not that evaluation was complete.

## Second producer: downtrend duration analysis

The universe is the screener rows kept after `--max-stocks`. A symbol is
evaluated when its history has at least `2 × peak window + 1` usable bars. An
empty or shorter history is `insufficient_history`: no bars is no evidence, not
a negative result. Failures are `rate_limited` (HTTP 429 after its one retry),
`plan_gated` (HTTP 402), `provider_error` (other HTTP statuses and transport
errors) and `invalid_data` (malformed rows). A 429, 401, 402 or 403 stops the
run at that symbol; the rest are `not_requested`. With nothing evaluated by
then, the run exits 1 and writes no report (#821, #822). Duration statistics
describe only evaluated symbols.

## Third producer: momentum burst screening

The universe is the unique requested symbols: the FMP universe rows, the
explicit symbols, or every symbol the offline JSON names, in each supported
shape. Offline, rows that are absent, null or an empty list are
`missing_data`, rows that are not a list or hold no usable bar are
`invalid_data`, and explicit symbols missing from the file are
`missing_data`. List items that are not an object or carry no `symbol` or
`ticker` name no symbol and are skipped. A symbol is evaluated when its bars reach a
screening decision; a filter rejection counts. `stale_price_data`,
`insufficient_history`, `invalid_price_date` (an unparsable bar date) and
`no_completed_price_data` (no bar on or before the expected session) are not
negative decisions, so they are not evaluated.
An empty fetch is `rate_limited` (HTTP 429 or the client's daily-limit stop),
`plan_gated` (HTTP 402), `provider_error` (other HTTP statuses and transport
errors), `missing_data` (the provider answered without rows) or `invalid_data`
(rows with no usable bar). Symbols after an exhausted `--max-api-calls` budget
are `not_requested`. The fetch policy is unchanged. A run with nothing
evaluated still writes both reports with `not_evaluable` coverage instead of
exiting without one.

## Fourth producer: exhaustion hammer screening

The universe and fetch reasons follow the momentum burst producer, offline
input included, and offline `--max-symbols` caps the file's symbols. `insufficient_history` is the screen's only
hard reject that is not a negative decision. This screen has no session
freshness gate, so there is no stale or no-completed-bar reason. A budget stop
during the optional near-close quote fetch makes that symbol and the rest
`not_requested`. A failed quote alone keeps the history bars, as before.

## Fifth and sixth producers: native market breadth and uptrend analysis

These reports combine several inputs rather than screen a cross-section, so the
universe is the declared input set each report names.

Market Breadth Analyzer declares every data row in the fetched detail CSV
(`market_breadth_data.csv`). A row that parses is evaluated; a row skipped for a
missing, malformed or non-finite value is `invalid_data`. `universe_size` counts
the data rows in the CSV body. A transport error, an unparsable body or a
missing required header still exits 1 without a report, because no declared
universe was observed.

Uptrend Analyzer declares the twelve worksheets of the primary timeseries:
`all` plus the eleven sector worksheets. A worksheet is evaluated when its
latest ratio is finite, or when the sector-summary CSV supplies a finite ratio
for it (the same fallback its calculators use). A worksheet row that exists
without a usable ratio is `invalid_data`; an absent worksheet is `missing_data`.

Both reports keep the existing calculator scores and weight handling unchanged.
A `partial` verdict means the composite includes documented neutral defaults for
some inputs: market breadth keeps the six-component weight redistribution it
already had, and uptrend still scores a missing component at its full weight.
Markdown prints evaluated / total beside the composite and names the reasons; a
missing member may change the conclusion. Consumers that read the block treat
`partial` and `not_evaluable` as incomplete input.

## Seventh producer: CANSLIM screening

The universe is the unique requested symbols: the `--universe` list or the
default S&P 500 list, cut to `--max-candidates`, before `--top`. A symbol is
evaluated when its configured required components have usable evidence. Merely
reaching the ranking is insufficient: historical scoring and ranking behavior
is preserved, so displayed rows can retain fallback scores. Each row's
`evaluation_unavailable` maps unavailable C/A/N/S/L/I/M components to reasons.

A failed fetch immediately records `rate_limited` (HTTP 429 or daily-limit
stop), `plan_gated` (HTTP 402), `provider_error` (other HTTP/transport failures),
`missing_data` (no rows) or `invalid_data` (unusable payload). Calculator errors
for missing/insufficient evidence use `missing_data`, without reusing a stale
client error. Measured annual nonpositive EPS remains an evaluated rejection.
Missing market history affects M for every symbol; L requires a usable relative
benchmark path, named in `l_component.rs_scoring_path` (`weighted_relative` or
`legacy_relative`). A benchmark shorter than every period window still gives a
365-day benchmark return, but L is then scored on the absolute fallback and stays
unavailable. Explicit `--disable-rs` excludes L from the required set.
Successful supported Finviz ownership recovery counts as available I evidence;
unavailable ownership does not. A symbol with several unavailable components
contributes one reason, the first in C/A/N/S/L/I/M order. A missing profile or
quote uses that failed fetch's reason instead. RS price-gap exclusions and
analysis exceptions remain `invalid_data`.

For I, a returned 13F summary needs a nonnegative whole-number holder count.
An absent or null count is `missing_data`. A malformed count is `invalid_data`
even when the names page is empty. The ranking uses a 0-point placeholder.
The report retains ownership and lists confirmed names in `i_component.top_holder_names`.
A measured zero with an empty holder page is valid. Without an FMP summary,
supported Finviz-only recovery retains its ownership score and reports a null count.

N needs measured current volume and a positive finite reference average. When a
valid quote average is absent, it shares S's 90-bar history and averages 50 bars
after excluding the newest bar. An unusable reference makes N unavailable, not a
measured non-breakout. A failed history fetch retains its acquisition reason
only when N depends on that history; bad current quote volume is missing data.
A needs usable revenue in all four years and a positive starting revenue for
its buyback check. Missing revenue leaves an EPS-only fallback score without a
buyback penalty and makes A unavailable. Measured annual nonpositive EPS still
terminates as an evaluated rejection. Ending-zero revenue is a measured -100%
revenue CAGR; a zero starting denominator is unavailable, never a fabricated 0%.

Two runs still exit 1 without a report: a failed ^GSPC quote (or unusable market
price), and no ranked stock while some stock had RS price gaps (#796).
Otherwise both reports are written. Markdown prints evaluated / total beside
**Stocks Analyzed** and says incomplete results are undetermined, explicitly
warning that ranked rows may retain fallback scores.

## Eighth producer: dividend growth pullback screening

The universe contains the FINVIZ pre-screen symbols or the FMP company-screener
candidates after `--max-candidates`. Rows without a symbol name no member.
A rejection based on a measured threshold counts as evaluated. A qualifying
symbol needs both growth and key metrics to count as evaluated.

- Dividend growth needs a finite three-year CAGR over four consecutive completed
  calendar years of regular cash. Malformed payments are `invalid_data`, an empty
  eligible history is `missing_data`, and fewer than four eligible years (or no
  four consecutive years) are `insufficient_history`; none of these is a measured
  rejection. A finite CAGR below `--min-div-growth` is a measured rejection.
  Four consecutive eligible years whose CAGR is not finite (overflow) are
  `invalid_data`.
- Exit-code consequence: a zero-result run that includes a `missing_data` or
  `insufficient_history` dividend symbol exits 1 with `incomplete_evaluation`
  instead of exit 0. This is not a provider failure; the screener cannot tell a
  non-payer from a missing response. FMP-only mode has no dividend pre-filter,
  so non-payers are common there and such runs usually report partial coverage;
  `--use-finviz` pre-filters on yield and dividend growth. With
  `--min-div-growth 0`, a 0.0% CAGR passes the dividend gate.
- Growth uses the first four annual income statements in their original order.
  A non-object in those four positions is `invalid_data`. An older row cannot
  replace it, and that window cannot trigger a growth rejection. The first and
  fourth rows need numeric `revenue` and `eps`. A reported nonpositive value
  still counts as measured even when the screen cannot compute a CAGR.
- Key metrics need finite `roe`, `netProfitMargin`, `peRatio` and `pbRatio` in the
  latest row. The percentage conversions must also be finite. Missing or null
  inputs count as `missing_data`, and unusable values count as `invalid_data`.

Each other symbol gets the reason recorded where its analysis stopped. A failed
fetch is `rate_limited` (the client's rate-limit stop), `provider_error` (HTTP
or transport failure, or a symbol the endpoint breaker skipped), `plan_gated`
(the plan-restriction wording the screener already recognizes, such as HTTP
402), `invalid_data` (malformed JSON or an unusable response shape) or
`missing_data` (no rows). A FINVIZ symbol without a usable quote takes its quote
fetch's reason. A missing price is `missing_data` and a nonpositive or
non-finite one is `invalid_data`; malformed dividend payments and unusable
closes for RSI are `invalid_data`; fewer than 20 price rows, fewer than four
dividend years or fewer than four income statements are `insufficient_history`;
a financial-health check with no
measured failure takes the balance-sheet fetch's reason, else `missing_data`.
When the rate limit stops the run, the current symbol and every later one are
`rate_limited`.

Qualified rows keep their scores and ranking rules even when evidence is
incomplete. The row's `evaluation_unavailable` maps `revenue_eps_growth` and
`key_metrics` to the reasons for any gaps. If both are unavailable, the report
shows both, and the summary counts the symbol once under the growth reason.

JSON carries the coverage block at the top level. Markdown and the closing
console summary show evaluated / total under the qualified count. An empty
report with incomplete coverage says the result is **undetermined**. Existing
plan-restricted exits without a report, `ZERO_RESULT_REASON` codes and exit
codes are unchanged.

## Ninth producer: earnings trade analysis

`earnings-trade-analyzer` counts each named symbol in the earnings calendar
once, before profile filters and the history budget. A measured market cap,
exchange, minimum gap or entry rejection counts as evaluated. A ranked result
needs usable data for all five factors to count as evaluated. For example,
a stock with a fallback MA200 score can still appear in the rankings. Its
`evaluation_unavailable` identifies the affected components, and only the first
unavailable component contributes a reason to the symbol counts. A missing
batch profile is `missing_data` because a batch error cannot be attributed to
an individual ticker.

## Tenth producer: post-earnings drift screening

`pead-screener` measures the price-history stage. Mode A starts with unique
symbols passing the market cap filter. Mode B starts with validated records
passing the grade filter. Two earnings events for one symbol count separately.
Consult the upstream report for coverage of earlier filters. A measured
Mode A minimum-gap rejection or a completed analysis counts as evaluated.
Mode B needs at least one bar after the event. An earnings-day close suffices
for a pre-market announcement. After-hours and unknown timing require a
later bar, otherwise the record counts as `insufficient_history`.

Both producers count the universe before history budget trimming and before
`--top`. Unrequested histories count as `not_requested`. A requested history
can be unavailable due to `rate_limited`, `plan_gated`, `provider_error`,
`missing_data`, `invalid_data` or `insufficient_history`. Budget status alone
cannot establish complete coverage. Markdown and console summaries show
evaluated / total and label empty results with incomplete coverage as
**undetermined**. Existing no-report exits and `ZERO_RESULT_REASON` codes
remain unchanged, including when no usable gap can be evaluated within a
truncated budget.

## Eleventh producer: value dividend screening

FMP-only screening declares the unique named non-ETF/non-fund symbols in the
observed company-screener response, before yield/valuation gates and the
candidate cap. FINVIZ mode declares every requested unique pre-screen symbol
before quote enrichment; earlier FINVIZ rejections are outside that universe.
Unnamed rows name no member. A failed or empty universe has zero observed
members and `not_evaluable` coverage; no symbol is invented to represent a
failed universe request.
FINVIZ quote enrichment must identify the requested symbol. A missing or
mismatched quote symbol leaves that requested member `invalid_data`. Compare
symbols after trimming whitespace and uppercasing. Reject the row before
profile, ratio or financial requests so it cannot occupy a ranked slot.
Duplicate rows do not create additional members. A supported terminal decision
is retained instead of being overwritten by later duplicate failures or cap
omissions.

A measured yield or P/E/P/B rejection counts as evaluated without requiring
irrelevant downstream scoring data. Other supported terminal rejections need
usable observations for the actual rejecting criterion: finite computed
dividend CAGR, yield, revenue/EPS trend or dividend volatility. Empty dividend
history, unavailable cadence, missing EPS/revenue and short income history are
not measured negative decisions. A qualifying/ranked symbol needs usable
required growth, RSI, valuation, dividend stability, sustainability,
financial-health and quality evidence. Rows and fallback scores remain
unchanged when that evidence is incomplete; ranking alone does not establish
evaluation.

Both screening modes require finite observed P/E and P/B for complete
coverage. A successful FINVIZ pre-screen does not establish the ratios FMP
reports. Missing valuation evidence therefore marks a retained row unavailable
without removing it or changing its score. REIT classification uses an explicit
boolean `isReit` or usable `industry` already present on the candidate; a
Real Estate sector alone does not establish that branch. Missing classification
is `missing_data`, an unusable type is `invalid_data`, and a failed redundant
profile lookup does not invalidate classification already supported by the
candidate. The coverage change does not copy new profile flags into the row or
change the existing branch selection.

A REIT's sustainability bonus uses the supported cash-flow `netIncome` plus
`depreciationAndAmortization` FFO calculation and observed `dividendsPaid` with
a usable finite payout. FCF inputs (`operatingCashFlow` and
`capitalExpenditure`) are informational there; non-REIT income-statement
`netIncome` is not required by that branch. Separate components still require
the fields they consume, including income-statement `netIncome` for quality.
A measured failed condition can
establish a zero binary bonus; missing inputs cannot. Independent additive
quality-score components each require their own usable evidence.
Observed zero `dividendsPaid` is the calculator's `NO_DIVIDEND` outcome: no
sustainability bonus is awarded without requiring unused FFO/FCF inputs.

Each fetch's failure reason is captured before another request clears the
client state. A later successful fetch of the same required component can
resolve its failure; an unrelated success cannot. Missing inputs count as
`missing_data`, malformed or non-finite inputs as `invalid_data`, and required
but short history as `insufficient_history`. Acquisition failures retain
`rate_limited`, `plan_gated` or `provider_error`, including endpoint-breaker
skips. Eligible symbols omitted by `--max-candidates` count as
`candidate_limit`. A rate stop gives the current member `rate_limited` and
unstarted members `not_requested`; it does not overwrite a prior terminal
decision or a candidate-limit outcome. Every symbol contributes at most one
terminal reason. Only reason codes enter reports, never provider diagnostics.

JSON reports carry the block at the top level; row
`evaluation_unavailable` maps unavailable required components to reasons. A
symbol with several gaps counts once in the coverage summary, using the first
unavailable component in this fixed order: `valuation`, `rsi`,
`dividend_growth`, `dividend_yield`, `revenue_growth`, `eps_growth`, `dividend_stability`,
`reit_classification`, `sustainability`, `financial_health`, `quality`. The
console prints evaluated / total, verdict and reason counts beside the result count.
`--top` and the RSI output preference do not change evaluation counts.

Legacy zero-result/plan/credential exits still write no report and retain their
`ZERO_RESULT_REASON` and exit behavior. The screener records coverage in run
statistics and the console on screening return/error paths instead. Incomplete
zero results say **undetermined**. An empty dividend history (`missing_data`),
fewer than four consecutive eligible dividend years (`insufficient_history`)
or a non-finite CAGR is not a measured decision, so an FMP-only run whose
candidates never reach a measured dividend CAGR (or another terminal
threshold) ends with incomplete coverage and `ZERO_RESULT_REASON=incomplete_evaluation`
(exit 1) instead of `all_candidates_rejected` (exit 0). A finite CAGR below 4%
remains a measured rejection. Exit zero now requires every expected symbol to
have a terminal decision and is still not proof of complete coverage for
omitted symbols. Nonempty JSON contains the block; no empty JSON artifact or
native Markdown writer is added by this slice.

Markdown is produced through the skill instructions and existing report
template. It shows supplied evaluated / total and verdict beside **Total
Results**, lists unavailable reasons and identifies ranked rows retaining
fallback scores. If the coverage block is absent in legacy input, it says
**not reported / unknown** rather than deriving counts or a verdict from rows,
scores or an exit code. Coverage and provenance remain separate; neither this
block nor a displayed row certifies provider accuracy or future performance.

## Twelfth producer: pair screening

`pair-trade-screener/scripts/find_pairs.py` counts unordered pairs among
distinct symbols in the custom list or the active, named sector rows returned
by the screener, before the history filter. For N symbols the denominator is
N × (N − 1) / 2. The first occurrence determines leg order. The separate
`analyze_spread.py` command analyzes one named spread without producing a screen.

A pair is evaluated if finite correlation rejects it at the configured threshold,
or the hedge fit and ADF test produce a valid decision. Half-life and z-score
are optional diagnostics after that decision. Inadequate overlap (under 100
aligned finite observations), undefined statistics or a failed test count as
`analysis_failed`. A leg with fewer than 250 fetched rows is
`insufficient_history`. No series after the provider fallback chain is
`provider_error`, or `rate_limited` when the daily limit stops the batch.
Subsequent skipped symbols are `not_requested`. For two unavailable legs,
only the first in request order assigns the pair's reason.

JSON carries the block at the top level. The existing `metadata.total_pairs`
counts returned rows. The CLI summary and Markdown report instructions show
evaluated / total and the verdict alongside the match count. Incomplete empty
screens are **undetermined** and exit 1. Nonempty partial results remain usable
for the evaluated subset. Fewer than two usable histories produces a JSON
coverage line on stdout and exits 1 without writing a file. A failed sector
lookup exits before a symbol universe is known, with a reason on stderr.

## Thirteenth producer: Stockbee 20% study scanning

`stockbee-20pct-study/scripts/run_20pct_study.py scan` counts the declared
universe once per symbol: the symbols the offline `--prices-json` file names
(including entries without usable rows), the explicit `--symbols`, or the
filtered `--fmp-universe` rows. `enrich`, `update-outcomes`, `summarize` and
`backfill` consume recorded events rather than a screening universe and do not
emit the block.

A symbol is evaluated when it reaches a scan decision: an event, a threshold,
price or dollar-volume rejection, or `insufficient_lookback`. Short histories
stay legitimate decisions under this skill's documented zero-result contract.
An offline null or empty list and an empty FMP list are `missing_data`.
Malformed offline entries and nonempty histories without a valid bar are
`invalid_data`. A failed FMP fetch or a non-list response is `provider_error`. A
symbol with no bar on or before `--as-of` is `no_completed_price_data`.
`--fmp-universe` history failures and `no_as_of_bar` were already counted by
`explain_empty_scan`; coverage now gives the same split by symbol.

JSON carries the block at the top level. Markdown and stdout show evaluated / total
and the reasons for unevaluated symbols. A zero-event run with `partial` or
`not_evaluable` coverage says **undetermined**. `scan --fmp-universe` still
emits its single `ZERO_RESULT_REASON=<code>` line: `incomplete_evaluation`
when the coverage verdict is not `complete`, `no_20pct_events` when it is.
`--prices-json` and `--symbols` runs keep exit 0 and emit no `ZERO_RESULT_REASON` line.

## Fourteenth producer: Kanchi dividend entry signals

`kanchi-dividend-sop/scripts/build_entry_signals.py` counts the distinct tickers
from `--tickers` or `--input`. `build_sop_plan.py` renders a plan template without
market data and does not emit the block.

A ticker is evaluated when Step 1 rejects it (`FAIL`) on measured evidence, or
when Step 5 computes `TRIGGERED` or `WAIT` from a usable price and a buy target.
A below-floor rejection needs a finite positive price; a cut, suspension or
variable policy needs only the dividend rows. A confirmed empty dividend list
rejects a ticker that has a quote or a profile. Without either, the provider does
not know the symbol and the ticker is not evaluated. Without `--yield-floor`
Step 1 is off, so only the Step 5 signal or a confirmed empty list decides.

Every other ticker gets one reason, from the first input that stopped it in this
order: dividends, quote, five-year yield history. Failed requests are
`plan_gated` (HTTP 402), `rate_limited` or `provider_error`. An empty response is
`missing_data`; an unreadable one, or a price that is not finite and positive, is
`invalid_data`. Too few regular payments, or less than five years of prices or
dividends, is `insufficient_history`. So are closes that end before the window
does, or that leave too many months without a month-end price.
`split_basis_unverified` and `latest_dividend_unconfirmed` keep the names the row
already uses. A payment history without a cadence is `analysis_failed`, and so is
one that gives too few usable months although the prices are there. Rows supplied through
`--yield-history-json` replace the fetched ones, so their requests do not count.

Payout safety and the event scan are not part of the count. FMP does not provide
adjusted EPS, so counting them would leave every run incomplete. Their gaps stay
on the row as `pre_order_blockers`, and `complete` coverage does not make a row
`order_ready`.

A row whose quote is from another day than `--as-of` (`price_date_mismatch`)
counts as evaluated: its signal is computed from that price, and the row keeps the
flag. Coverage says that a decision was reached, not that the price is current.

JSON carries the block at the top level, and an unevaluated row names its reason
in `not_evaluated_reason`. The CSV has the same column and repeats the run verdict
on every row as `coverage_verdict`. Markdown and stdout show evaluated / total, the verdict
and the reasons beside the ticker count. An incomplete run without a `TRIGGERED`
ticker says **undetermined**. Exit codes are unchanged: exit zero means the
reports were written.

## Fifteenth producer: parabolic short screening

`parabolic-short-trade-planner/scripts/screen_parabolic.py` counts the
distinct declared symbols once: the resolved live universe (S&P 500
constituents or the first CSV column) or the dry-run fixture's `ticker`
entries. Empty names are not members. Both modes (`safe_largecap`,
`classic_qm`) use the same universe and evaluation rules; only thresholds
differ.

A symbol is evaluated when usable bars reach a candidate score or a
measured rejection by invalidation rules or the ROC, extension and ATR
thresholds. `--watch-min-grade` and `--top` run after evaluation and do not
change coverage. Fewer than 21 usable bars or an undefined ATR is
`insufficient_history`; a dry-run symbol with no bar on or before `--as-of`
is also `insufficient_history`, and one with a malformed history row is
`invalid_data`.

Live price-history failures are classified immediately after the fetch:
`rate_limited` (the client stopped on its daily limit), `plan_gated` (HTTP
402 or a plan-related 403 recognized by the screener), `provider_error`
(`None` payload), `missing_data` (empty payload, empty history, or valid rows
only after `--as-of`), `invalid_data` (non-dict payload, missing or
non-list history, or any row that is not an object or has no usable date),
or `stale_price_data` (the latest bar is older than the last XNYS session
before the run date; live only). Usable bars take precedence over
a lingering client rate-limit flag, for example from cache. Symbols never
attempted because `--max-api-calls` stopped the loop are `not_requested`.
The existing live fail-closed paths still write no report when every
attempted price fetch fails.

A live profile fetch returning `None` is `provider_error`; an empty dict or
list is `missing_data`; a non-empty non-dict is `invalid_data` (or
`rate_limited` / `plan_gated` from client state). A dry-run candidate with no
profile (`None` or an empty dict) is `missing_data`; a non-empty non-dict
profile is `invalid_data`. A candidate that would have applied the
profile-derived market-cap or listing-age rules but lacks profile evidence
stays in `candidates` with `evaluation_unavailable.profile` set to that
reason and counts as not evaluated. A rejected symbol decided on measured
criteria that do not need the profile (price, earnings, ADV/liquidity, ROC,
extension or ATR) remains evaluated. A successful profile without optional
fields such as `days_listed_actual` keeps the screener's existing skip
behavior and is evaluated.

Duplicate symbols count once. An evaluated result replaces an unevaluated
reason; an evaluated result is never overwritten by a later unevaluated
attempt; the first evaluated result and the first unevaluated reason are
kept. Profile failures are recorded per attempt through the same rules, not
by overwriting a symbol's valid evaluation.

JSON carries the block at the top level. Markdown and stdout show
evaluated / total and the verdict with reason counts; an empty report whose
verdict is `partial` or `not_evaluable` says **undetermined**. Candidate rows
with missing profile evidence carry `evaluation_unavailable.profile`.
`data_quality` keeps its legacy attempted / price-fetch-failure meaning and is
not the coverage verdict. Coverage does not change `ZERO_RESULT_REASON` codes
or exit behavior, including when a profile-failed candidate is later
removed by `--watch-min-grade` or `--top`.

## Sixteenth producer: theme detection

`theme-detector/scripts/theme_detector.py` combines several inputs, so its
universe is the declared input set, like Uptrend Analyzer: every industry FINVIZ
names, plus every theme selected for scoring. Themes cut by `--max-themes` are
outside the universe. That cut is a configured cap applied before scoring, and
`metadata.data_sources.theme_selection` records both counts. Its priority can use
ETF volume, so a failed ETF fetch can change which themes are selected.

An industry is evaluated when its 1W, 1M, 3M and 6M returns are finite. An empty
one is `missing_data` and a non-finite one is `invalid_data`. Such an industry is
left out of outlier capping, ranking and theme matching. Industries that FINVIZ
Elite lists without any value count as `missing_data` too.

A theme is evaluated when every input that applies to it is available:

- `volume_intensity`: at least one proxy ETF has volume data. Applies to themes
  with proxy ETFs.
- `uptrend_signal`: every known sector of the theme has an uptrend ratio.
- `stock_metrics`: at least one representative stock has an RSI and at least one
  has a 52-week distance. Applies when the theme has representative stocks or
  `--dynamic-stocks` is on.

A theme with no proxy ETF, no expected stocks and no industry mapped to a sector
has no applicable input, so its industry returns alone make it evaluated.

One delisted static ticker or closed ETF therefore does not make every run
partial. Unavailable inputs are `missing_data`, because the scanner does not
report why a fetch failed; the uptrend input is `provider_error` when the whole
sector fetch failed. The theme row maps each one in `evaluation_unavailable`, and
only the first contributes to the counts. Valuation is not required, since a
missing P/E can be a real result. Scan hits and narrative scores are optional.
Stale uptrend data stays in the `data_quality` flags.

Scores and ranks are unchanged, so an unevaluated theme keeps its fallback heat.
If only the ETF, stock and uptrend fetches fail, the industries are still
evaluated and the verdict is `partial`. Markdown and stderr therefore show the
industry and theme counts separately beside evaluated / total. If no industry has
usable returns, the verdict is `not_evaluable`. An empty report with incomplete
coverage says **undetermined**. FINVIZ returning no industries still exits 1
without a report.

## Seventeenth producer: US undervalued growth screening

`us-undervalued-growth-screener` builds the block in `scripts/screen_coverage.py`
for both the bounded `discover` stage and `screen-full-snapshot`. The universe is
every named symbol in the retrieved listing universe, plus common stocks the
provider returned without a price or market cap, which are `missing_data`.
Other listings the provider did not return are outside it. In `discover`, each
failed screener request adds one `universe_fetch_failed` member, because the
number of stocks behind it is unknown, and `listing_enumeration_verified` is
false. Snapshot collection stops instead of freezing such a universe.

A symbol is evaluated when measured evidence decided it: a listing exclusion, a
measured estimate rejection such as non-positive FY1 EPS, growth and forward P/E
outside every research lane, a measured hard filter, or a pool decision with a
usable FCF yield. `deferred_by_budget` is evaluated, because it ranks measured
candidates. Otherwise the first matching reason applies:

- `not_requested`: outside the bounded estimate seed, or a lane member whose
  liquidity or FCF was never requested.
- `plan_gated`, `rate_limited`, `provider_error`, `invalid_data`: the estimate
  request failed. The reason comes from the client's last recorded failure.
- `missing_data`, `insufficient_history`: listing, estimate, growth, liquidity
  or FCF evidence is absent or too short.
- `invalid_data`: the estimate series, price or units contradict each other.
- `unit_reconciliation_required`, `sector_metrics_unavailable`: the generic
  ratios are not usable for this issuer.
- `candidate_limit`: a liquid lane member cut by the provider pool cap.

The block is at the top level of `broad-screen-audit.json`, `run-summary.json`
(also printed to stdout) and the final report JSON. Final Markdown shows
evaluated / total and the reasons, or "not reported" for an older audit. With no
selected candidate and incomplete coverage it says **undetermined**. A bounded
run normally is `partial`. Existing statuses, `ZERO_RESULT_REASON` codes and exit
codes are unchanged, so exit 0 can accompany incomplete coverage. A
`screen-full-snapshot` run stopped by the call budget during packet generation
carries no block. A `discover` run stopped there leaves its earlier audit file,
with the block, but no `run-summary.json`.

## Consumers and replay

Exposure Coach excludes declared `partial`, `not_evaluable` or malformed coverage
as missing input. It does not copy the supplied score or regime label, count the
input toward confidence, or use rejected raw sector/flow context for bias.
Warnings go to stderr; normal missing-input diagnostics and haircuts apply.
Legacy reports without this block remain supported, without a coverage guarantee.
VCP is not added as a new Exposure Coach input.

The existing replay artifact gate validates any present top-level block on
canonical JSON/YAML at producer, consumer and publication boundaries. Malformed
accounting fails before replacing published output; valid unavailable coverage
reaches the native consumer and is excluded there. Market-regime replay accepts
the optional field for progressive adoption. Regression fixtures exercise that
handoff; the remaining screeners are follow-up slices of #711, not claimed
implemented here.

## Replay proof of downstream handling

`scripts/tests/test_workflow_replay_market_regime.py` replays `market-regime-daily`
with a breadth fixture carrying a `not_evaluable` `evaluation_coverage`. The
replay harness validates the block and writes it into the handoff artifact;
Exposure Coach then lists the input as missing, omits its score, keeps
confidence `LOW` and never returns `NEW_ENTRY_ALLOWED`. A `complete` block keeps
the score.
