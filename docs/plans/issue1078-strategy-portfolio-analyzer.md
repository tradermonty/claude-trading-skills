# Plan: Issue #1078 — `strategy-portfolio-analyzer` (offline multi-strategy allocation analyzer)

Status: implementation plan, revision 1. Base: `origin/main` 10f69461. Branch:
`feat/1078-strategy-portfolio-analyzer`. Sister work: PR #1086 (`strategy-research-journal`,
#1077), head 4e14c086 at the time of writing, not merged.

Every `file:line` below was read on 10f69461 (auditor, registration) or on 4e14c086 (journal).
Field names are quoted from the consuming code, not from the docs alone.

## 0. Scope

In scope:

- An offline, standard-library CLI that compares explicit, fully funded, long-only allocations of one
  starting capital across strategies, using dated net series.
- Scenarios: base, candidate funded from named sources, the same capital moved to cash or to a
  passive control, leave-one-out with a declared funding rule, user alternatives and a fixed grid.
  Every result is kept.
- Analysis:
  - redundancy, judged from returns and, separately, from holdings;
  - risk contributions and metrics, with signed differences;
  - a stress split;
  - checks against risk limits.
- Outputs: deterministic JSON, Markdown and static HTML, a net NAV CSV per scenario, a weight and
  turnover audit trail, and correlation and overlap matrices.
- Optional exports:
  - an auditor A10 pair for each candidate comparison;
  - a local event file for `strategy-research-journal`.
- Versioned manifest `strategy_portfolio_analysis_manifest` 1.0 and report
  `strategy_portfolio_analysis_report` 1.0.
- `requirements.txt` is the stdlib sentinel. The code must run on Python 3.9.

Out of scope (kept in other skills, or deferred):

- Brokerage portfolio review stays in `portfolio-manager`, which uses Alpaca MCP holdings.
- Factor or residual attribution stays in `residual-edge-analyzer`.
- Target volatility sizing and trade quantities stay in `volatility-target-sizer`.
- Deferred:
  - optimizers, whether dynamic or static (no "best weights" output);
  - shorts and leverage, and margin models;
  - threshold or band rebalancing;
  - live allocation changes and trade instructions;
  - network access, broker access and workflow edits;
  - uncertainty intervals and any research disposition. The auditor owns these (§9).

All estimates are descriptive. The report never says that something is "recommended", "approved"
or "passed audit".

## 1. Skill layout

```
skills/strategy-portfolio-analyzer/
  SKILL.md                         # English; research-only beta; boundaries; quick start
  requirements.txt                 # "# stdlib-only: packaged scripts use the Python standard library only."
  references/
    manifest-schema.md             # §2
    series-and-alignment.md        # §3
    portfolio-math.md              # §4 incl. the 99.50 / 99.75 hand check
    analysis-metrics.md            # §5-§7
    report-schema.md               # §8
    auditor-export.md              # §9
    journal-export.md              # §10
  assets/
    manifest-template.json
    contracts/strategy_research_journal_event_1.0.pin.json   # §10.3
    examples/
      issue-60-30-10/              # issue example, base / funded / cash alt / LOO / grid + expected/
      auditor-roundtrip/           # PR 2: >= 126 aligned days, claim.json, expected export
  scripts/
    portfolio_analyzer.py          # CLI only (argparse, exit codes, file writes)
    spa_io.py                      # safe reads, strict JSON, CSV, sha256 (derived from auditor_io)
    spa_series.py                  # calendar, series validation, truncation, alignment (derived from auditor_series)
    spa_manifest.py                # manifest validation -> typed records + error codes
    spa_scenarios.py               # moves, generated controls, LOO, grid expansion
    spa_engine.py                  # NAV simulation + per-date reconciliation
    spa_metrics.py                 # metrics, drawdown episodes, signed differences
    spa_redundancy.py              # correlations, joint losses/drawdowns, clones, stress split
    spa_risk.py                    # covariance, risk contributions, limits
    spa_holdings.py                # snapshots, overlap, concentration
    spa_report.py                  # report assembly, lead summary
    spa_render.py                  # md + html (escape everything)
    spa_redact.py                  # redaction of user-supplied text (derived from auditor_redact)
    spa_export_auditor.py          # PR 2
    spa_export_journal.py          # PR 2
    tests/ (conftest.py, spa_fixtures.py, build_examples.py, test_*.py)
```

- The `spa_` prefix keeps these modules from shadowing another skill's modules under
  `--import-mode=importlib` (`pyproject.toml:79`).
- Every function stays at McCabe complexity 20 or below, enforced by
  `scripts/check_complexity_ratchet.py`.
- Float rule, as in the auditor: never call builtin `sum()` on floats. Use `math.fsum`, and
  index-order loops for products. `test_floats.py` enforces this with an AST scan.
- Python 3.9 rules: `from __future__ import annotations`; no `match`; no `zip(strict=)`; no
  runtime `X | Y`. `test_py39_syntax.py` runs `ast.parse(..., feature_version=(3, 9))`.

## 2. Manifest schema v1 (`strategy_portfolio_analysis_manifest` 1.0)

JSON loading follows the auditor's `load_manifest_file` (`auditor_io.py:182-194`):

- UTF-8, with a BOM tolerated;
- strict loading: duplicate keys, `NaN`, `Infinity`, out-of-range numbers and files over 16 MiB are
  rejected (`auditor_io.py:18`);
- a top-level object is required.

Any failure here exits 2 (§11). Unknown top-level keys produce a note, not an error.

### 2.1 Top level

| Field | Rule |
|---|---|
| `schema`, `schema_version` | `strategy_portfolio_analysis_manifest`, `1.0` (else exit 2 `schema_mismatch`) |
| `analysis_id` | auditor run-ID rule `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$` (`auditor_manifest.py:157`); display only |
| `as_of` | `YYYY-MM-DD`; rows after it are never read. `window.end > as_of` → `as_of_before_window_end` |
| `currency` | `^[A-Z]{3}$` (`auditor_manifest.py:160`) |
| `initial_capital` | finite number > 0, in `currency`; the actual starting capital (§4.1) |
| `window` | `{start, end}` dates, `start < end` |
| `alignment` | `{"mode": "strict"}` (default) or `{"mode": "common_window", "requested_by_user": true, "reason": str}` (§3.3) |
| `calendar` | auditor shape (`auditor_manifest.py:681-713`): `{"kind": "weekdays", "holidays": [...]}`, `{"kind": "all_days"}` or `{"kind": "sessions_artifact", "path", "sha256"}`; optional `explained_gaps: [{date, reason}]`. **Required** (null → `calendar_missing`) |
| `strategies` | array, 1-20 entries (§2.2) |
| `cash` | null, `{"mode": "series", "strategy_id": id}` or `{"mode": "declared_zero", "note": str}` (§2.4) |
| `passive_control` | null or `{"strategy_id": id}` (§2.4) |
| `rebalance` | §2.5 |
| `costs` | §2.5 |
| `scenarios` | array (§2.6) |
| `leave_one_out` | null or `{"funding_rule": "pro_rata" \| "to_cash" \| "to_passive", "selection": "predeclared" \| "chosen_after_outcomes"}` |
| `grids` | array (§2.6), default `[]` |
| `selection` | null or `{"selected_scenario_id", "selection_rule": str, "rationale": str \| null}`; a user record, never computed |
| `holdings` | array of snapshot refs (§2.7), default `[]` |
| `sector_exposures` | array (§2.7), default `[]` |
| `stress_windows` | `[{id, label, start, end}]`, non-overlapping, as `auditor_manifest.py:716-738` |
| `risk_limits` | null or §7.4 |
| `tolerances` | optional overrides (§2.8) |
| `provenance` | `{key: {"fixed_before_outcomes": bool, "note": str \| null}}` for keys `scenarios`, `grids`, `leave_one_out`, `stress_windows`, `risk_limits`, `tolerances`; a missing entry means retrospective |

### 2.2 `strategies[]`

| Field | Rule |
|---|---|
| `id` | `^[a-z0-9][a-z0-9-]{0,39}$`, unique. Underscores are not allowed, so IDs never collide under the journal's normalization (§10) |
| `name` | str ≤ 120 (redacted when rendered) |
| `version` | `^\S{1,128}$` |
| `run_id` | the run-ID rule above, or null |
| `role` | `strategy`, `cash` or `passive_control` |
| `provenance` | `{producer: str ≤ 64, producer_version: str ≤ 32 \| null, note: str ≤ 300 \| null}` |
| `path`, `sha256` | relative POSIX path matching the auditor's `PATH_RE` (`auditor_io.py:22`): no absolute path, no `..`, no backslash or colon, no symlink component. 64 lowercase hex characters (`auditor_io.py:23`). Mismatch → `sha256_mismatch` |
| `value_column` | `nav` or `net_return` (`auditor_manifest.py:62`) |
| `flow_treatment` | `none` or `returns_are_flow_adjusted` (`auditor_manifest.py:63`). A NAV series must be `none` (auditor `flows` probe, `auditor_series.py:269-277`) |
| `basis` | must be `net` (`auditor_series.py:278-282`) |
| `internal_costs` | must be `included_in_net_returns`; anything else → `mixed_gross_net` |
| `total_return` | bool, required. Mixed true/false among non-cash strategies → `dividend_treatment_mismatch` |
| `return_unit` | `decimal` |
| `currency` | must equal top-level `currency` (`currency_mismatch`) |
| `initial_capital`, `start_date` | required for `net_return` (auditor rule `auditor_series.py:293-314`: `start_date` must be before the first row). Used only to anchor; portfolio capital comes from §2.1 |
| `exposure` | `{embedded_leverage, shorts}`, each `none`, `present` or `unknown` (default `unknown`). Reported only; `present` is listed as a v1 limitation |

### 2.3 Calendar, window and as-of

These reuse the auditor's calendar semantics (`auditor_series.py:53-122`). Periods per year are
`P = 365` for `all_days` and 252 otherwise (`:63-65`). A sessions calendar must cover the window,
under the same rule as `cover_problem` (`:94-111`).

### 2.4 Cash and passive control

- A scenario that puts weight on cash needs `cash` to be non-null. Otherwise → `cash_assumption_missing`.
- `declared_zero` creates a synthetic sleeve with return exactly `0.0` on every aligned date. It is
  labeled `declared zero yield` everywhere.
- A `series` cash sleeve is validated like any other strategy (`role: cash`).
- A cash series with missing dates is `missing data`. It is never treated as zero yield.
- `passive_control` names a strategy with `role: passive_control`. When it is present, every funded
  candidate gets a passive alternative (§5).

### 2.5 Rebalance and costs

`rebalance`: `{"policy": "buy_and_hold"}`, `{"policy": "daily"}` (a daily reset, for testing) or
`{"policy": "calendar", "frequency": "week_end" | "month_end" | "quarter_end"}`. One policy applies to
every scenario, so cost and rebalance conventions are identical across comparisons. The A10
identity requires that (§9).

`costs`:

| Field | Rule |
|---|---|
| `incremental_turnover_bps` | `{"default": num >= 0, "by_strategy": {id: num >= 0}}`; cash defaults to 0 unless listed |
| `turnover_convention` | must be `sum_abs_traded_notional`. Cost = Σ_i bps_i/1e4 × \|trade_i\|. Each sleeve's buy or sell is charged once, so a move from A to B charges both legs, at A's rate and at B's rate |
| `initial_funding` | `from_parent` (default; a scenario pays for moving from its parent's weights at the anchor; the base pays nothing) or `none` (every scenario starts already invested) |
| `internal_strategy_costs` | must be `included_in_net_returns`; never charged again |

A missing `rebalance` or `costs` → `assumption_missing:<field>`.

### 2.6 Scenarios, moves and grids

Every non-base scenario is defined by a parent and a list of declared moves. Weights are derived
from the moves and never inferred.

```json
{"id": "funded-cand", "label": "Fund candidate from equity", "kind": "funded_candidate",
 "parent": "base", "candidate": "cand",
 "moves": [{"from": "equity", "to": "cand", "weight": 0.10}],
 "weights": {"equity": 0.50, "div": 0.30, "cand": 0.10, "cash": 0.10},
 "selection": "predeclared", "rationale": "..."}
```

- `kind`:
  - `base`: exactly one, with explicit `weights` and no parent or moves;
  - `funded_candidate`: needs `candidate`, which must be the `to` of every move;
  - `user_alternative`: any declared moves.
- `id` follows the strategy ID rule.
- `selection`:
  - `predeclared` or `chosen_after_outcomes`, required for user scenarios;
  - a missing value is treated as `chosen_after_outcomes`, the conservative default;
  - generated controls get `generated_control`.
- `weights` must name every strategy. Absent keys count as 0.
- Each move: `weight > 0`, `from != to`, both known. The `from` sleeve of the parent must hold at
  least `weight - tol`.
- Derived weights = parent weights with every move applied. If `weights` is also given, it must
  match within `weight_sum_tolerance`. Any other difference → `undeclared_funding` (names the
  sleeves).
- An increase with no `from`, or a weights-only non-base scenario → `unfunded_addition`.
- `initial_capital` on a scenario is allowed only if it equals the top-level value (relative
  difference ≤ 1e-9, as the auditor checks at `auditor_checks_more.py:249-251`). Otherwise →
  `capital_mismatch`.

`grids[]`:

```json
{"id": "cand-grid", "parent": "base", "to": "cand", "from": ["equity"], "split": "pro_rata",
 "amounts": [0.05, 0.10, 0.15, 0.20], "selection": "predeclared"}
```

- Each amount expands to a cell `g-<grid id>-<k>`, with k = 1..n in the declared order.
- `pro_rata` splits the amount across `from` by parent weight. `equal` splits it evenly.
- An amount above the available source weight → `grid_amount_exceeds_source`.
- Grid `id` ≤ 30 characters.

Totals: at most 20 strategies and 2,000 scenarios, generated controls included
(`too_many_scenarios`).

### 2.7 Holdings and sectors (optional)

- `holdings[]`: `{strategy_id, as_of, path, sha256}`.
  - CSV header `instrument_id,weight[,sector]`.
  - `instrument_id` is a stable identifier: 1-64 characters of letters, digits and `._:-`. The
    reserved ID `CASH` marks a cash line.
  - `weight` is a decimal fraction of the strategy's capital and must be ≥ 0. A negative weight →
    `shorts_not_supported` for that snapshot only (overlap unknown for that strategy).
  - The weights must sum to at most `1 + 1e-6` (`leverage_in_holdings` otherwise; overlap unknown).
  - `as_of` is the decision-time date of the snapshot (§6.5).
- `sector_exposures[]`: `{strategy_id, as_of, exposures: {sector: weight}}`. Used only when a
  strategy has no holdings snapshot.

### 2.8 Tolerances (defaults; every value is echoed in the report)

| Key | Default | Use |
|---|---|---|
| `weight_sum_tolerance` | 1e-9 | \|Σw − 1\| (cap 1e-6) |
| `reconciliation_rel` | 1e-9 | per-date NAV identities |
| `identical_abs` | 1e-12 | max \|r_i − r_j\| for "identical" |
| `near_identical_corr` | 0.995 | near-identical, with |
| `near_identical_te` | 0.01 | annualized tracking error ≤ 1% |
| `tie_abs` | 1e-12 | scenario metric ties |
| `rolling_window` | 63 | rolling correlation sessions |
| `risk_capital_gap` | 0.20 | risk share − capital weight that flags concentration |
| `single_window_share_max` | 0.5 | auditor default (`auditor_manifest.py:123`) |
| `max_snapshot_age_days` | 31 | holdings staleness |
| `coverage_min` | 0.98 | holdings coverage below this is "partial" |

A tolerance set looser than its default without `provenance.tolerances.fixed_before_outcomes` is
flagged `tolerance_loosened_retrospectively`. This mirrors the auditor rule in
`auditor_manifest.py:349-353`.

### 2.9 Validation result codes

Every rejection exits 2 and writes no report. All errors are collected, capped at 60, as
`auditor_manifest.py:161` does, and printed as JSON by `validate`.

The codes are:

- `schema_mismatch`, `field_invalid:<path>`
- `duplicate_id`, `unknown_strategy`
- `path_invalid`, `symlink_rejected`, `sha256_mismatch`, `too_large`, `unreadable`
- `currency_mismatch`, `mixed_gross_net`, `dividend_treatment_mismatch`
- `cash_assumption_missing`, `assumption_missing:<field>`, `calendar_missing`
- `weights_sum_invalid`, `negative_weight`, `leverage_not_supported`
- `unfunded_addition`, `undeclared_funding`, `capital_mismatch`
- `series_invalid:<strategy>:<probe>`, using the probes of §3.2
- `window_mismatch`, `anchor_missing`, `anchor_not_session`
- `as_of_before_window_end`, `too_many_scenarios`, `grid_amount_exceeds_source`

## 3. Series validation and alignment

### 3.1 Decision: copy, do not import

Packages are self-contained per skill. `package_skills.py` ships only the skill directory, and the
plugin copies only that directory. Importing the auditor's code at runtime would break the
`.skill` package. Decision:

- Copy the minimal subset into `spa_io.py`, `spa_series.py` and `spa_redact.py`. Each file gets a
  header naming its source file and the commit 10f69461.
- Copy these functions with their behavior unchanged:
  - `parse_date` (`auditor_series.py:32-38`);
  - `Calendar` (`:53-122`);
  - `parse_series_csv` (`:162-198`): it rejects a `gross_return` column (`:170-172`), requires
    exactly one of `nav` or `net_return` (`:173-179`), and rejects nav ≤ 0 or return ≤ −1
    (`:190-195`);
  - `validate_series` and its probes (`:214-363`);
  - `build_points` (`:371-386`);
  - `truncate` (`:389-404`);
  - `alignment` (`:436-440`);
  - `zero_volatility` with `ZERO_VOL_ABS = 1e-15` and `ZERO_VOL_REL = 1e-12` (`:455-461`);
  - `sample_stdev` (`:464-470`);
  - `max_drawdown` (`:473-497`);
  - `compute_metrics` (`:511-540`), so that CAGR is null under 365 days (`:519-520`);
  - `window_returns` (`:543-550`);
  - `read_csv_rows` (`:208-227`, 200,000-row cap at `auditor_io.py:20`);
  - `parse_number` (`:230-238`, `NUMBER_RE` at `:25`).
- Drift guard: `test_auditor_parity.py`, run in the repo checkout, imports the real auditor modules
  (§12.5). It asserts that the constants are equal and that both copies return equal outputs on
  shared vectors: the NAV path 100, 120, 90, 108 gives a 25% drawdown; plus gap and anchor cases.

### 3.2 Per-strategy probes (all must PASS, else exit 2)

The probes are the auditor's `SERIES_PROBES` (`auditor_series.py:14-26`): `columns`, `date_format`,
`order`, `duplicates`, `finite`, `gaps`, `off_calendar`, `coverage`, `initial_capital`, `flows` and
`basis`.

- A gap is an absent session not listed in `calendar.explained_gaps`. It fails as an "unapproved
  gap" (`:351-359`).
- For a `net_return` series, gaps are checked from the day after `start_date`. So `start_date` must
  be the session just before the first row (`:340-345`).
- Missing values are never zero-filled or forward-filled.
- `coverage` uses the window instead of the claim period: an anchor row on or before
  `window.start`, and a last kept return on the last session on or before `window.end`. This is the
  `coverage_probe` logic (`:407-433`). A cash series is held to the same rule.

### 3.3 Window alignment

- Truncation (`truncate`) is applied per strategy with `window.start` / `min(window.end, as_of)`.
- The **common anchor** is the anchor date shared by all strategies. Different anchors →
  `window_mismatch`, unless `common_window` is requested. The anchor must be a calendar session
  (`anchor_not_session`); the exported NAV CSV puts a row on it, and the auditor's `off_calendar`
  probe checks every row (`auditor_series.py:327-337`).
- **strict** (the default): every strategy's kept return-date set must be identical (the
  `alignment` rule). Otherwise → `window_mismatch`, listing for each strategy the first 20 differing
  dates and the count.
- **common_window**:
  - the effective window becomes `[latest anchor, earliest last kept date]`;
  - inside it the date sets must still be identical; interior dates are never dropped, because
    dropping one would lose a return;
  - the report lists every exclusion per strategy: count, first and last excluded date, and the
    reason `outside common window`;
  - the effective window applies to every scenario, export and metric;
  - the alignment block in the report is never empty in this mode.
- The aligned return dates are `d_1 .. d_T` (anchor `d_0`) for every strategy.

## 4. Portfolio construction (`spa_engine.py`)

### 4.1 State and timing

Notation:

- Capital `C` (top-level `initial_capital`).
- Sleeves `i` are the strategies, cash included.
- Strategy returns `r_{i,t}` on the aligned dates.
- Target weights `w_i`; parent weights `p_i`.
- Fee rate `f_i = bps_i / 1e4`.

1. **Anchor `d_0`.** The NAV row shows `NAV_0 = C`. Funding happens at the close of the anchor.
   - With `initial_funding = from_parent` and a scenario that has a parent, the trades are
     `T_{i,0} = (w_i − p_i) × C` and the cost is `K_0 = Σ_i f_i |T_{i,0}|`, computed with `fsum`.
   - The base, or `initial_funding = none`, has `K_0 = 0`.
   - Post-funding sleeves: `V⁺_{i,0} = w_i × (C − K_0)`.
2. **Return date `d_t`, t = 1..T.**
   - Drift: `V_{i,t} = V⁺_{i,t−1} × (1 + r_{i,t})`.
   - Pre-trade NAV: `N⁻_t = fsum_i V_{i,t}`.
   - Drifted weights: `v_{i,t} = V_{i,t} / N⁻_t`. These are the realized end-of-day weights.
3. **Rebalance at the close of `d_t`**, applied only if `d_t` is a scheduled date **and** `t < T`.
   No trade is made after the last return.
   - `T_{i,t} = w_i N⁻_t − V_{i,t}`.
   - `K_t = Σ_i f_i |T_{i,t}|`.
   - `N_t = N⁻_t − K_t`.
   - `V⁺_{i,t} = w_i × N_t`.
   - Without a rebalance: `K_t = 0`, `N_t = N⁻_t` and `V⁺ = V`.
4. **Reported values.** `NAV_t = N_t` (post-cost). `net_return_t = NAV_t / NAV_{t−1} − 1`, so a
   rebalance cost lands on the date it is incurred, and `K_0` lands in `net_return_1`.
5. **Cost basis.** Trades are sized on the pre-cost NAV. The cost is then taken pro rata, so the
   post-trade weights equal the targets exactly. The second-order cost-on-cost is not traded, and
   `portfolio-math.md` says so.
6. **Turnover.** One-way turnover is `τ_t = ½ Σ_i |T_{i,t}| / N⁻_t` (and `/ C` at the anchor).
   Reported per date, as a cumulative total and annualized (`× P / T`).
7. **Schedule, without look-ahead.**
   - `daily`: every `t < T`.
   - `calendar`: `d_t` is a month-end, week-end or quarter-end when the **next calendar session**
     after `d_t`, taken from the `Calendar` and not from the data, falls in another period.
   - So changing or removing future returns cannot move an earlier rebalance date.
8. **Before incremental costs.** The same scenario is simulated again with every `f_i = 0`. That
   path, `nav_before_incremental_costs`, is a separate run; it is not reconstructed by adding the
   costs back.

### 4.2 Reconciliation (every date; failure → exit 1 `reconciliation_failed`, a defect)

- `|fsum_i V⁺_{i,t} − N_t| ≤ reconciliation_rel × N_t`.
- `|fsum_i w_i − 1| ≤ weight_sum_tolerance` after a rebalance, and `|fsum_i v_{i,t} − 1| ≤ 1e-12`.
- `|N⁻_t − N_{t−1} × (1 + fsum_i v⁺_{i,t−1} r_{i,t})| ≤ reconciliation_rel × N⁻_t`, where
  `v⁺ = V⁺ / N`.
- `N_t = N⁻_t − K_t`, and the costs ledger total equals `fsum_t K_t`.
- Every `V`, `N` and `K` is finite and non-negative. `N` must be > 0.

The audit trail CSV has one row per date and phase (`drift`, `rebalance`, `funding`) with: the
weight of every sleeve, the trade notional of every sleeve, `cost`, `nav_pre`, `nav_post` and
`turnover`.

### 4.3 Hand checks (in `portfolio-math.md` and the tests)

Setup: start at 100. A returns +10% and then −10%; B is flat. Weights 50/50, zero fees, calendar
`all_days`, two return dates.

- **Buy-and-hold.** Day 1: A = 50 × 1.1 = 55, B = 50, NAV 105. Day 2: A = 55 × 0.9 = 49.5, B = 50.
  **NAV 99.50.**
- **Daily reset.** Day 1: NAV 105, rebalanced to 52.5 / 52.5. Day 2: A = 52.5 × 0.9 = 47.25,
  B = 52.5. **NAV 99.75.**
- **A 10 bps fee on both sleeves, daily.**
  - Day 1 close: trades are −2.5 (A) and +2.5 (B), so `Σ|T| = 5` and `K_1 = 0.005`.
  - `N_1 = 104.995`, and each sleeve is 52.4975.
  - Day 2: 104.995 × (0.5 × 0.9 + 0.5 × 1.0) = **99.74525**.
  - Day 2 is the last date, so there is no trade. The cost ledger has exactly one entry, 0.005: the
    fee is applied once.
- **The same fee, buy-and-hold.** No trades, `K = 0`, NAV 99.50.
- **Invariance.** Replacing A's day-2 return with −30% leaves every day-1 row of the audit trail
  (weights, trades, cost, NAV) byte-identical.

## 5. Scenarios (`spa_scenarios.py`)

Expansion is deterministic: user scenarios in manifest order, then grid cells, then generated
controls. Every result is kept in `scenarios[]`, including the losers.

| Kind | Source | Class |
|---|---|---|
| `base` | user | planned control |
| `funded_candidate` | user | alternative considered for selection |
| `user_alternative` | user | alternative considered for selection |
| `grid_cell` | grid | alternative considered for selection |
| `cash_alternative` | generated per funded candidate (`alt-cash-<k>`, `derived_for`): same moves, `to` = cash | planned control |
| `passive_alternative` | generated per funded candidate when a passive control exists (`alt-passive-<k>`) | planned control |
| `leave_one_out` | generated per non-cash base sleeve with weight > 0 (`loo-<k>`, `removed`): moves the whole weight by the `funding_rule` (`pro_rata` across the remaining non-cash sleeves with weight > 0; `to_cash`, which needs cash; `to_passive`) | planned control |

Issue example:

- base: equity 60, diversifier 30, candidate 0, cash 10;
- funded: 50 / 30 / 10 / 10;
- generated cash alternative: 50 / 30 / 0 / 20;
- each is compared with the base and with its own cash alternative ("simply reducing equity").

Hindsight scenarios (`chosen_after_outcomes`):

- stay in every table, marked `diagnostic, potential selection bias`;
- are excluded from the lead summary;
- add a `selection_bias` finding that names them.

## 6. Redundancy (`spa_redundancy.py`, `spa_holdings.py`)

Returns-based evidence and holdings-based evidence are separate report sections
(`redundancy.returns`, `redundancy.holdings`) and are never blended into one score.

### 6.1 Correlations

- Pearson correlation for every pair of sleeves over the aligned dates, with `n`.
- `null` with `undefined_reason: zero_volatility` when either sd is zero under `zero_volatility`.
  The math follows the auditor's `_pearson` (`auditor_checks_more.py:292-297`).
- Rolling correlation over `rolling_window` sessions, step 1: min, median, max, last, the window
  count and the count of undefined windows. With fewer than `rolling_window` dates the field is
  `insufficient_sample`. The full rolling series is written to `rolling_correlation.csv`.

### 6.2 Simultaneous losses and joint drawdowns

For each pair:

- `both_negative_days`, `a_negative_days`, `b_negative_days`;
- `P(b<0 | a<0)` with its counts;
- on `a`'s worst 5% of days (count stated), the number of days on which `b` also lost;
- `joint_drawdown_days`: both standalone NAVs below their running peak (the peak includes the
  anchor);
- the overlap in days between the two maximum-drawdown peak-to-trough intervals.

### 6.3 Identical and near-identical paths

- `identical`: `max_t |r_i − r_j| ≤ identical_abs`.
- `near_identical`: `corr ≥ near_identical_corr` and annualized tracking error `sd(r_i − r_j) ×
  sqrt(P) ≤ near_identical_te`.
- `scaled_clone_suspect`: `corr ≥ near_identical_corr` but the tracking error is above the limit.
- The tolerances are echoed in the report.

When a candidate is identical or near-identical to a base sleeve, the `diversification` field of
its funded scenario reads `none: candidate duplicates <id>`. The report then gives it no
diversification credit: the lead text says the change is a re-labeling of existing risk.

### 6.4 Stress behavior

The math matches the auditor's `stress_numbers` (`auditor_checks_more.py:62-101`) and
`stress_problem` (`:104-122`, `MIN_STRESS_DAYS = 5`). For each scenario against the base and
against its cash alternative:

- per window: the number of sessions inside, the cumulative return of each side, the difference, and
  the share of total excess;
- outside the windows: the number of normal sessions and the annualized difference
  `prod(1+r)^(P/n) − 1` per side.

Status:

- `unverified`, with the reason, when any window or the normal period has fewer than 5 sessions;
  zero observations is the extreme case;
- otherwise `crisis_benefit` = the per-window differences, and `normal_period_drag` = the outside
  annualized difference;
- `single_episode_concentration`, flagged when the largest window share is above
  `single_window_share_max`.

### 6.5 Holdings overlap

- **Snapshot choice.** Per strategy, the latest snapshot with `as_of ≤ anchor` (the decision time).
  - Snapshots after the anchor are excluded as `after_decision_time` and listed.
  - Age = anchor − `as_of` in days. Above `max_snapshot_age_days` the snapshot is `stale`; it is
    still used, and the flag is shown.
- **Coverage.** `coverage = fsum(listed weights incl. CASH)`. Below `coverage_min` it is `partial`.
- **Overlap.** For strategies `a` and `b`: `overlap = fsum over common non-CASH ids of min(w_a,i,
  w_b,i)`. Hand check: 60/40 against 20/80 in the same two instruments gives min(.6,.2) +
  min(.4,.8) = **0.60**.
- **Missing data.** A missing snapshot, shorts or leverage makes overlap `unknown` for every pair
  that involves that strategy. It is never 0.
- **Overlap matrix.** Written to `overlap_matrix.csv` as strategy × strategy cells, with values or
  `unknown`.
- **Per-scenario concentration.** Aggregate `Σ_s w_s h_{s,i}` gives top-1, top-5 and top-10 name
  weights, the HHI and sector aggregates. Sector aggregates use `sector_exposures` when there are no
  holdings. They are labeled `lower_bound` when any sleeve with weight > 0 lacks holdings.
- **Identifiers.** Instrument IDs never appear in Markdown or HTML. Names appear as
  `inst-<first 8 hex of sha256(id)>`. JSON carries aggregates only (§8.3).

## 7. Risk and metrics (`spa_metrics.py`, `spa_risk.py`)

### 7.1 Metrics per scenario

These use the auditor's conventions:

- cumulative net return `NAV_T / NAV_0 − 1`;
- CAGR, only when the window is at least 365 days (otherwise null, `period_under_one_year`);
- annualized return;
- annualized volatility `sample_sd × sqrt(P)`;
- Sharpe `mean/sd × sqrt(P)`, with risk-free rate zero, labeled; null under `zero_volatility`;
- positive max drawdown with peak, trough and recovery dates, the running peak including `NAV_0`;
- total days underwater and the longest underwater spell (in sessions and calendar days);
- up to 5 drawdown episodes, each with depth, peak, trough and recovery date, or `unrecovered`;
- `unrecovered_at_end`: `{drawdown, peak_date}` when the final NAV is below the running peak;
- turnover (§4.1) and incremental costs in currency, total and as a fraction of `C`;
- the worst day and the worst calendar month (compounded);
- realized weights per sleeve: mean, min and max of `v_{i,t}`;
- `excess_vs_cash`, the annualized difference against the cash sleeve, when cash exists.

### 7.2 Signed differences

Each scenario is compared with the base and with its funding alternative (cash, and passive when
present). Each difference is reported as `{from, to, change, unit, label}`:

- the unit is `percentage_points` for return, volatility and drawdown metrics, `ratio` for the
  Sharpe ratio, and `currency` for costs;
- labels are generated text, for example
  `max drawdown 20.0% -> 15.0%: change -5.0 percentage points (lower drawdown)`;
- a difference within `tie_abs` gets `tie: true`.

### 7.3 Risk contributions

- **One covariance.** A single sample covariance `Σ` (n − 1, `fsum`) over the aligned sleeve returns
  is used for every scenario.
- **Two reference weights.** `target` is the scenario's target weights. `realized_mean` is the mean
  drifted weights. Both are stated in the output.
- **Formulas.** `σ_p² = w'Σw`, computed with `fsum`. `RC_i = w_i (Σw)_i`, and `RC%_i = RC_i / σ_p²`.
- **Undefined case.** `RC%` is `null`, with `undefined_reason: zero_portfolio_volatility`, when
  `σ_p² ≤ 0` or `zero_volatility(sqrt(σ_p²), Σ w_i mean_i)`.
- **Hedges.** A negative contribution is allowed and is labeled `hedge`.
- **Flag.** `capital_balanced_risk_concentrated` is set when `max_i(RC%_i − w_i) ≥ risk_capital_gap`
  for some sleeve, or when one sleeve carries more than 50% of the risk while holding at most 50%
  of the capital.
- **Disclosure.** For drifting policies, contributions at reference weights approximate the
  realized path.

### 7.4 Risk limits

`risk_limits`: `max_drawdown`, `max_volatility`, `max_single_weight` and `max_risk_share`, each a
decimal in (0, 1] or null.

- A breach is `value > limit + 1e-12`, the same absolute tolerance as the auditor's
  `RISK_LIMIT_TOLERANCE` (`auditor_pipeline.py:561`). Equality up to float error is not a breach.
- Every breach row shows the limit, the value, the excess in percentage points and whether the limit
  was predeclared.

### 7.5 Lead summary (Markdown/HTML top; JSON `summary`)

The summary covers predeclared scenarios only, in this order:

1. what changed: the moves and the funding;
2. what overlaps: returns first, then holdings, or `unknown`;
3. whether the effect survives the cash and passive comparisons: the signed differences;
4. the crisis benefit separately from the normal-period drag, with observation counts;
5. limit breaches;
6. missing evidence: no holdings, unverified stress, below 126 aligned days for an auditor export,
   and hindsight scenarios.

Fixed footer: "Descriptive estimates only. No uncertainty test or research disposition; use
trading-strategy-auditor. Not a trade instruction."

## 8. Outputs

### 8.1 Files

The output directory is `<output-dir>/strategy_portfolio_analysis_<manifest sha256[:12]>/`, as the
auditor's `OUT_PREFIX` does (`audit.py:28`). It contains:

- `analysis.json`, `analysis.md`, `analysis.html`;
- `scenarios/<id>_nav.csv`, with columns
  `date,nav,net_return,nav_before_incremental_costs,incremental_cost,turnover_one_way`. It starts
  with the anchor row and is **not** auditor input, because it carries both `nav` and
  `net_return`, which the auditor rejects at `auditor_series.py:173-179`;
- `audit_trail/<id>_weights.csv` (§4.2);
- `returns_correlation.csv`, `rolling_correlation.csv`, `overlap_matrix.csv`.

Writes go through temporary files and are then replaced, as in `audit.py:52-80`. An `OSError`
exits 1 and leaves no partial set.

### 8.2 Determinism

- JSON: `sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False`.
- Floats are rounded to 10 decimals, as in `audit.py:31-38`.
- No wall-clock time unless `--generated-at` is given.
- Scenario order is fixed (§5).
- NAV CSVs are computed with `+ − × ÷` only and written with `repr(float)`, so they are
  byte-identical across platforms.
- `sqrt` is correctly rounded. `pow` (CAGR, annualization) depends on libm, so its values appear
  only in rounded JSON.

### 8.3 Redaction and privacy

- `spa_redact.py` applies the auditor's patterns (`auditor_redact.py:15-31`: credentials, query
  keys, e-mail, long digit runs, account-like IDs) to **user-supplied text only**: labels,
  rationales, notes and provenance notes. Computed numbers stay JSON numbers, so the 8-digit
  pattern never mangles a capital figure.
- File paths are shown by their last component only, as in `auditor_pipeline.py:108-112`.
- Raw holdings are never written to `analysis.*`. `--holdings-detail` writes a separate
  `holdings_detail.json` with a privacy note.
- Account identifiers have no field in the manifest.
- HTML: everything is escaped, no scripts, no external URLs, inline CSS only, and hashes are shown as
  12-hex prefixes (the auditor's Q9 precedent).

## 9. Auditor A10 export (`export-auditor`, PR 2)

### 9.1 Contract with the real consumer (cited)

- **Roles.** `base_portfolio` and `portfolio_with_candidate` are allowed at most once each
  (`auditor_manifest.py:52-60`, `:670-677`). So one export contains **one pair**, and each funded
  candidate gets its own export directory.
- **Required series fields** (`auditor_manifest.py:616-660`):
  - `id`, `artifact_id` and `role`;
  - `value_column: "nav"`;
  - `currency`, which must equal `claim.units.currency` (`:633-636`);
  - `flow_treatment: "none"` and `basis: "net"` (`:637-640`);
  - `total_return`;
  - `initial_capital: C`;
  - `rebalance` and `cost_model`, strings of at most 200 characters (`:658-659`).
- **Artifacts.**
  - Each series needs a `series_csv` artifact (`:885-890`).
  - Artifact fields: `id` (`^[a-z0-9][a-z0-9_-]{0,63}$`, `:159`), relative `path`, 64-hex `sha256`
    (`:595-598`), `producer: "strategy-portfolio-analyzer"`, `producer_version` and `scope`.
  - Scope keys (`:545-567`, compared at `auditor_pipeline.py:56-75`): `period = {start: anchor, end:
    last return date}`, `units: "decimal/<CUR>"` and `cost_basis: "net"`.
  - `run_id` only when `--audit-run-id` is given, because it must equal the audit manifest's
    `run_id` (`auditor_pipeline.py:150-151`).
  - `strategy_version` is omitted on portfolio artifacts.
- **Identity probe** (`auditor_checks_more.py:217-289`):
  - currencies equal;
  - `rebalance`, `cost_model` and `initial_capital` declared on both series (otherwise NOT_TESTED,
    `:257-268`);
  - capital equal within 1e-9 relative (`:249-251`);
  - the strings exactly equal (`:252`);
  - the pair aligned (`:254-256`; `alignment` at `auditor_series.py:436-440` needs identical
    kept-date sets).
  - Values we write:
    - `rebalance`: `buy_and_hold`, `daily` or `calendar:<frequency>`;
    - `cost_model`: `spa-v1 incremental sum_abs_traded_notional bps schedule <12-hex digest of the
      canonical costs object>; initial_funding <mode>; internal costs in net strategy returns`.
  - Both series of a pair always share the manifest-wide policy, so the strings are identical.
- **Usable series** (`auditor_ctx.py:36-44`).
  - The CSV is `date,nav`: anchor row `NAV = C` dated on the anchor session, then the post-cost NAV
    per date. Values come from the same engine arrays as `scenarios/<id>_nav.csv`.
  - `claim.period = {start: anchor, end: last return date}`. `truncate` takes the anchor row
    (`auditor_series.py:389-404`), and `coverage_probe` (`:407-433`) needs the last return on the
    last session on or before the end date.
  - `as_of` = the analysis `as_of`, which is on or after the end date (`auditor_pipeline.py:286-301`).
  - Calendar: copied, with its holidays and `explained_gaps`. A sessions calendar becomes a
    `calendar_csv` artifact with its sha256.
- **A10 applicability.** Needs `claim_scope: "portfolio"` or goal `hedge` or `diversifier`
  (`auditor_checks_more.py:15-19`).
- **Hedge split.** Needs `stress_windows` with at least 5 sessions inside each window and outside
  (`:104-122`, `:391-442`). The analyzer exports its stress windows unchanged.
- **Sample size.** At least 126 aligned return days for the A10 incremental interval
  (`auditor_checks_stats.py:908-912`) and for A5 (`:72`; `MIN_ALIGNED_DAYS`, `auditor_ctx.py:5`).
  The export reports `aligned_return_days` and `auditor_a5_minimum: 126`, with
  `meets_minimum: bool`. It never pads or shortens the series.
- **Floors.** A failing portfolio series is an INSUFFICIENT_EVIDENCE floor in the auditor
  (`auditor_pipeline.py:534-558`). The export therefore validates its own CSVs with the copied
  probes before writing them.

### 9.2 Export contents (`auditor_export/<candidate scenario id>/`)

| File | When |
|---|---|
| `base_portfolio.csv`, `portfolio_with_candidate.csv` | always |
| `manifest_fragment.json` | always: `artifacts`, `series` (the two portfolio entries), `calendar`, `stress_windows`, plus a `spa_export` block with `{analysis_sha256, scenario_ids, aligned_return_days, meets_minimum, missing_inputs, notice}` |
| `candidate_strategy.csv` (the original bytes of the candidate input) and `comparator.csv` (the original bytes of the passive control) | when available |
| `audit_manifest.json`, a complete `trading_strategy_audit_manifest` 1.0 | only when nothing is missing |

`missing_inputs` lists each missing item by name:

- `claim`: no `--claim-file`. The analyzer never invents a goal, metric, clock, universe, criteria or
  provenance.
- `candidate_strategy_series`: the candidate is cash or has no input series.
- `comparator_series`: no passive control and no `--comparator-strategy`.
- `a10_not_applicable`: the claim is standalone and its goal is not hedge or diversifier.
- `claim_field_conflict:<field>`: a claim-file `units`, `period` or `strategy` disagrees with the
  analysis.
- `below_a5_minimum`: also listed when the export is otherwise complete.

The `notice` text (also in md/html) reads: "Export only. Not audited. The auditor decides funded
identity, uncertainty and disposition." Identical normalized NAV levels are never used as evidence:
capital is declared explicitly, and the NAVs are in currency units.

The claim-file is the auditor's `claim` object. The exporter:

- fills `units` and `period` when absent;
- sets `comparator_series_id` to the exported comparator, which gets role `benchmark`;
- sets the strategy series' scope `strategy_version` from the candidate's `version`.

Exit code is 0 for both complete and incomplete exports. stdout prints `export: complete` or
`export: incomplete (<n> missing)`.

## 10. Journal export (`export-journal`, PR 2)

### 10.1 Target (journal event 1.0 at 4e14c086)

- Event fields: `schema` / `schema_version` `strategy_research_journal_event` / `1.0`
  (`journal_model.py:23-24`). Input keys allowed for import: `INPUT_KEYS`; writer fields are dropped
  (`:41-57`).
- `trial_registered` (`:499-515`) uses `origin` `portfolio_weight_search` (`:63`) and
  `variation_kind` `portfolio_weight` (`:64-72`).
- `run_recorded` (`:516-534`) needs `metrics` for `scored` (`:697-706`). `metrics` holds at most 32
  numeric or null values (`:225-240`). `sharpe` is `{value, unit, periods_per_year}` (`:243-255`),
  and `evidence` is a list of at most 20 `{role, path, sha256, bytes, description}` items
  (`:266-299`).
- `selection_made` (`:547-560`); `note` (`:648`).
- The rules require:
  - an existing `revision_id` for trials (`journal_rules.py:126-138`);
  - a second scored run of a trial to be a replay (`:152-182`);
  - the selected trial to be among the candidates (`:197-221`).
- The import CLI takes `--journal DIR --file FILE (JSON array or JSONL)` (`journal.py:55-60`).
- A given `content_sha256` must match (`journal_model.py:793-851`), so the export omits it and also
  omits `event_id`. The journal derives the ID from content, so re-import is a no-op.

### 10.2 Mapping (`journal_export/events.json`, a JSON array)

Required flag: `--revision-id R`, an existing revision. `--trial-prefix` defaults to
`spa-<manifest sha256[:8]>`. The ID lengths work out as follows:

| ID | Length |
|---|---|
| prefix | at most 16 |
| scenario ID | at most 40 |
| trial ID `<prefix>-<scenario id>` | at most 57, within the journal limit of 64 (`:26`) |
| run ID `<trial id>:run` | distinct from the trial ID after normalization |
| note ID `<trial id>-note` | — |

| Event | Per | Content |
|---|---|---|
| `trial_registered` | every measured scenario (controls, alternatives, grid cells, losers) | `params`: `{kind: "portfolio_allocation", scenario_id, scenario_kind, class: "planned_control" \| "alternative", selection_status, weights, moves, parent_scenario_id, funding_rule, rebalance, costs_digest}`. `origin: portfolio_weight_search`. `derived_from_trial_id` = the parent's trial, with `variation_kind: portfolio_weight`. `rule_fingerprint` `{sha256 of canonical scenario}`. `data_fingerprint` `{sha256: analysis manifest}`. `data_period` `{anchor, end}`. `batch_label` `planned-controls` or `alternatives` |
| `run_recorded` | every scenario | `status: scored`. `metrics`: cumulative return, CAGR, volatility, max drawdown, time underwater, turnover, incremental cost fraction, and the deltas against base and cash (≤ 32 keys). `sharpe` only when it is defined. `data_period`. `evidence`: the scenario NAV CSV, as a relative path with its sha256 and bytes |
| `note` | scenarios with a `rationale` | the redacted rationale; also the window and the alignment exclusions |
| `selection_made` | only when manifest `selection` exists **and** `--family-id`, `--hypothesis-id` are given | `candidate_trial_ids` = the alternatives (plus the selected trial if it is a control). `selection_rule` and `rationale` come from the manifest, already redacted. The analyzer never selects |

- Controls are registered as trials. This conservatively raises the journal's scored-trial count.
  The `class` and `batch_label` fields keep planned controls apart from alternatives considered for
  selection.
- Free text passes `spa_redact` and is then checked against the pinned `has_sensitive` patterns.
  Fields that would fail are replaced by `[REDACTED]`.

### 10.3 Working with or without #1086

- `assets/contracts/strategy_research_journal_event_1.0.pin.json` pins:
  - the schema and version;
  - the ID, run-ID and version regexes;
  - `ORIGINS`, `VARIATION_KINDS` and `RUN_STATUSES`;
  - the metric, text, params and evidence limits;
  - the required payload fields for the four emitted types;
  - `source_commit: 4e14c086`.
- `spa_export_journal.validate_events` checks every event against the pin, with no import of
  journal code.
- `test_journal_contract_live.py`:
  - **if** the directory `skills/strategy-research-journal/scripts` exists, it asserts that the pin
    equals the live constants;
  - it then runs, in `tmp_path` with `sys.executable`: `journal.py init`, an `import` of a lineage
    file (family, hypothesis, revision), then an `import` of our `events.json`;
  - it expects `appended == len(events)`, a second import with `duplicates_skipped == len(events)`,
    and a `snapshot` listing every trial;
  - otherwise it skips with the reason "strategy-research-journal not present; contract pinned at
    4e14c086".
- Once #1086 merges, the directory exists and the test runs automatically. Any drift shows up as a
  pin failure.

## 11. CLI (`scripts/portfolio_analyzer.py`)

| Subcommand | Arguments | Output |
|---|---|---|
| `validate` | `--manifest PATH` | stdout `{"ok": true}` or an error list; exit 0 or 2 |
| `analyze` | `--manifest PATH [--output-dir reports/] [--generated-at TEXT] [--holdings-detail]` | §8 files; stdout prints the folder path |
| `export-auditor` | `--manifest PATH --scenario ID [--claim-file PATH] [--comparator-strategy ID] [--audit-run-id ID] [--output-dir reports/]` | §9 |
| `export-journal` | `--manifest PATH --revision-id ID [--trial-prefix P] [--family-id F --hypothesis-id H] [--output-dir reports/]` | §10 |

Exit codes follow the auditor (`audit.py:83-107`) and `CLAUDE.md:961-962`:

- 0: success. An incomplete auditor export still exits 0.
- 1: output not writable, `reconciliation_failed`, or an unexpected internal error. stderr gives the
  type name only.
- 2: argparse usage error, or input rejected (§2.9), including an unknown `--scenario`.

All errors go to stderr. No `except ImportError` is needed (stdlib only).

## 12. Tests

`spa_fixtures.py` writes synthetic fixtures into `tmp_path` and computes hashes at build time. No
hex literals appear in `.py` files, because detect-secrets scans Python.

Returns come from `random.Random(seed).random()`, combined with `+` and `×` only: an approximately
normal sum of four uniforms, minus 2, then scaled. There is no `random.gauss` and no libm call, per
auditor commit fdadc96d. Examples live under `assets/examples/`, never under `reports/`, which is a
private root in `check_private_data_paths.py`.

### 12.1 Acceptance mapping (issue checkboxes)

| # | Checkbox | Tests (file::name) | PR |
|---|---|---|---|
| 1 | 99.50 / 99.75; fee applied once; future returns do not change earlier weights or NAV | `test_engine.py::test_buy_and_hold_ends_99_50`, `::test_daily_reset_ends_99_75`, `::test_fee_applied_once_daily` (cost ledger has one entry 0.005, final 99.74525), `::test_fee_buy_and_hold_no_cost`, `::test_initial_funding_charged_once_from_parent`, `::test_future_returns_do_not_change_past_rows` (byte compare of audit-trail prefix, daily and month_end), `::test_month_end_uses_calendar_not_data`, `::test_reconciliation_every_date` | 1 |
| 2 | Clone funded from the original gives the same net portfolio before incremental costs and no diversification credit; 60/40 vs 20/80 → 60%; missing holdings → unknown | `test_scenarios.py::test_exact_clone_same_nav_before_costs` (NAV paths equal ≤ 1e-12; net NAV lower by exactly the funding cost), `test_redundancy.py::test_clone_flagged_identical_no_diversification_credit` (vol and Sharpe deltas tie; `diversification: none`), `test_holdings.py::test_overlap_60_40_vs_20_80_is_60pct`, `::test_missing_snapshot_overlap_unknown`, `::test_after_decision_snapshot_excluded`, `::test_stale_and_partial_coverage_flagged`, `::test_returns_and_holdings_sections_separate` | 1 |
| 3 | Candidate identical to cash ties the cash alternative; a costly hedge shows its crisis benefit and its ordinary-period cost; zero observations on either side → unverified | `test_scenarios.py::test_cash_identical_candidate_ties_cash_alternative` (zero fee: all deltas `tie`; with fees the difference equals the candidate-leg fee only), `test_redundancy.py::test_costly_hedge_crisis_benefit_and_normal_drag` (window difference > 0, outside annualized < 0, counts shown), `::test_stress_zero_inside_unverified`, `::test_stress_zero_outside_unverified`, `::test_single_episode_concentration_flag` | 1 |
| 4 | Reject unfunded addition, mismatched capital, missing assumptions, mixed gross/net, duplicate dates, unapproved gaps; constant returns → no infinite Sharpe, no false risk contribution | `test_manifest.py::test_unfunded_addition_rejected`, `::test_undeclared_funding_rejected`, `::test_capital_mismatch_rejected`, `::test_cash_assumption_missing`, `::test_rebalance_or_costs_missing`, `::test_gross_return_column_rejected`, `::test_basis_or_internal_costs_not_net_rejected`, `::test_duplicate_dates_rejected`, `::test_unexplained_gap_rejected_explained_gap_ok`, `::test_weights_sum_negative_leverage_duplicate_ids`, `::test_window_mismatch_blocks_by_default`, `::test_common_window_lists_exclusions_and_applies_everywhere`; `test_risk.py::test_constant_returns_sharpe_null_rc_null` (exit 0, JSON has no inf or NaN, `undefined_reason` set) | 1 |
| 5 | Multi-weight example keeps every alternative, losers included; exported pair matches the real auditor on ≥ 126 aligned days; incomplete exports name the missing inputs | `test_scenarios.py::test_grid_retains_every_cell_including_losers`, `::test_hindsight_scenarios_diagnostic_flagged` (PR 1); `test_export_auditor_roundtrip.py::test_real_auditor_accepts_pair` (§12.5), `::test_tampered_capital_fails_funded_identity`, `::test_hedge_split_matches`, `test_export_auditor.py::test_missing_inputs_named` (no claim, no comparator, cash candidate, standalone claim), `::test_below_126_days_flagged_not_padded`, `::test_never_claims_audit_passed` | 1 (grid), 2 |
| 6 | English instructions, fixtures, EN/JA guides, offline tests, research-only beta under `strategy-research`, catalogs, Navigator, package, plugin sync, repo checks | `test_skill_contract.py::test_layout_files_exist`, `::test_skill_md_frontmatter`, `::test_examples_regenerate_byte_identical`, `::test_skills_index_entry`; gates in §13.2 | 1 (2 re-runs) |

### 12.2 Failure matrix (`test_io_failure_modes.py`)

Each case below exits 2 with a code from §2.9:

- the manifest is missing, a directory, a FIFO, non-UTF-8, not JSON, a list, has the wrong schema,
  contains `NaN`, `1e309` or a duplicate key, or is larger than 16 MiB;
- a path is `../x`, absolute, contains a backslash, or is a symlink;
- a hash is wrong;
- a CSV fails, using the auditor's set: `nan`, `inf`, `1_000`, empty, `nav<=0`, `ret<=-1`, a bad
  date, unsorted rows, duplicate rows, both value columns, or over 200,000 rows.

A read-only output directory exits 1 and leaves no partial files.

### 12.3 Determinism and safety

- `test_determinism.py`: the same manifest gives identical bytes, in-process and in a new process
  (`sys.executable`). Changing the scenario order in the manifest changes nothing but the order.
- `test_floats.py`: an AST check that no `sum(` call is made on floats.
- `test_py39_syntax.py`.
- `test_no_network.py`: no `socket`, `urllib`, `http` or `subprocess` imports under `scripts/*.py`.
- `test_redaction.py`: credentials in rationales and notes are redacted; an 8-digit capital stays
  numeric; no raw instrument ID appears in md or html.
- `test_render.py`: JSON, md and html agree; injection strings are escaped.
- `test_no_literal_user_paths.py`: an AST and text scan. The forbidden pattern is assembled at
  runtime from parts (a slash, "Users" or "home", a slash, a name, a slash), so the test file itself
  does not trip `check_no_absolute_paths.py:14`.

### 12.4 Unit tests

- Metrics: NAV 100 → 120 → 90 → 108 gives a 25% drawdown and +8%. Also checked: the recovery date,
  an unrecovered drawdown at the end, the longest underwater spell and CAGR under 365 days.
- Signed-difference labels: 20% → 15% is "−5.0 percentage points".
- Risk contributions sum to 1, with a negative hedge contribution.
- The flag `capital_balanced_risk_concentrated`.
- Rolling-window edges.
- Risk-limit equality: `limit = value` → no breach; `limit = value − 1e-11` → breach.
- Leave-one-out under all three funding rules.
- Grid `pro_rata` and `equal` splits.

### 12.5 Cross-skill tests (repo checkout)

Following the #1077 plan §10.4:

- A fixture runs `monkeypatch.syspath_prepend` on the directory
  `skills/trading-strategy-auditor/scripts`.
- It asserts that the directory exists, so nothing is skipped silently. The auditor is on main.
- On teardown it removes the `auditor_*` modules from `sys.modules`.

`test_auditor_parity.py` (PR 1) covers the §3.1 parity checks.

`test_export_auditor_roundtrip.py` (PR 2):

- **Fixture.** A weekday calendar from 2024-01-02 to 2024-12-31 (about 260 return days, at least
  126), with:
  - equity, diversifier and candidate strategies, plus a passive control;
  - cash as `declared_zero`;
  - a month-end rebalance;
  - 10/5/0 bps costs;
  - one stress window of 30 or more sessions;
  - a claim file (goal `diversifier`, `claim_scope: portfolio`, all required claim fields).
- **Run.** `analyze` and `export-auditor`, then the real `audit.py --manifest
  .../audit_manifest.json --output-dir tmp`, through `subprocess.run([sys.executable, ...])`.
- **Assertions on the auditor's `audit.json`:**
  - both spa artifacts are `verified`;
  - `series_validation` probes for `base` and `withc` all PASS;
  - A10 `funded_identity` is PASS;
  - for each portfolio, the auditor's `metrics` (`total_return`, `max_drawdown`, `peak_date`,
    `trough_date`, `recovery_date`, `return_count`) equal our scenario metrics within 1e-9 (the
    auditor rounds to 10 decimals, `audit.py:31-38`);
  - A10 `incremental.observed.max_drawdown_change` equals our signed difference;
  - the net returns recomputed from the exported CSV equal our `scenarios/<id>_nav.csv`
    `net_return` within 1e-12.
- **Hedge variant.** With goal `hedge`, `hedge_split` is PASS. Its `normal_period_annualized_drag`
  and per-window differences equal ours within 1e-9.
- **Negative.** Editing `initial_capital` on `withc` makes `funded_identity` FAIL with blocker
  `funded_identity_mismatch`.

### 12.6 Coverage and runtime

Coverage floor 70% (`config/ci-test-policy.yaml`), target 90%. The suite should run in under 60 s.

## 13. Registration

### 13.1 Checklist

Counts move from N to N+1. On main: 85 skills (`skills/trading-skills-navigator/SKILL.md:21`,
`docs/en/skill-catalog.md:13`, `docs/ja/skill-catalog.md:13`), backtesting plugin 16
(`plugins/backtesting/.codex-plugin/plugin.json:21-37`). If #1086 merges first, both move by one
more (86 → 87, 17 → 18) and `nav_order` becomes 107. Rebase and recount before the final push.

| Step | File(s) | Edit or command |
|---|---|---|
| 1 | `skills-index.yaml` | Insert after `strategy-pivot-designer` (`:2192`) and before `strategy-research-journal` (if present) or `technical-analyst` (`:2221`). Entry: `display_name: Strategy Portfolio Analyzer`, `category: strategy-research`, `status: beta`, `operational_role: {type: research_only}`, summary, `timeframe: research`, `difficulty: advanced`. Integrations: `local_calculation` (calculation, not_required, "Standard-library CLI; works offline") and `csv_input` (local_file, required, "Dated net NAV or return CSVs per strategy, optional holdings snapshots and calendar CSV; JSON manifest with SHA-256 bindings"). Inputs: `portfolio_manifest`, `daily_series_csv`, `optional_holdings_csv`. Outputs: `allocation_comparison_report`, `scenario_nav_csv`, `auditor_portfolio_pair`, `journal_events`. `workflows: []`; no `verification` block. Enums at `scripts/validate_skills_index.py:28-73` |
| 2 | `scripts/generate_skill_docs.py` | add to `HAND_WRITTEN` (`:34-54`) |
| 3 | `docs/{en,ja}/skills/strategy-portfolio-analyzer.md` | 10-section ★ guides; `generated: false`; `nav_order: 106` (max is 105 today; 107 if #1086 merged). Every bash block has an `<!-- exec: offline -->` marker (`scripts/check_doc_cli_examples.py:14-24`); subcommands are parsed through `add_parser` (`:458-467`) |
| 4 | `docs/{en,ja}/skills/index.md` | run `python3 scripts/generate_skill_docs.py` (no flags), then **revert the duplicate "Stockbee 20pct Study" catalog row it appends**, and any other unrelated refreshed rows |
| 5 | `docs/en/skill-catalog.md`, `docs/ja/skill-catalog.md` | count at `:13`; row in `## 6. Edge Research Pipeline` / `## 6. エッジリサーチパイプライン` after Trading Strategy Auditor (`:252`) or after the journal row; API-matrix row (EN near `:416`, JA near `:330`); use-case bullet under "I want to validate a strategy" |
| 6 | README.md, README.ja.md, CLAUDE.md, role matrix | `python3 scripts/generate_catalog_from_index.py` |
| 7 | quality dashboards | `python3 scripts/generate_quality_dashboard.py` |
| 8 | navigator count | `skills/trading-skills-navigator/SKILL.md:21` |
| 9 | navigator snapshot | `python3 skills/trading-skills-navigator/scripts/build_snapshot.py` |
| 10 | `plugins/backtesting/.codex-plugin/plugin.json` | add `"./skills/strategy-portfolio-analyzer"` to the sorted list (after `strategy-pivot-designer`) |
| 11 | plugin descriptions | `plugins/backtesting/.claude-plugin/plugin.json:4`, `.codex-plugin/plugin.json:4`, `.claude-plugin/marketplace.json:47`: 16 → 17 (or 17 → 18) |
| 12 | plugin copies | `python3 scripts/sync_plugin_skills.py` |
| 13 | packages | `python3 scripts/package_skills.py --skill strategy-portfolio-analyzer` and `--skill trading-skills-navigator` |
| 14 | `pyproject.toml` testpaths | add `skills/strategy-portfolio-analyzer/scripts/tests` (list at `:81`; auditor at `:158`; enforced by `scripts/tests/test_root_pytest_inventory.py`) |
| 15 | `scripts/check_skill_deps.py` | `"strategy-portfolio-analyzer": [SmokeContract("skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py", ("--help",), expect_out=("usage:", "analyze"))]`, inserted after `stockbee-setup-fluency-trainer` (`:392`) and before `technical-analyst` (`:399`). Same shape as the auditor's entry (`:434-440`) |
| 16 | detect-secrets | **no change needed.** The `exclude` at `.pre-commit-config.yaml:51` already covers `.json`, `.csv` and `.md`, so expected JSON with full sha256 values and the journal `events.json` are excluded in both `skills/` and `plugins/backtesting/skills/`. HTML shows only 12-hex prefixes. Do not commit `.jsonl` or `.sha256` files. If the hook still flags a file, add a scoped alternative `^(skills\|plugins/backtesting/skills)/strategy-portfolio-analyzer/assets/examples/.*\.html$`, matching the #1086 precedent |
| 17 | `CHANGELOG.md` | `## [Unreleased]` entry: new research-only beta skill and manifest v1.0 (PR 2 adds the exports) |
| 18 | skillsets, workflows | none (`skillsets/strategy-research.yaml` unchanged). SKILL.md documents the optional handoff to the auditor and the journal |

The no-absolute-paths hook (`.pre-commit-config.yaml:62-68`) excludes `/tests?/` but **not**
`references/`, `assets/` or `docs/`. Keep every example path relative.

### 13.2 Gate commands

```bash
python3 scripts/validate_skills_index.py --strict-metadata --strict-workflows
python3 scripts/generate_skill_docs.py --check
python3 scripts/generate_catalog_from_index.py --check
python3 scripts/check_skill_catalog.py
python3 scripts/generate_quality_dashboard.py --check
python3 skills/trading-skills-navigator/scripts/build_snapshot.py --check
python3 scripts/package_skills.py --check
python3 scripts/check_package_drift_for_changed_skills.py
python3 scripts/sync_plugin_skills.py --check
python3 scripts/check_skill_deps.py check
python3 scripts/check_skill_deps.py smoke --skill strategy-portfolio-analyzer
python3 scripts/check_cli_error_conventions.py
python3 scripts/check_complexity_ratchet.py
python3 scripts/check_doc_cli_examples.py validate
python3 scripts/check_skill_doc_parity.py --check
python3 scripts/check_private_data_paths.py
pre-commit run detect-secrets --all-files
python3 -m pytest skills/strategy-portfolio-analyzer/scripts/tests \
  skills/trading-strategy-auditor/scripts/tests \
  skills/trading-skills-navigator/scripts/tests scripts/tests/test_root_pytest_inventory.py -q
python3 scripts/ci_test_matrix.py run strategy-portfolio-analyzer
ruff check . && ruff format --check . && codespell --toml pyproject.toml skills/ scripts/
bandit -c pyproject.toml -r skills/strategy-portfolio-analyzer --exclude "*/tests/*"
pre-commit run --all-files
git fetch origin main && git merge-tree --write-tree origin/main HEAD
```

## 14. PR split

Estimate:

| Part | Lines |
|---|---|
| Engine | 2,400-2,900 |
| Tests | 2,300-2,800 |
| SKILL.md and references | 900-1,100 |
| Guides | 500-700 |
| Examples (mostly data) | 1,000-1,500 |
| Registration | ~120 |
| Generated | ~4,000 |

This is too large for one review.

**PR 1, core and registration (`Refs #1078`).**

Files:

- `SKILL.md`, `requirements.txt`, `assets/manifest-template.json`;
- `references/{manifest-schema, series-and-alignment, portfolio-math, analysis-metrics,
  report-schema}.md`;
- scripts `portfolio_analyzer.py` (`validate`, `analyze`), `spa_io`, `spa_series`, `spa_manifest`,
  `spa_scenarios`, `spa_engine`, `spa_metrics`, `spa_redundancy`, `spa_risk`, `spa_holdings`,
  `spa_report`, `spa_render`, `spa_redact`;
- tests: `conftest`, `spa_fixtures`, `build_examples`, `test_engine`, `test_scenarios`,
  `test_manifest`, `test_redundancy`, `test_holdings`, `test_risk`, `test_metrics`,
  `test_io_failure_modes`, `test_determinism`, `test_floats`, `test_py39_syntax`,
  `test_no_network`, `test_redaction`, `test_render`, `test_no_literal_user_paths`,
  `test_auditor_parity`, `test_skill_contract`;
- `assets/examples/issue-60-30-10/`;
- every §13.1 registration step;
- both guides and the CHANGELOG.

Acceptance rows 1-4, the grid and hindsight half of row 5, and row 6. SKILL.md, the guides and the
catalog rows say plainly that the auditor and journal exports arrive in the follow-up.

**PR 2, exports (`Closes #1078`).**

Files:

- `spa_export_auditor.py`, `spa_export_journal.py`, the CLI subcommands;
- `references/auditor-export.md`, `references/journal-export.md`;
- `assets/contracts/strategy_research_journal_event_1.0.pin.json`;
- `assets/examples/auditor-roundtrip/` (claim.json and the expected export);
- `test_export_auditor.py`, `test_export_auditor_roundtrip.py`, `test_export_journal.py`,
  `test_journal_contract_live.py`;
- updates to the guides, SKILL.md, CHANGELOG and package, and a plugin re-sync.

Acceptance row 5, export half. Every checkbox is matched before `Closes`.

If the owner prefers one PR, commit in these two halves.

## 15. Risks and open questions (recommended decision first)

- **Q1. Copy vs import of auditor code.** Recommended: copy, with `test_auditor_parity.py`. Packages
  must be self-contained. The risk is silent drift when the auditor changes; the parity test makes
  it loud.
- **Q2. Cost convention.** Recommended: `Σ_i bps_i × |trade_i|`, each leg charged once, cash free by
  default, trades sized on the pre-cost NAV with the cost taken pro rata. The alternatives (one-way
  turnover × bps, or solving the implicit equation exactly) are documented but not built.
- **Q3. Initial funding.** Recommended: `from_parent`. The base pays nothing; the candidate pays once
  for its incremental move at the anchor, which shows in its first return. The anchor NAV stays `C`,
  so the auditor sees equal declared capital.
- **Q4. Sharpe risk-free rate.** Recommended: zero, for parity with the auditor's convention
  (`daily-series-schema.md:34`), plus a separate `excess_vs_cash` metric.
- **Q5. Controls in the journal.** Recommended: register them as trials with `class:
  planned_control`. This overstates the trial count rather than hiding measurements, which is
  conservative for A6.
- **Q6. Near-identical thresholds.** Recommended: correlation 0.995 and tracking error 1% a year,
  overridable, with loosening disclosed.
- **Q7. Calendar-based month-end.** Recommended. A date-based schedule would look ahead at the last
  month of a truncated series.
- **Q8. Output folder name.** Recommended: `strategy_portfolio_analysis_<sha12>/`, the auditor's
  precedent, rather than the `<skill>_<type>_<date>` convention of `CLAUDE.md:52`. It is
  deterministic and needs no clock.
- **Q9. Ordering against #1086.** Whichever merges second rebases and renumbers the count, the
  `nav_order`, the plugin description and the skills-index position. The PR body has a checklist
  for this.
- **Q10. Instrument IDs in summaries.** Recommended: hashed labels in md and html, and no IDs in
  JSON unless `--holdings-detail` is given.
- **Q11. Rejection vs report.** Recommended: input problems exit 2 with no report. Analysis gaps
  (unknown overlap, unverified stress, missing auditor inputs) are findings, not rejections.
- **Q12. Skillset.** Recommended: do not add it to `skillsets/strategy-research.yaml` in this issue.
- **Risk: libm in examples.** Only rounded JSON depends on `pow`. The CSVs use `+ − × ÷` only.
  Fixtures avoid `random.gauss`.
- **Risk: the auditor's strict `alignment`.** It needs identical date sets, so the export always
  writes both CSVs from one engine date array.
- **Risk: the 200-character limit on `rebalance` and `cost_model`.** Avoided by the digest form
  (§9.1).

### Critical Files for Implementation
- skills/trading-strategy-auditor/scripts/auditor_series.py
- skills/trading-strategy-auditor/scripts/auditor_manifest.py
- skills/trading-strategy-auditor/scripts/auditor_checks_more.py
- skills/trading-strategy-auditor/scripts/auditor_pipeline.py
- skills/strategy-research-journal/scripts/journal_model.py (on branch feat/1077-strategy-research-journal, 4e14c086)

## 16. Review round 1 (revision 2)

This section is the "Review round 1" requested after revision 1 (the number 14 is already the PR
split, so it is numbered 16). Where it conflicts with the earlier text, this section wins, and the
implementation follows it.

### 16.1 Findings that change the design

- **P1-1. No regex text in committed pin files.** The no-absolute-paths hook matches the user-path
  prefixes. The journal pin therefore never serializes regex text. It pins a sha256 of the journal's
  canonical pattern list (the journal's own `has_sensitive` pattern sources, joined in declared order
  with a newline). `test_journal_contract_live.py` recomputes that sha256 from the live journal
  module and compares. `spa_redact.py` assembles its own user-path rule from parts at runtime (P2-9).
- **P2-1. Alt-cash control per grid cell.** Every grid cell also gets an `alt-cash-<cell id>` control
  (and an `alt-passive-<cell id>` when a passive control exists). They count toward the 2,000 cap.
- **P2-2. Explicit cash assumption (decision).** A manifest that has a `funded_candidate` or a grid
  and no `cash` object is rejected with `cash_assumption_missing` (exit 2). The cash alternative is
  the central comparison, so the cash assumption must be explicit.
- **P2-3. Parent, not base.** `base_portfolio` in an auditor export is the scenario's parent.
  `--scenario` accepts a `funded_candidate`, a grid cell, or a `user_alternative` that has a
  candidate; it does not accept leave-one-out or generated controls. `--against parent|cash|passive`
  selects the comparison (default `parent`).
- **P2-4. Audit manifest fragment.** The fragment sets the top-level `run_id` (the `--audit-run-id`,
  else the `analysis_id`) and `requested_mode: standard_audit`. Each exported series copies the
  strategy or benchmark metadata `value_column`, `flow_treatment`, `initial_capital`, `start_date`
  and `total_return`. The `provenance.stress_windows` entry is copied from the analysis manifest
  `provenance.stress_windows`, mapping `fixed_before_outcomes` to the auditor's
  `fixed_before_testing`.
- **P2-5. Export honesty.** `spa_export` carries `selection_status`, `class` and the count of measured
  alternatives. A `chosen_after_outcomes` scenario, or a grid cell, adds `trial_history` to
  `missing_inputs`. A stress window or a normal period under 5 sessions adds `stress_window_short`.
- **P2-6. Journal events.** Events are emitted in topological parent order, with cycle detection.
  `selection_id`, `selected_trial_id` and `selected_run_id` are spelled out in `journal-export.md`.
  The generated IDs use a separator that is invalid in scenario IDs. Note text is capped at 2,000
  characters.
- **P2-7. Retrospective import.** Journal import is a `retrospective_import`. It sets
  `completeness_contradicted` in the journal counts. This is documented and asserted in the live
  contract test.
- **P2-8. Stable generated IDs.** Generated IDs derive from the source scenario or strategy ID, and
  from a 12-hex hash of it when the result would exceed 40 characters. A collision with a user ID is
  `duplicate_id`. Reordering the manifest does not change any ID.
- **P2-9. User-path redaction.** `spa_redact` has a user-path rule assembled at runtime from parts.
- **P2-10. Month-end with gaps.** A calendar rebalance date is the last return date of its period.
  The "next session" is found on the calendar, skipping explained-gap dates.
- **P2-11. Anchor notation.** At `t = 0` the reported NAV is `C`. The internal post-funding NAV is
  `N_0 = C - K_0`, and the reconciliation at `t = 1` uses `N_0`.
- **P2-12. Clone test.** `nav_with / nav_base == (C - K_0) / C` within 1e-12 on every date. The
  invariance claim is restricted to changing returns on later dates.
- **P2-13. Zero-volatility sleeves.** The covariance row and column of a zero-volatility sleeve are
  set to zero. A risk contribution is labeled `hedge` only below `-1e-12`.
- **P2-14. Staging and caps.** Outputs are written into a staging directory and then renamed, so a
  failed write leaves no partial set under the final name. `scenarios x dates x sleeves` is capped at
  10,000,000 (`analysis_too_large`). Audit-trail files are written by default only up to 2,000,000
  cells; above that they need `--audit-trail always`, and the report says they were skipped.

### 16.2 Decisions

- **Scope.** PR 1 writes JSON, Markdown and CSVs. There is no HTML (the issue allows Markdown or
  static HTML). `spa_render.py` renders Markdown only, and escapes everything user-supplied.
- **Weights name every sleeve.** A scenario `weights` object must name every strategy, plus `cash`
  when cash is a declared-zero sleeve. Absent keys are an error (`field_invalid:<path>`), not 0.
  A moves-derived scenario may omit `weights`.
- **Base in the lead summary.** The base scenario is always eligible for the lead summary.

### 16.3 Nits

- `read_csv_rows`, `parse_number` and `NUMBER_RE` live in `auditor_io.py`, not `auditor_series.py`.
- `flow_treatment` is read at `auditor_manifest.py:651`.
- A `calendar` of kind `weekdays` or `all_days` is converted to a `sessions_artifact` with an
  `artifact_id` in the exported manifest fragment (PR 2).
- The journal `appended` result is a list. `data_period` is `{start, end}`. Fingerprints are
  `{"kind": "sha256", "value": ...}`.
- `max_drawdown_change` is decimal in the auditor and percentage points in this report. The export
  converts between them.
- `cost_model` strings avoid runs of 8 or more digits, which the redaction patterns would mangle.
- `single_episode_concentration` is undefined, with a reason, when the total excess is not positive.
- The 10-decimal JSON rounding and libm `pow` can differ in the last digit across platforms. Only
  rounded JSON contains `pow` results; the CSVs use `+ - * /` only. The risk is stated in
  `portfolio-math.md`.
- The overlap test uses a tolerance (0.6000000000000001 is a valid 60%).
