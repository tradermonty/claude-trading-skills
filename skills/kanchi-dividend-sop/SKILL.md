---
name: kanchi-dividend-sop
description: Convert Kanchi-style dividend investing into a repeatable US-stock operating procedure. Use when users ask for かんち式配当投資, dividend screening, dividend growth quality checks, PERxPBR adaptation for US sectors, pullback limit-order planning, or one-page stock memo creation. Covers screening, deep dive, entry planning, and post-purchase monitoring cadence.
---

# Kanchi Dividend Sop

## Overview

Implement Kanchi's 5-step method as a deterministic workflow for US dividend investing.
Prioritize safety and repeatability over aggressive yield chasing.

## When to Use

Use this skill when the user needs:
- Kanchi-style dividend stock selection adapted for US equities.
- A repeatable screening and pullback-entry process instead of ad-hoc picks.
- One-page underwriting memos with explicit invalidation conditions.
- A handoff package for monitoring and tax/account-location workflows.

## Prerequisites

### API Key Setup

The entry signal script requires FMP API access:

```bash
export FMP_API_KEY=your_api_key_here
```

### Input Sources

Prepare one of the following inputs before running the workflow:
1. Output from `skills/value-dividend-screener/scripts/screen_dividend_stocks.py`.
2. Output from `skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py`.
3. User-provided ticker list (broker export or manual list).

#### Expected JSON Input Format

When using `--input`, provide JSON in one of these formats:

```json
{
  "profile": "balanced",
  "candidates": [
    {"ticker": "JNJ", "bucket": "core"},
    {"ticker": "O", "bucket": "satellite"}
  ]
}
```

Or simplified:

```json
{
  "tickers": ["JNJ", "PG", "KO"]
}
```

The optional `value-dividend-screener` and
`dividend-growth-pullback-screener` handoffs use `stocks[].symbol`.
Both `build_sop_plan.py --input` and `build_entry_signals.py --input`
accept that shape directly, as well as the native `candidates[].ticker` and
`tickers[]` shapes above.

For deterministic artifact generation, provide tickers to:

```bash
python3 skills/kanchi-dividend-sop/scripts/build_sop_plan.py \
  --tickers "JNJ,PG,KO" \
  --output-dir reports/
```

For Step 5 entry timing artifacts. **`--yield-floor` is mandatory** — it is
the Step-1 yield gate; without it every row fail-safes to `STEP1-RECHECK`
(a row can never reach a PASS tier without Step 1). Pass `--profile` /
`--safety-bias` for run_context, and `--events-json` for the Step 4b scan
(absent ⇒ every row is treated as `SKIPPED` and a TRIGGERED name is capped
to `HOLD-REVIEW` — never silently clean):

```bash
python3 skills/kanchi-dividend-sop/scripts/build_entry_signals.py \
  --tickers "JNJ,PG,KO" \
  --alpha-pp 0.5 \
  --yield-floor 3.0 \
  --profile balanced --safety-bias medium \
  --events-json reports/kanchi_events_2026-05-17.json \
  --output-dir reports/
```

The Step 5 buy target uses a **regular-only 5-year average yield rebuilt from
dividend rows and daily closes** (issue #834), never the provider annual
`dividendYield` ratios, which bundle specials. Per ticker the script fetches
`/stable/historical-price-eod/full` and `/stable/splits`, then averages
`latest_declared_annualized / close` at the last trading day of each of the 60
months ending with the last completed month (method
`month_end_60_regular_only_v1`; split-adjusted `close`, never adjusted-close
fields). A month is dropped when the regular dividend cannot be proven: irregular
cadence, variable policy, a gap between the last two regular pays outside
0.5-1.5x the cadence, or an FMP `frequency` that disagrees with the inferred
cadence (frequency switches, prorated stubs). The average is **withheld** when
price or dividend history is shorter than 5 years, when fewer than 90% of the 60
months validate, when the last window month has no price, or when the split history
is unknown (fetch failed) or any split is dated on or after the window start
(including after the window end) and any dividend row lacks a positive
`adjDividend`. Specials are classified once on the full history as of the run
date (an unlabelled 1.5-3x spike that later reverts is excluded everywhere);
only "was it declared by that month" stays point-in-time. An observation price
must fall in the last 7 calendar days of its month. A month is also dropped when
the dividend stream looks suspended at that date (stale pre-suspension amount) or
when its latest payment has a non-cadence FMP `frequency` such as `Irregular`.
**Cut rule:** after a dividend cut the point-in-time declared rate is kept for
later months and the reason `cut_in_window` is recorded; it does not withhold the
average by itself. FMP rows with `frequency: Special` are labelled `special`;
`Irregular` is not special. **Raise confirmation:** a regular payment L is
unconfirmed when L is more than 25% above M (`REGULAR_YIELD_RAISE_CONFIRM_PCT`)
and fewer than 2 consecutive regular payments equal L. M is the median of the
regular payments before that run, over the trailing window of max(pays per year, 8)
payments. A genuine raise is therefore unconfirmed at its first payment and
confirmed at the second; a raise of 25% or less is never withheld. An
observation whose latest used payment is unconfirmed is invalid. If the CURRENT
latest regular payment is `Irregular` or unconfirmed, the target is withheld with
`latest_dividend_unconfirmed` (also a `pre_order_blockers` entry). Known
limitation: a combined regular-plus-special row less than 25% above the regular
level inside the history cannot be detected from data alone; correct it with
`kind: combined`. A withheld average keeps the existing
`regular_only_average_unavailable` / `regular_dividend_unavailable` behavior and
lists the reasons in `notes` as `yield_history:<reason>`. Each row carries a
`yield_history` summary (status, window, coverage, method, source); the CSV adds
`yield_history_status`, `yield_window_start`, `yield_window_end`,
`yield_coverage_ratio` and `yield_method`. In the summary,
`price_coverage_ratio` is the share of window months with a usable month-end
price, so a low `coverage_ratio` beside a full price ratio points at the payments.

When FMP rows are wrong or incomplete, supply verified rows with
`--yield-history-json`. Supplied data for a ticker replaces the fetched dividend,
price and split rows for that ticker, including the dividend history that feeds
the current numerator. Each ticker needs `price_basis` set to `split_adjusted` and
a `splits` list (empty is allowed). A bare average number is never accepted:

```json
{"NNN": {"source": "Issuer dividend history + exchange closes, retrieved 2026-11-20",
  "price_basis": "split_adjusted",
  "dividends": [{"date": "2026-09-15", "dividend": 0.60},
    {"date": "2025-09-15", "dividend": 0.95, "kind": "special",
     "kind_source": "Issuer press release 2025-08-30"}],
  "prices": [{"date": "2026-10-30", "close": 41.2}],
  "splits": []}}
```

A dividend row may carry `kind` of `special` (excluded from the regular stream),
`exclude` (dropped, for stubs) or `combined` (a regular plus special payment in
one row: set `regular_amount`, a positive number below `dividend`, which becomes
the row's amount, with `adjDividend` scaled by the same ratio). `kind` requires a
non-empty `kind_source`, and a row labelled or marked Special without a `kind` is
rejected. Invalid input (bad or duplicate-key JSON, empty `source`, missing
`price_basis` or `splits`, non-positive or non-finite `close`, unparsable dates,
`kind` without `kind_source`) exits with code 2 before any provider call; dividend
dates are normalized to YYYY-MM-DD. Tickers in the file that are not in the run
print a warning on stderr. Supplied dividend rows should carry `adjDividend` when
a split falls on or after the window start.

## Workflow

### 1) Define mandate before screening

Collect and lock the parameters first:
- Objective: current cash income vs dividend growth.
- Max positions and position-size cap.
- Allowed instruments: stock only, or include REIT/BDC/ETF.
- Preferred account type context: taxable vs IRA-like accounts.

Load `references/default-thresholds.md` and apply baseline
settings unless the user overrides.

### 2) Build the investable universe

Start with a quality-biased universe:
- Core bucket: long dividend growth names (for example, Dividend Aristocrats style quality set).
- Satellite bucket: higher-yield sectors (utilities, telecom, REITs) in a separate risk bucket.

Use explicit source priority for ticker collection:
1. `skills/value-dividend-screener/scripts/screen_dividend_stocks.py` output (FMP/FINVIZ).
2. `skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py` output.
3. User-provided broker export or manual ticker list when APIs are unavailable.

Return a ticker list grouped by bucket before moving forward.

### 3) Apply Kanchi Step 1 (yield filter with trap flag)

Primary rule:
- Step-1 yield = the **regular forward yield** = `latest_declared_regular
  dividend × cadence-implied frequency / price` (WS-1 `dividend_basis.py`).
  Never use `profile.lastDividend` / TTM — it lags the latest declared raise
  (defect D5) and silently bundles specials (D4).
- Apply the profile floor (income-now 4.0% / balanced 3.0% / growth-first
  1.5%) to the **regular** yield only.

Trap & freshness controls (machine-emitted by `dividend_basis.py`):
- `special_dividend_flag` → exclude specials; report regular vs ttm yield.
- `variable_policy_flag` → `FAIL` (CALM-style; not an income base).
- `cut_flag` → `FAIL`; `suspension_flag` → `FAIL`.
- `freeze_flag` → `HOLD-REVIEW` (income cash-cow exception decided in
  Step 8 synthesis only if safety is clean & unblocked).
- **Data Freshness Gate**: if the regular yield is within ±0.20pp of the
  floor (`floor_borderline`) and the latest declared dividend is not
  confirmed from an authoritative source, emit `STEP1-RECHECK` — **never a
  hard FAIL** (this is the CFR D5 fix).

### 4) Apply Kanchi Step 2 (growth and safety) — sector-dispatched

Safety is **sector-specific** — a uniform GAAP/FCF triad mis-judges banks
(FCF meaningless) and regulated utilities (FCF structurally negative).
Use `references/sector-step2-modules.md`; the deterministic dispatch is
`scripts/payout_safety.py`.

- Always compute the **payout triad**: GAAP-EPS payout, Adjusted-EPS
  payout, FCF payout. The safety verdict uses **Adjusted-EPS + FCF**
  (consumer), or the sector module (bank / utility / insurer).
- `adjusted_eps_source = UNAVAILABLE` ⇒ cap `HOLD-REVIEW` (fail-safe;
  never a silent PASS).
- GAAP↔Adjusted EPS divergence > 25% ⇒ Step-4 one-off flag.
- A merger **completed within 4 quarters** presumes GAAP EPS is distorted
  ⇒ force the adjusted path or `HOLD-REVIEW` (FITB/Comerica golden case).
- Regulated utilities: **negative FCF is not an auto-FAIL** — judge on
  FFO/debt + allowed ROE + rate-case + equity-issuance risk.

When trend is mixed but not broken, classify as `HOLD-REVIEW` instead of
hard reject.

### 5) Apply Kanchi Step 3 (valuation) with US sector mapping

Use `references/valuation-and-one-off-checks.md` and apply
sector-specific valuation logic:
- Financials: `PER x PBR` can remain primary.
- REITs: use `P/FFO` or `P/AFFO` instead of plain `P/E`.
- Asset-light sectors: combine forward `P/E`, `P/FCF`, and historical range.

Always report which valuation method was used for each ticker.

### 6) Apply Kanchi Step 4 (one-off event filter)

Reject or downgrade names where recent profits rely on one-time effects:
- Asset sale gains, litigation settlement, tax effect spikes.
- Margin spike unsupported by sales trend.
- Repeated "one-time/non-recurring" adjustments.

Record one-line evidence for each `FAIL` to keep auditability.

### 6b) Apply Kanchi Step 4b (forward structural-event scan)

Step 4 is backward-looking; Step 4b catches *pending/recent* structural
events (the MKC-Unilever miss, D3). For each surviving candidate, run a
WebSearch + issuer-IR/SEC check using the **source hierarchy**: issuer IR
→ SEC filing (8-K/10-Q/10-K/proxy/S-4) → exchange/company deck →
reputable wire → finance portals (secondary only). Record findings into a
curated events JSON and pass it via `build_entry_signals.py --events-json`.

- Only a **major structural event** caps the verdict to `HOLD-REVIEW`
  (tx > 10% mcap, share issuance > 10–20%, leverage +0.5x EBITDA,
  control/listing/HQ change, merger-of-equals / RMT / spin-off / large
  asset sale, dividend/rating/leverage-policy change, sector-specific
  materiality, or rolling-24m cumulative M&A > 15% mcap). Minor bolt-ons
  are a CAUTION note only.
- **Pessimistic cap**: `FAILED-DEGRADED` / `SKIPPED` / `NO_EVENT_FOUND`
  on a Step-5 TRIGGERED name ⇒ `HOLD-REVIEW` + **T1 BLOCKED**. WebSearch
  unavailable (web app / offline) is treated the same — never a silent
  skip. `CLEAN_CONFIRMED` (primary source checked) is stronger than
  `NO_EVENT_FOUND` (search only).

### 7) Apply Kanchi Step 5 (buy on weakness with rules)

Set entry triggers mechanically:
- Yield trigger: current yield above 5y average yield + alpha (default `+0.5pp`).
- **Current CLI limitation (Issue #769)**: the provider's five-year average
  includes an unverified regular/special mix. The CLI currently emits no buy
  targets, including for issuers with no detected specials, until a matching
  regular-only historical average is available. It emits
  `ASSUMPTION-REQUIRED`, the withholding reason, and a non-actionable
  `HOLD-REVIEW` cap with T1 blocked (stricter FAIL/recheck decisions remain).
  Do not infer a replacement entry price from the provider diagnostic average
  or register these rows as actionable theses.
- Valuation trigger: target multiple reached (`P/E`, `P/FFO`, or `P/FCF`).

Execution pattern:
- Split orders: `40% -> 30% -> 30%`.
- **Pre-order blockers**: if a candidate has any unresolved
  `pre_order_blockers[]` (from WS-1/2/3 — variable/cut/suspension,
  adjusted-EPS-unavailable, GAAP/Adj divergence, bank credit, utility
  FFO/debt, event-scan failed/skipped, stale dividend, …) OR
  `t1_blocked` is true, the first tranche is **blocked or downsized to a
  ≤20% tracking tranche** — not 40%.
- **Sector cluster risk**: when ≥ `SECTOR_CLUSTER_WARN_COUNT` same-sector
  names pass (e.g. many small banks share one macro beta), emit a
  portfolio-level `CLUSTER-RISK` warning.
- Require one-sentence sanity check before each *unblocked* add: "thesis
  intact vs structural break".

### 8) Produce standardized outputs

Always produce:
1. Screening table with the **actionable verdict tier**: `CLEAN-PASS`,
   `PASS-CAUTION`, `CONDITIONAL-PASS`, `HOLD-REVIEW`, `STEP1-RECHECK`,
   `FAIL` (synthesized by `verdict.py` from Step 1 + Step 2 + Step 4b +
   blockers). Include evidence per row.
2. One-page stock memo (use `references/stock-note-template.md`) with the
   per-ticker **provenance block** (price/dividend/payout/event sources,
   `unresolved_blockers`, `evidence_refs[]`).
3. Limit-order plan with split sizing, blocker gate, and invalidation.
4. Top-level **run_context** (profile, yield_floor_pct, safety_bias,
   universe_source, excluded_asset_types) so a 3%-run result is never
   silently reused inside a 4%-run.

## Output

Return and/or generate:
1. SOP screening summary in markdown.
2. Underwriting memo set based on
`references/stock-note-template.md`.
3. Optional plan artifact file generated by
`skills/kanchi-dividend-sop/scripts/build_sop_plan.py` in `reports/`.
4. Optional Step 5 entry-signal artifacts generated by
`skills/kanchi-dividend-sop/scripts/build_entry_signals.py` in `reports/`.

`build_entry_signals.py` writes an `evaluation_coverage` block (schema 1.0) at the
top level of the JSON and prints evaluated / total with the verdict in Markdown and
stdout. A ticker is evaluated when Step 1 rejects it on measured evidence or Step 5
computes `TRIGGERED` or `WAIT`. Every other ticker carries one
`not_evaluated_reason` on its JSON row, such as `plan_gated`, `provider_error`,
`missing_data` or `insufficient_history`. The CSV has the same
`not_evaluated_reason` column and repeats the run verdict on every row as
`coverage_verdict`. Report evaluated / total beside the signal counts. If no ticker is `TRIGGERED` and the verdict is `partial` or
`not_evaluable`, call the result **undetermined**, not "no entries today".
`complete` coverage does not clear payout-safety or event-scan blockers;
`order_ready` still decides.

## Cadence

Use this minimum rhythm:
- Weekly (15 min): check dividend and business-news changes only.
- Monthly (30 min): rerun screening and refresh order levels.
- Quarterly (60 min): deep safety review using latest filings/earnings.

## Multi-Skill Handoff

Run this skill first, then hand off outputs:
1. To `kanchi-dividend-review-monitor` for daily/weekly/quarterly anomaly detection.
2. To `kanchi-dividend-us-tax-accounting` for account-location and tax classification planning.

## Guardrails

- Do not issue blind buy calls without Step 4, Step 4b and safety checks.
- Do not treat high yield as value before validating coverage quality.
- Use the **regular** forward yield for Step 1, never a special/TTM-inclusive
  figure; near-floor + unconfirmed ⇒ `STEP1-RECHECK`, not FAIL.
- A failed/skipped event scan on a TRIGGERED name ⇒ `HOLD-REVIEW` + T1
  blocked. Never silently skip Step 4b.
- Keep assumptions explicit; `adjusted_eps`/data missing ⇒ fail-safe
  `HOLD-REVIEW`, never silent PASS.

## Resources

- `scripts/thresholds.py`: **single source of truth** for all SOP
  thresholds + `SCHEMA_VERSION` (downstream schema-evolution guard).
- `scripts/dividend_basis.py`: WS-1 regular/special/variable/freeze/cut +
  Data Freshness Gate engine (pure, offline).
- `scripts/payout_safety.py`: WS-2 sector-aware GAAP/Adjusted/FCF payout
  triad + completed-merger linkage.
- `scripts/event_scanner.py`: WS-3 isolated forward/recent corporate-action
  scanner + materiality gate + pessimistic cap.
- `scripts/verdict.py`: WS-5 actionable-tier synthesis + run_context +
  evidence_ref helpers.
- `scripts/build_entry_signals.py`: orchestrator (Step 5 targets + WS-1/2/3/5
  integration). Flags: `--yield-floor`, `--events-json`, `--financials-json`,
  `--yield-history-json`, `--profile`, `--safety-bias`, `--universe-source`.
- `scripts/regular_yield_history.py`: pure regular-only 5-year average yield
  reconstruction + `--yield-history-json` loader (#834).
- `scripts/build_sop_plan.py`: deterministic SOP plan scaffold generator.
- `scripts/tests/test_golden_p0.py`: **P0 merge gate** — end-to-end frozen
  verdicts for CALM/ORI/CMCSA/MKC/CFR/cut (run via `scripts/run_all_tests.sh`).
- `references/default-thresholds.md`: human-readable threshold mirror.
- `references/sector-step2-modules.md`: Step 2 safety indicators by sector.
- `references/valuation-and-one-off-checks.md`: Step 3 valuation + Step 4 one-off.
- `references/stock-note-template.md`: one-page memo + provenance block.


## Shared FMP client

FMP data access uses the bundled generated `scripts/fmp_client.py`. Existing CLI
key/environment precedence, financial calculations and successful output shapes
are preserved. The migrated paths use stable endpoints only; a denied or failed
stable request does not fall back to retired v3 URLs. The shared client masks raw
and URL-encoded key echoes, retries malformed JSON once, and retries a 429 once
with a 60-second wait before stopping on a repeated rate limit. FINVIZ, where
used, remains a separate client.

The Python client retains `sleep_seconds`, `timeout` and `api_calls`. Sleep now
sets the minimum interval between requests; accounting includes retried HTTP
responses. Quote/profile retrieval remains one symbol per request.

### Sourced metrics and aggregate order readiness

Use `--financials-json` to supply sourced adjusted EPS and sector metrics before
re-running the CLI. Follow [the input contract](references/sourced-financials.md)
for required per-metric source, date, document reference and units. Record values
as MANUAL user assertions; verify the referenced documents separately. Invalid
records retain explicit blockers and HOLD-REVIEW (existing FAIL stays FAIL).
Read `order_ready` as the aggregate screening gate in JSON, CSV and Markdown:
TRIGGERED, CLEAN/CONDITIONAL-PASS, final T1 unblocked, and zero blockers are all
required. `event_t1_blocked` is event-only; legacy `t1_blocked` is the final T1
restriction and can be false with open blockers. Neither alone permits an order.

## Dividend availability and split amount basis

Distinguish a failed or malformed dividend request (`None`) from a confirmed empty list (`[]`). Unknown, unusable or entirely future-only evidence requires `STEP1-RECHECK`; only confirmed empty history establishes `FAIL no_dividend`. Never substitute profile TTM `lastDiv` for missing regular dividends: withhold yields/entry targets and keep order readiness false. Unrelated established safety failures retain their priority.

Use finite positive `adjDividend` consistently when any eligible row supplies that field. Do not mix adjusted and raw rows or fall back from missing/invalid adjusted amounts. Record `dividend_amount_basis` and the history status in JSON/CSV/Markdown. Raw-only CLI inputs require confirmed split history: unknown splits or a relevant split without adjusted dividends require review. Original-currency amounts whose split basis cannot be established also require review; never infer or apply a split ratio from a dividend-rate change. Future-only rows are excluded before basis selection.

Direct library callers retain raw-only compatibility unless `require_split_evidence=True`; the result marks that basis `raw_unverified`. The CLI always requires split evidence. A confirmed empty split list yields `raw_no_splits_confirmed`. Adjusted provider rows yield `split_adjusted`, which describes the supplied amount convention and does not certify live FMP adjustment semantics or point-in-time historical availability. Re-fetch failed data or supply sourced consistent history before retrying; do not act on incomplete reports.
