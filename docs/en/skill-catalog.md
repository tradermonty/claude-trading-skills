---
layout: default
title: Skill Catalog
parent: English
nav_order: 2
lang_peer: /ja/skill-catalog/
permalink: /en/skill-catalog/
---

# Skill Catalog
{: .no_toc }

A comprehensive catalog of all 106 Claude Trading Skills organized by category. Badge indicators show API requirements at a glance.
{: .fs-6 .fw-300 }

> Use English skill names ("CANSLIM", "VCP", "FinViz", etc.) for best search results on this page.
{: .note }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## Badge Legend

| Badge | Meaning |
|-------|---------|
| <span class="badge badge-free">No API</span> | Works without any external API keys |
| <span class="badge badge-api">FMP Required</span> | Requires a Financial Modeling Prep API key |
| <span class="badge badge-optional">FMP Optional</span> | FMP key enhances functionality but is not required |
| <span class="badge badge-optional">FINVIZ Optional</span> | FINVIZ Elite improves speed and coverage |
| <span class="badge badge-optional">Alpaca Optional</span> | Alpaca is needed only for part of the skill; a local path works without credentials |
| <span class="badge badge-api">Alpaca Required</span> | Requires an Alpaca brokerage account |
| <span class="badge badge-workflow">Workflow</span> | Workflow skill that coordinates other skills |

---

## Operational Role Matrix

<!-- skills-index:start name="operational-roles-en" -->
<!-- This matrix is auto-generated from skills-index.yaml by scripts/generate_catalog_from_index.py. Do not edit by hand. -->

| Skill | Operational role | Standalone rationale |
|---|---|---|
| `adaptive-position-sizer` | `research_only` | — |
| `ai-judgment-backtester` | `research_only` | — |
| `ai-trade-opportunity-ranker` | `research_only` | — |
| `backtest-expert` | `workflow_step` | — |
| `blind-backtest-replication` | `research_only` | — |
| `breadth-chart-analyst` | `standalone` | Directly analyzes user-supplied breadth charts without a workflow handoff. |
| `breakout-breadth-analyzer` | `standalone` | Computes a market-wide breakout success-rate reading on demand from supplied events, daily bars, or a fetched universe. |
| `breakout-trade-planner` | `workflow_step` | — |
| `canslim-screener` | `workflow_step` | — |
| `contrarian-setup-gate` | `workflow_step` | — |
| `cot-contrarian-detector` | `workflow_step` | — |
| `cross-sectional-edge-miner` | `research_only` | — |
| `crypto-regime-analyzer` | `standalone` | Provides an independent crypto regime assessment on demand. |
| `data-quality-checker` | `standalone` | Checks documents or compares dated equity panels offline. |
| `dividend-growth-pullback-screener` | `workflow_step` | — |
| `dividend-growth-ranker` | `standalone` | Ranks an explicitly dated universe and dividend snapshot on demand using the fixed G1 research rules. |
| `downtrend-duration-analyzer` | `research_only` | — |
| `drawdown-circuit-breaker` | `workflow_step` | — |
| `dual-axis-skill-reviewer` | `workflow_step` | — |
| `earnings-calendar` | `standalone` | Fetches an earnings calendar as an independent event-planning utility. |
| `earnings-trade-analyzer` | `workflow_step` | — |
| `economic-calendar-fetcher` | `standalone` | Fetches economic events as an independent planning utility. |
| `edge-candidate-agent` | `workflow_step` | — |
| `edge-concept-synthesizer` | `internal_component` | — |
| `edge-hint-extractor` | `workflow_step` | — |
| `edge-pipeline-orchestrator` | `research_only` | — |
| `edge-signal-aggregator` | `standalone` | Directly consolidates selected local research outputs into a ranked dashboard. |
| `edge-strategy-designer` | `internal_component` | — |
| `edge-strategy-reviewer` | `internal_component` | — |
| `event-edge-miner` | `research_only` | — |
| `execution-feasibility-analyzer` | `research_only` | — |
| `exit-manager` | `standalone` | Evaluates user-supplied long positions without broker execution or workflow handoffs. |
| `exposure-coach` | `workflow_step` | — |
| `failed-rally-screener` | `research_only` | — |
| `finviz-screener` | `standalone` | Builds a screener URL directly from a user's standalone screening request. |
| `forward-test-designer` | `workflow_step` | — |
| `ftd-detector` | `standalone` | Runs an independent follow-through-day assessment when requested. |
| `futures-position-sizer` | `workflow_step` | — |
| `fxmacrodata-calendar` | `standalone` | Fetches official macro calendar data directly for event-risk planning. |
| `genetic-strategy-search` | `research_only` | — |
| `ibd-distribution-day-monitor` | `standalone` | Runs an independent distribution-day risk assessment for QQQ or SPY. |
| `institutional-flow-tracker` | `standalone` | Produces an independent institutional ownership and flow assessment on demand. |
| `intraday-market-state-builder` | `research_only` | — |
| `japan-trader-tax-guide` | `standalone` | Educational Japan tax-planning reference for solo traders holding US stocks; no workflow handoff or broker execution. |
| `kanchi-dividend-review-monitor` | `workflow_step` | — |
| `kanchi-dividend-sop` | `workflow_step` | — |
| `kanchi-dividend-us-tax-accounting` | `workflow_step` | — |
| `lookahead-bias-tester` | `research_only` | — |
| `macro-regime-detector` | `workflow_step` | — |
| `manifoldbt-backtester` | `research_only` | — |
| `market-breadth-analyzer` | `workflow_step` | — |
| `market-environment-analysis` | `workflow_step` | — |
| `market-news-analyst` | `workflow_step` | — |
| `market-top-detector` | `workflow_step` | — |
| `mt5-robot-tester` | `research_only` | — |
| `news-reaction-failure-analyzer` | `workflow_step` | — |
| `options-strategy-advisor` | `standalone` | Provides self-contained options education, pricing, and scenario analysis. |
| `pair-trade-screener` | `standalone` | Screens and analyzes pair-trade candidates as a self-contained tool. |
| `parabolic-short-trade-planner` | `standalone` | Runs its own screening and conditional short-planning lifecycle. |
| `pead-screener` | `workflow_step` | — |
| `portfolio-complement-search` | `research_only` | — |
| `portfolio-ledger-reconciler` | `research_only` | — |
| `portfolio-manager` | `workflow_step` | — |
| `position-sizer` | `workflow_step` | — |
| `pre-trade-discipline-gate` | `workflow_step` | — |
| `quant-method-selector` | `research_only` | — |
| `rebound-episode-analyzer` | `research_only` | — |
| `relative-strength-ranker` | `standalone` | Ranks an explicitly dated complete universe on demand before optional setup screening. |
| `research-sequence-runner` | `research_only` | — |
| `residual-edge-analyzer` | `research_only` | — |
| `scenario-analyzer` | `workflow_step` | — |
| `sector-analyst` | `workflow_step` | — |
| `signal-postmortem` | `workflow_step` | — |
| `skill-designer` | `internal_component` | — |
| `skill-idea-miner` | `internal_component` | — |
| `skill-integration-tester` | `standalone` | Validates selected skill handoffs directly as a repository maintenance tool. |
| `stanley-druckenmiller-investment` | `workflow_step` | — |
| `start-date-risk-analyzer` | `research_only` | — |
| `stockbee-20pct-study` | `workflow_step` | — |
| `stockbee-episodic-pivot-analyzer` | `workflow_step` | — |
| `stockbee-exhaustion-hammer-screener` | `workflow_step` | — |
| `stockbee-momentum-burst-screener` | `workflow_step` | — |
| `stockbee-setup-fluency-trainer` | `workflow_step` | — |
| `strategy-ablation-analyzer` | `research_only` | — |
| `strategy-pivot-designer` | `research_only` | — |
| `strategy-portfolio-analyzer` | `research_only` | — |
| `strategy-research-journal` | `workflow_step` | — |
| `strategy-robustness-tester` | `research_only` | — |
| `strategy-signal-library` | `research_only` | — |
| `technical-analyst` | `workflow_step` | — |
| `theme-detector` | `workflow_step` | — |
| `trade-hypothesis-ideator` | `workflow_step` | — |
| `trade-performance-coach` | `workflow_step` | — |
| `trade-signal-monitor` | `research_only` | — |
| `trader-memory-core` | `workflow_step` | — |
| `trading-skills-navigator` | `standalone` | Acts as the direct user on-ramp that recommends, but does not join, workflows. |
| `trading-strategy-auditor` | `workflow_step` | — |
| `uptrend-analyzer` | `workflow_step` | — |
| `us-market-bubble-detector` | `standalone` | Produces an independent market bubble-risk assessment on demand. |
| `us-stock-analysis` | `standalone` | Produces a self-contained research report for a requested US equity. |
| `us-undervalued-growth-screener` | `standalone` | Executes an end-to-end US GARP screen from a minimal request. In Claude Code it runs a local direct-FMP pipeline that keeps bulk payloads out of model context, then completes selected SEC/IR underwriting and publishes only a scope-correct audited result. |
| `value-dividend-screener` | `workflow_step` | — |
| `vcp-intraday-entry` | `standalone` | Optional alert/paper-review check on a frozen VCP plan; never submits orders and is deliberately not a workflow step. |
| `vcp-screener` | `workflow_step` | — |
| `volatility-target-sizer` | `standalone` | Sizing calculator on a user-supplied price CSV with no upstream or downstream workflow handoffs; it does not consume or produce other skills' reports. |
| `weekly-performance-digest` | `standalone` | Generates a standalone weekly digest from supplied closed-trade records. |
<!-- skills-index:end name="operational-roles-en" -->

---

## 1. Stock Screening

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **[CANSLIM Screener]({{ '/en/skills/canslim-screener/' | relative_url }})** | Full 7-component CANSLIM growth stock scoring (C, A, N, S, L, I, M). Composite 0-100 ratings with bear market protection. Phase 3 implements 100% of O'Neil's methodology | <span class="badge badge-api">FMP Required</span> |
| **[VCP Screener]({{ '/en/skills/vcp-screener/' | relative_url }})** | Detects Mark Minervini's Volatility Contraction Pattern on the S&P 500 or all US-listed stocks. Adds a broader setup-candidate tier (relaxed VCP, cup with handle, short base), a Focus List to read first, and a Breakouts Today table, with Finviz chart links | <span class="badge badge-api">FMP Required</span> |
| **[Relative Strength Ranker]({{ '/en/skills/relative-strength-ranker/' | relative_url }})** | Ranks a complete declared US-stock roster using aligned adjusted prices, multi-period returns, and actual 0-100 percentiles. Preserves original ranks after display filters and audits coverage. Offline snapshot calculation with optional FMP acquisition; beta | <span class="badge badge-optional">FMP Optional</span> |
| **[Stockbee Momentum Burst Screener]({{ '/en/skills/stockbee-momentum-burst-screener/' | relative_url }})** | Stockbee-style short-term momentum burst screening: 4% breakout, dollar breakout, and range-expansion triggers scored 0-100 (A/B/Watch) with setup-quality and risk-distance filters. Candidate generation only — routes survivors to technical-analyst and position-sizer | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">Local JSON Optional</span> |
| **[Stockbee Exhaustion Hammer Screener]({{ '/en/skills/stockbee-exhaustion-hammer-screener/' | relative_url }})** | Stockbee-style selling-exhaustion hammer screening for liquid stocks with prior momentum, pullback depth, undercut/reclaim behavior, long lower-wick reversal geometry, and risk-distance filters. Candidate generation only | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">Local JSON Optional</span> |
| **[Failed Rally Screener]({{ '/en/skills/failed-rally-screener/' | relative_url }})** | Tracks US stocks and ETFs after a heated weekly run-up and correction, flags failed rebounds and records daily and weekly 20-period SMA breakdowns on completed bars. Research watchlist only; no sizing or orders. Experimental | <span class="badge badge-optional">FMP Optional</span> |
| **[Finviz Screener]({{ '/en/skills/finviz-screener/' | relative_url }})** | Translates natural language (Japanese/English) into FinViz filter URLs. 500+ filter codes across fundamentals, technicals, and descriptives. **Theme cross-screening** (30+ themes × 268 sub-themes) for narrative-based searches like "AI × Logistics" or "Data Centers × Power". Opens results in Chrome | <span class="badge badge-optional">FINVIZ Optional</span> |
| **Value Dividend Screener** | Multi-phase dividend stock screening: value characteristics (P/E, P/B), income (yield), growth (3-year trends), sustainability, and quality scoring | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">FINVIZ Recommended</span> |
| **[US Undervalued Growth Screener]({{ '/en/skills/us-undervalued-growth-screener/' | relative_url }})** | Claude Code-native GARP screen for US small/mid caps: direct-FMP discovery pipeline with local cache, FY1 estimate normalization, verified liquidity, forward same-basis valuation, SBC-adjusted FCF, prepublication audit, and a self-contained evidence bundle | <span class="badge badge-optional">FMP Recommended</span> |
| **Dividend Growth Pullback Screener** | Finds dividend growth stocks (12%+ annual growth, 1.5%+ yield) at oversold technical levels (RSI <= 40). Two-stage FINVIZ + FMP pipeline | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">FINVIZ Recommended</span> |
| **Earnings Trade Analyzer** | Scores post-earnings stocks using 5 weighted factors: Gap Size (25%), Pre-Earnings Trend (30%), Volume Trend (20%), MA200 Position (15%), MA50 Position (10%). A/B/C/D grades | <span class="badge badge-api">FMP Required</span> |
| **PEAD Screener** | Screens for Post-Earnings Announcement Drift patterns using weekly candle analysis. Stage-based monitoring: MONITORING, SIGNAL_READY, BREAKOUT, EXPIRED | <span class="badge badge-api">FMP Required</span> |
| **FTD Detector** | Detects Follow-Through Day signals for market bottom confirmation using William O'Neil's methodology. Dual-index tracking with quality scoring (0-100) | <span class="badge badge-api">FMP Required</span> |
| **Institutional Flow Tracker** | Tracks institutional ownership changes using 13F SEC filings. Tier-based quality framework weights superinvestors (Berkshire, Baupost) higher than index funds | <span class="badge badge-api">FMP Required</span> |

---

## 2. Market Analysis

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **Sector Analyst** | Analyzes sector/industry performance charts to assess market positioning and rotation patterns based on market cycle theory (Early/Mid/Late Cycle, Recession) | <span class="badge badge-free">No API</span> |
| **Breadth Chart Analyst** | Analyzes S&P 500 Breadth Index and Uptrend Stock Ratio charts for market health. Identifies bull market phases: Healthy Breadth, Narrowing, Distribution | <span class="badge badge-free">No API</span> |
| **Technical Analyst** | Pure technical analysis of weekly price charts. Identifies trends, support/resistance, chart patterns, and momentum indicators. Covers Elliott Wave, Dow Theory, candlesticks | <span class="badge badge-optional">FMP Optional</span> |
| **[Market News Analyst]({{ '/en/skills/market-news-analyst/' | relative_url }})** | Collects and analyzes market-moving news from the past 10 days via WebSearch. Impact scoring: (Price Impact x Breadth) x Forward Significance | <span class="badge badge-free">No API</span> |
| **Market Environment Analysis** | Comprehensive global macro briefing covering equity indices, FX, commodities, yields, and sentiment with structured reporting templates | <span class="badge badge-free">No API</span> |
| **[Market Breadth Analyzer]({{ '/en/skills/market-breadth-analyzer/' | relative_url }})** | Quantifies market breadth health using a data-driven 6-component scoring system (0-100) from publicly available CSV data | <span class="badge badge-free">No API</span> |
| **[Breakout Breadth Analyzer]({{ '/en/skills/breakout-breadth-analyzer/' | relative_url }})** | Measures how often recent US-stock 63-session high breakouts kept a gain after costs five sessions later, pooled over 20 sessions before the open of a chosen day and compared with the previous 20 sessions. Reproduces the research series from an events CSV, or detects events from local daily bars with point-in-time universe snapshots or an FMP daily update. A historical event share, not a probability or a buy signal; experimental | <span class="badge badge-optional">FMP Optional</span> |
| **Uptrend Analyzer** | Diagnoses breadth health using Uptrend Ratio Dashboard tracking ~2,800 US stocks across 11 sectors. 5-component composite scoring with warning overlays | <span class="badge badge-free">No API</span> |
| **Macro Regime Detector** | Detects structural macro regime transitions (1-2 year horizon) using 6-component cross-asset ratio analysis (RSP/SPY, yield curve, credit, size factor, sector rotation) | <span class="badge badge-optional">FMP Optional</span> |
| **[US Market Bubble Detector]({{ '/en/skills/us-market-bubble-detector/' | relative_url }})** | Data-driven bubble risk assessment using Minsky/Kindleberger framework. Two-phase evaluation: quantitative scoring (0-12) + strict qualitative adjustment (0-3). Five risk phases | <span class="badge badge-free">No API</span> |
| **Market Top Detector** | Detects market top probability using O'Neil Distribution Days, Minervini Leading Stock Deterioration, and Defensive Rotation. 6-component tactical timing system | <span class="badge badge-api">FMP Required</span> |
| **[IBD Distribution Day Monitor]({{ '/en/skills/ibd-distribution-day-monitor/' | relative_url }})** | Daily IBD Distribution Day detection for QQQ/SPY with 25-session expiration and 5% invalidation. Risk classification (NORMAL/CAUTION/HIGH/SEVERE) and TQQQ/QQQ exposure recommendation | <span class="badge badge-api">FMP Required</span> |
| **[Downtrend Duration Analyzer]({{ '/en/skills/downtrend-duration-analyzer/' | relative_url }})** | Analyzes historical downtrend durations (peak-to-trough) and generates interactive HTML histograms segmented by sector and market cap | <span class="badge badge-api">FMP Required</span> |
| **[COT Contrarian Detector]({{ '/en/skills/cot-contrarian-detector/' | relative_url }})** | Detects crowded large-speculator positioning across 65 CFTC futures markets via COT Index (3-year/26-week), implementing step 1 of Jason Shapiro's contrarian methodology | <span class="badge badge-api">FMP Required</span> |
| **[News Reaction Failure Analyzer]({{ '/en/skills/news-reaction-failure-analyzer/' | relative_url }})** | Judges whether a crowded market failed to react to favorable news via a Monte-Carlo-verified drift-significance test, implementing step 2 of Jason Shapiro's contrarian methodology | <span class="badge badge-api">FMP Required</span> |
| **[Contrarian Setup Gate]({{ '/en/skills/contrarian-setup-gate/' | relative_url }})** | Synthesizes crowding, news-failure, and price-action verdicts into one setup_status via a fail-closed precedence state machine, implementing the decision center of Jason Shapiro's contrarian methodology. Beta. Pure offline calculation | <span class="badge badge-free">No API</span> |
| **[Crypto Regime Analyzer]({{ '/en/skills/crypto-regime-analyzer/' | relative_url }})** | Quantifies crypto market regime health from six components using free, keyless public data, with an offline snapshot fallback | <span class="badge badge-free">No API</span> |

---

## 3. Theme & Strategy

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **[Theme Detector]({{ '/en/skills/theme-detector/' | relative_url }})** | Detects trending bullish and bearish market themes with 3-dimensional scoring: Theme Heat (0-100), Lifecycle Maturity, and Confidence. 14+ cross-sector themes | <span class="badge badge-optional">FMP Optional</span> <span class="badge badge-optional">FINVIZ Recommended</span> |
| **[Scenario Analyzer]({{ '/en/skills/scenario-analyzer/' | relative_url }})** | Builds 18-month scenario projections from news headlines. Dual-agent architecture with 1st/2nd/3rd order effects and recommended tickers | <span class="badge badge-free">No API</span> |
| **[Backtest Expert]({{ '/en/skills/backtest-expert/' | relative_url }})** | Professional-grade strategy validation framework with hypothesis definition, parameter robustness checks, walk-forward testing, and failure post-mortems | <span class="badge badge-free">No API</span> |
| **[manifoldbt Backtester]({{ '/en/skills/manifoldbt-backtester/' | relative_url }})** | Runs a declarative strategy spec over OHLCV bars with the manifoldbt Rust engine and emits the eight inputs backtest-expert scores | <span class="badge badge-free">No API</span> |
| **[MT5 Robot Tester]({{ '/en/skills/mt5-robot-tester/' | relative_url }})** | Batch-tests local MetaTrader 5 Expert Advisors through a resumable three-round pipeline with fail-closed file handling, deterministic gates, and cross-run learnings. Requires Windows, MT5, EA files, and broker tick data | <span class="badge badge-free">No API</span> |
| **[Stockbee 20% Study]({{ '/en/skills/stockbee-20pct-study/' | relative_url }})** | Builds a daily +20%/-20% mover model book, classifies catalyst and chart context, updates forward outcomes, and mines cohorts for research prompts. Study workflow only — not a buy/sell signal service | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">Local JSON Optional</span> |
| **Options Strategy Advisor** | Educational options tool using Black-Scholes pricing. Calculates Greeks (Delta, Gamma, Theta, Vega, Rho), supports 17+ strategies, P/L simulation | <span class="badge badge-optional">FMP Optional</span> |
| **Pair Trade Screener** | Statistical arbitrage via cointegration testing. Calculates hedge ratios, mean-reversion speed (half-life), and z-score entry/exit signals | <span class="badge badge-api">FMP Required</span> |
| **Stanley Druckenmiller Investment** | Encodes Druckenmiller's macro positioning philosophy: liquidity analysis, asymmetric risk/reward, conviction sizing, and loss-cutting discipline | <span class="badge badge-free">No API</span> |
| **Strategy Pivot Designer** | Detects backtest stagnation and generates structurally different pivot proposals. 4 deterministic triggers, 3 pivot techniques across 8 strategy archetypes | <span class="badge badge-free">No API</span> |
| **[Strategy Portfolio Analyzer]({{ '/en/skills/strategy-portfolio-analyzer/' | relative_url }})** | Compares explicit, fully funded, long-only allocations of one capital across strategies: a candidate funded from named sources, same-capital cash and passive alternatives, leave-one-out and a fixed grid. Reports returns-based and holdings-based redundancy separately, risk contributions, signed metric differences, crisis benefit versus normal-period drag and limit breaches. Never optimizes weights or authorizes trading. Beta. Exports one A10 pair for the auditor; the journal export arrives later | <span class="badge badge-free">No API</span> |
| **[Portfolio Complement Search]({{ '/en/skills/portfolio-complement-search/' | relative_url }})** | Compare adding one strategy at a time with keeping the original portfolio, holding cash or funding a passive alternative. See which combinations of candidate, funding source and weight reduced drawdown or improved Sharpe after costs, and why others were excluded. Experimental. | <span class="badge badge-free">No API</span> |

---

## 4. Portfolio & Execution

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **[Exit Manager]({{ '/en/skills/exit-manager/' | relative_url }})** | Evaluate exit rules for saved long positions without placing broker orders. | <span class="badge badge-free">No API</span> |
| **Portfolio Manager** | Portfolio analysis with Alpaca MCP Server integration. Asset allocation, sector diversification, risk metrics, HOLD/ADD/TRIM/SELL recommendations, rebalancing plans | <span class="badge badge-optional">Alpaca Optional</span> |
| **[Trader Memory Core]({{ '/en/skills/trader-memory-core/' | relative_url }})** | Persistent thesis lifecycle tracker: register screener outputs as IDEA, manage state transitions through ENTRY_READY → ACTIVE → CLOSED, attach position sizing, schedule reviews, and generate postmortem reports with MAE/MFE | <span class="badge badge-optional">FMP Optional</span> |
| **[Trade Performance Coach]({{ '/en/skills/trade-performance-coach/' | relative_url }})** | Post-trade coach: reviews closed trades, partial exits, and monthly aggregates across 5 axes (process, risk, execution, behavior patterns, review quality), emits OK/WARN/REVIEW_REQUIRED/RULE_VIOLATION/COOL_DOWN verdict and next-session operating rules with human decision gate. | <span class="badge badge-free">No API</span> |
| **[Drawdown Circuit Breaker]({{ '/en/skills/drawdown-circuit-breaker/' | relative_url }})** | Account-level risk gate that reads trader-memory-core state and returns TRADING_ALLOWED / COOLDOWN / HALTED from realized P&L, losing-streak, and weekly/monthly drawdown rules | <span class="badge badge-free">No API</span> |
| **[Weekly Performance Digest]({{ '/en/skills/weekly-performance-digest/' | relative_url }})** | Aggregate the week's closed trades into win rate, expectancy, profit factor, R-multiple, and MAE/MFE, with win/loss pattern analysis by source skill, exit reason, thesis type, sector, and mechanism. Pure local calculation | <span class="badge badge-free">No API</span> |
| **[Position Sizer]({{ '/en/skills/position-sizer/' | relative_url }})** | Risk-based position sizing using Fixed Fractional, ATR-based, and Kelly Criterion methods. Portfolio constraints (max position %, max sector %). Works offline | <span class="badge badge-free">No API</span> |
| **[Futures Position Sizer]({{ '/en/skills/futures-position-sizer/' | relative_url }})** | Contract-based futures position sizing from direction/entry/stop using a verified 23-market contract-spec table (multiplier, tick size, tick value). Explicit flags or contrarian-setup-gate READY_FOR_PLAN handoff. Beta. Works offline | <span class="badge badge-free">No API</span> |
| **[Volatility Target Sizer]({{ '/en/skills/volatility-target-sizer/' | relative_url }})** | Calculates holding weights and trade quantities for one asset or a fixed-weight portfolio from local CSVs. A research-only mode uses benchmark volatility for increases and strategy volatility for cuts | <span class="badge badge-free">No API</span> |
| **[Breakout Trade Planner]({{ '/en/skills/breakout-trade-planner/' | relative_url }})** | Generates Minervini-style breakout trade plans from VCP screener output. Worst-case entry Gate, stop-limit bracket templates (pre_place / post_confirm), portfolio heat management | <span class="badge badge-free">No API</span> |
| **[VCP Intraday Entry]({{ '/en/skills/vcp-intraday-entry/' | relative_url }})** | Checks a frozen daily VCP plan against completed US 5-minute bars and same-slot relative volume (close above pivot, upper 40% of range, RVOL >= 1.5x). Offline signal, replay and alert-only live modes; never submits orders. Beta | <span class="badge badge-free">No API</span> |
| **[Parabolic Short Trade Planner]({{ '/en/skills/parabolic-short-trade-planner/' | relative_url }})** | Daily Parabolic Short screener (5-factor weighted score) plus pre-market plan generator that emits three conditional triggers per candidate (5-min ORL break, first red 5-min, VWAP fail). Alpaca ETB-only short check via `requests` (no SDK), SEC Rule 201 SSR tracker, blocking vs advisory manual confirmation reasons | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">Alpaca Optional</span> |
| **[Exposure Coach]({{ '/en/skills/exposure-coach/' | relative_url }})** | Synthesizes outputs from breadth, regime, top-risk, and flow skills into a one-page Market Posture summary with net exposure ceiling (0-100%), growth-vs-value bias, and NEW_ENTRY_ALLOWED / REDUCE_ONLY / CASH_PRIORITY recommendation | <span class="badge badge-free">No API</span> |
| **[US Stock Analysis]({{ '/en/skills/us-stock-analysis/' | relative_url }})** | Comprehensive US equity research: fundamentals, technicals, peer comparisons, and structured investment memos with bull/bear cases | <span class="badge badge-free">No API</span> |
| **Earnings Calendar** | Fetches upcoming earnings announcements via FMP API. Focuses on mid-cap+ companies (>$2B market cap), organized by date and timing (BMO/AMC) | <span class="badge badge-api">FMP Required</span> |
| **Economic Calendar Fetcher** | Fetches economic events (FOMC, NFP, CPI, GDP) for 7-90 days via FMP API. Impact assessment (High/Medium/Low) with market implications analysis | <span class="badge badge-api">FMP Required</span> |
| **[FXMacroData Calendar]({{ '/en/skills/fxmacrodata-calendar/' | relative_url }})** | Fetches official-source macro release-calendar events using FXMacroData for trade planning and event-risk filters. Public USD calendar rows work without a key. Beta | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FXMacroData Key Optional</span> |
| **[Pre-Trade Discipline Gate]({{ '/en/skills/pre-trade-discipline-gate/' | relative_url }})** | Applies a deterministic pre-trade checklist and fail-closed decision gate before a planned order can proceed | <span class="badge badge-free">No API</span> |

---

## 5. Dividend Investing

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **[Dividend Growth Ranker]({{ '/en/skills/dividend-growth-ranker/' | relative_url }})** | Applies the fixed G1 dividend-growth rules to a dated local snapshot: four completed calendar years with an initiation-year guard, 3-year regular-DPS CAGR of at least 5%, non-decreasing annual DPS, prior-year yield of at least 0.5%, and a regular dividend within 180 days. Produces auditable ranks and up to ten 10% target weights with a BIL remainder. Beta; offline research screen. FMP MCP is an optional external data-preparation route | <span class="badge badge-free">No API</span> |
| **Kanchi Dividend SOP** | Converts Kanchi-style 5-step dividend investing into a repeatable US-stock workflow. Screening, quality checks, valuation mapping, profit filters, pullback entry planning | <span class="badge badge-optional">FMP Recommended</span> |
| **Kanchi Dividend Review Monitor** | Forced-review anomaly detection for T1-T6 triggers with deterministic OK/WARN/REVIEW outputs. Local rule-engine script with unit tests for trigger boundaries | <span class="badge badge-optional">FMP Recommended</span> |
| **Kanchi Dividend US Tax Accounting** | US dividend tax classification and account-location workflow. Qualified vs ordinary assumptions, holding-period checks, and account placement tradeoffs | <span class="badge badge-free">No API</span> |
| **[Japan Trader Tax Guide]({{ '/en/skills/japan-trader-tax-guide/' | relative_url }})** | Educational guide for Japan-resident solo traders holding US stocks: New NISA vs 特定口座, 10% US withholding and 外国税額控除, and swing-trade capital-gains basics (not tax advice). Beta | <span class="badge badge-free">No API</span> |

---

## 6. Edge Research Pipeline

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **Edge Candidate Agent** | Converts daily market observations into reproducible research tickets. Exports `strategy.yaml` + `metadata.json` with interface contract validation | <span class="badge badge-optional">FMP Optional</span> |
| **Edge Hint Extractor** | Extracts hints from market summary and anomaly data into `hints.yaml` for downstream concept synthesis | <span class="badge badge-free">No API</span> |
| **Edge Concept Synthesizer** | Synthesizes research tickets and hints into unified `edge_concepts.yaml` for strategy design | <span class="badge badge-free">No API</span> |
| **Edge Strategy Designer** | Designs strategy drafts (`strategy_drafts/*.yaml`) from edge concepts with entry/exit rules and risk parameters | <span class="badge badge-free">No API</span> |
| **Edge Strategy Reviewer** | Deterministic quality gate evaluating 8 criteria (C1-C8): edge plausibility, overfitting risk, sample adequacy, regime dependency, exit calibration, risk concentration, execution realism, invalidation quality. PASS/REVISE/REJECT verdicts | <span class="badge badge-free">No API</span> |
| **Edge Pipeline Orchestrator** | Orchestrates the full edge research pipeline end-to-end with review-revision feedback loop (max 2 iterations). Supports resume, review-only, and dry-run modes | <span class="badge badge-free">No API</span> |
| **[Edge Signal Aggregator]({{ '/en/skills/edge-signal-aggregator/' | relative_url }})** | Aggregates outputs from edge-candidate-agent, theme-detector, sector-analyst, and institutional-flow-tracker with configurable weighting, deduplication, and contradiction handling into a ranked conviction dashboard | <span class="badge badge-free">No API</span> |
| **[Signal Postmortem]({{ '/en/skills/signal-postmortem/' | relative_url }})** | Records and analyzes post-trade outcomes for signals generated by edge pipeline and screeners. Classifies outcomes (true positive, false positive, regime mismatch), generates weight feedback for edge-signal-aggregator and skill improvement backlog entries | <span class="badge badge-optional">FMP Optional</span> |
| **[Intraday Market State Builder]({{ '/en/skills/intraday-market-state-builder/' | relative_url }})** | Replay a watchlist at a chosen time using only observations already received. Inspect price, volume and data quality for each symbol. | <span class="badge badge-free">No API</span> |
| **[Adaptive Position Sizer]({{ '/en/skills/adaptive-position-sizer/' | relative_url }})** | Replay the same stock signals with fixed risk, a simple rule and Ridge regression. Compare Sharpe and drawdown after costs and check how much risk each policy took. | <span class="badge badge-free">No API</span> |
| **[AI Judgment Backtester]({{ '/en/skills/ai-judgment-backtester/' | relative_url }})** | Compare intraday selections and timing after costs across the original rules, a feature-only ranking and recorded AI judgments. | <span class="badge badge-free">No API</span> |
| **[AI Trade Opportunity Ranker]({{ '/en/skills/ai-trade-opportunity-ranker/' | relative_url }})** | Compare a watchlist or shortlist across four intraday setups. See who moved into or out of each review list and which results are missing. | <span class="badge badge-free">No API</span> <span class="badge badge-optional">Jev Optional</span> |
| **[Trade Signal Monitor]({{ '/en/skills/trade-signal-monitor/' | relative_url }})** | Keep symbols in watchlist order and track new, persistent and expired candidates separately for each intraday setup. | <span class="badge badge-free">No API</span> |
| **[Rebound Episode Analyzer]({{ '/en/skills/rebound-episode-analyzer/' | relative_url }})** | Group repeat signals within each decline. Compare initial entries with add-ons under one capital limit and export completed recovery periods. | <span class="badge badge-free">No API</span> |
| **[Residual Edge Analyzer]({{ '/en/skills/residual-edge-analyzer/' | relative_url }})** | Separates a strategy return series into declared baseline exposure and residual edge via OLS attribution with HAC inference, rolling stability, alternate-baseline sensitivity, and regime breakdowns. Answers whether returns contain alpha independent of market, momentum, or sector exposure | <span class="badge badge-free">No API</span> |
| **[Cross-Sectional Edge Miner]({{ '/en/skills/cross-sectional-edge-miner/' | relative_url }})** | Compare three stock rankings against simple momentum using historical cohorts, rank IC and cost stresses | <span class="badge badge-free">No API</span> |
| **[Event Edge Miner]({{ '/en/skills/event-edge-miner/' | relative_url }})** | Compare post-earnings returns against industry peers by surprise, reaction and reporting density | <span class="badge badge-free">No API</span> |
| **[Quant Method Selector]({{ '/en/skills/quant-method-selector/' | relative_url }})** | Chooses statistical tests, feature diagnostics, machine learning, and validation for a trading research question. Returns a simple baseline, a rejected alternative, leakage-aware validation, and a first experiment. Research design only: no data fetching, model training, or backtest engine; experimental | <span class="badge badge-free">No API</span> |
| **[Blind Backtest Replication]({{ '/en/skills/blind-backtest-replication/' | relative_url }})** | Compare a frozen independent implementation with the author’s backtest after all reviewers submit. Identify the first mismatch and export A1 replay evidence. | <span class="badge badge-free">No API</span> |
| **[Lookahead Bias Tester]({{ '/en/skills/lookahead-bias-tester/' | relative_url }})** | Check whether removing or changing future data alters earlier decisions, orders or NAV. Report untested inputs and export A2 perturbation evidence. | <span class="badge badge-free">No API</span> |
| **[Execution Feasibility Analyzer]({{ '/en/skills/execution-feasibility-analyzer/' | relative_url }})** | Replay orders against available prices, cash and settlement dates. Compare feasible fills with idealized results and export a ledger and A4 fills. | <span class="badge badge-free">No API</span> |
| **[Portfolio Ledger Reconciler]({{ '/en/skills/portfolio-ledger-reconciler/' | relative_url }})** | Rebuild daily cash, holdings and NAV from recorded fills, settlements and corporate actions. Trace the first discrepancy against independent snapshots to the relevant events. | <span class="badge badge-free">No API</span> |
| **[Strategy Ablation Analyzer]({{ '/en/skills/strategy-ablation-analyzer/' | relative_url }})** | Measure each rule's contribution to net returns and drawdowns. Check interactions and compare against holding cash or matching market exposure. | <span class="badge badge-free">No API</span> |
| **[Strategy Robustness Tester]({{ '/en/skills/strategy-robustness-tester/' | relative_url }})** | Compare a fixed strategy with nearby parameter values, delayed fills, price noise and random entry timing. See whether the advantage over the benchmark changes sign and which reruns are missing. Experimental. | <span class="badge badge-free">No API</span> |
| **[Strategy Signal Library]({{ '/en/skills/strategy-signal-library/' | relative_url }})** | Check six daily indicators using only observations available at each decision. Explain breakouts, volume comparisons and crossings, including why some conditions remain unknown. Experimental. | <span class="badge badge-free">No API</span> |
| **[Genetic Strategy Search]({{ '/en/skills/genetic-strategy-search/' | relative_url }})** | Compare genetic and random searches over the same daily rules, costs and trial budget. Track failed trials and test frozen finalists on separate validation dates. Experimental. | <span class="badge badge-free">No API</span> |
| **[Research Sequence Runner]({{ '/en/skills/research-sequence-runner/' | relative_url }})** | Resume research at a verified stage and issue a single final request for a frozen candidate. Preserve missing audit evidence. Experimental. | <span class="badge badge-free">No API</span> |
| **[Forward Test Designer]({{ '/en/skills/forward-test-designer/' | relative_url }})** | Plans a forward test before it starts. Estimates the independent trades and calendar time needed, checks false alarms and power with a seeded simulation, and fixes looks and stop rules in a hashed plan. Never starts observation or trades. Experimental | <span class="badge badge-free">No API</span> |
| **[Start Date Risk Analyzer]({{ '/en/skills/start-date-risk-analyzer/' | relative_url }})** | Compare 3-, 6- and 12-month net results, drawdowns and time to recover starting capital. Separate slices of ongoing strategy history from independent new-account replays. Experimental. | <span class="badge badge-free">No API</span> |
| **[Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }})** | Audits a completed backtest before forward testing: binds evidence files to the run by SHA-256, recomputes metrics from dated NAV or return series, and ends with one research disposition (INVALID_BACKTEST, INSUFFICIENT_EVIDENCE, ARCHIVE, HOLD, SHADOW_REVIEW_CANDIDATE). Beta; SHADOW_REVIEW_CANDIDATE needs complete, predeclared evidence, so most runs end INSUFFICIENT_EVIDENCE or HOLD, and it never authorizes live trading | <span class="badge badge-free">No API</span> |
| **[Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }})** | Keeps an offline, append-only research journal for a strategy family: hypothesis revisions, every trial and run, holdout views, selections and rejections with reasons. Counts attempts transparently, flags validation periods already seen, and never authorizes trading. Exports a `strategy_trial_ledger` file for the auditor's check A6. Beta; quant-plan linking and the discovery ledger mapping arrive later | <span class="badge badge-free">No API</span> |

---

## 7. Quality & Workflow

| Skill | Description | API Requirements |
|-------|-------------|-----------------|
| **Data Quality Checker** | Reviews market commentary, checks historical equity panels and compares prices, membership and corporate actions across provider snapshots offline | <span class="badge badge-free">No API</span> |
| **Dual Axis Skill Reviewer** | Reviews skill quality using dual-axis method: deterministic auto scoring (5-category, 0-100) + optional LLM deep review. Powers the automated skill improvement loop | <span class="badge badge-free">No API</span> |
| **Skill Designer** | Designs new Claude skills from structured idea specifications. Produces complete skill directories (SKILL.md, references, scripts, tests) following repository conventions | <span class="badge badge-free">No API</span> |
| **Skill Idea Miner** | Mines Claude Code session logs for skill idea candidates. Extracts, scores, and backlogs new skill ideas from recent coding sessions | <span class="badge badge-free">No API</span> |
| **Skill Integration Tester** | Validates multi-skill workflows defined in CLAUDE.md by checking skill existence, inter-skill data contracts (JSON schema compatibility), and handoff integrity | <span class="badge badge-free">No API</span> |
| **[Trade Hypothesis Ideator]({{ '/en/skills/trade-hypothesis-ideator/' | relative_url }})** | Rank hypotheses from evidence, design a strategy from a goal, or validate a research blueprint offline. YAML export is limited to unlinked cards. | <span class="badge badge-free">No API</span> |
| **[Stockbee Episodic Pivot Analyzer]({{ '/en/skills/stockbee-episodic-pivot-analyzer/' | relative_url }})** | Analyzes episodic-pivot candidates and their catalyst, price, volume, and follow-through evidence | <span class="badge badge-optional">FMP Optional</span> |
| **[Stockbee Setup Fluency Trainer]({{ '/en/skills/stockbee-setup-fluency-trainer/' | relative_url }})** | Builds repeatable Stockbee setup-recognition practice from local examples with optional FMP enrichment | <span class="badge badge-optional">FMP Optional</span> |
| **[Trading Skills Navigator]({{ '/en/skills/trading-skills-navigator/' | relative_url }})** | The on-ramp: from a natural-language trading goal, recommends the right workflow, skillset, API profile, and setup path. Deterministic recommender with honest "no workflow yet" gaps; no-API and beginner paths | <span class="badge badge-free">No API</span> |
| **Weekly Trade Strategy** | Structured template and workflow for weekly trade strategy reports | <span class="badge badge-workflow">Workflow</span> |

---

## Which Skill Should I Use?

### I want to find growth stocks

- **[CANSLIM Screener]({{ '/en/skills/canslim-screener/' | relative_url }})** -- O'Neil's 7-component growth stock scoring
- **[VCP Screener]({{ '/en/skills/vcp-screener/' | relative_url }})** -- Minervini's volatility contraction breakout patterns
- **[FinViz Screener]({{ '/en/skills/finviz-screener/' | relative_url }})** -- Flexible natural language screening for any growth criteria

### I want dividend income

- **[US Undervalued Growth Screener]({{ '/en/skills/us-undervalued-growth-screener/' | relative_url }})** -- Audited GARP screen for US small/mid caps
- **Value Dividend Screener** -- High-yield value stocks with sustainability checks
- **Dividend Growth Pullback Screener** -- Growth-focused dividend stocks at oversold entry points
- **[Dividend Growth Ranker]({{ '/en/skills/dividend-growth-ranker/' | relative_url }})** -- Fixed G1 regular-dividend growth ranking from a dated local snapshot, with candidate-level audit and target weights
- **Kanchi Dividend SOP** -- Systematic 5-step dividend stock selection process

### I want to understand market conditions

- **Breadth Chart Analyst** -- Market breadth health diagnosis
- **Sector Analyst** -- Sector rotation pattern assessment
- **Market Environment Analysis** -- Comprehensive global macro briefing
- **Uptrend Analyzer** -- Quantified breadth scoring across 11 sectors

### I want to analyze a specific stock

- **[US Stock Analysis]({{ '/en/skills/us-stock-analysis/' | relative_url }})** -- Full fundamental and technical research report
- **Technical Analyst** -- Pure chart-based analysis with pattern identification

### I want to manage my portfolio

- **Portfolio Manager** -- Real-time holdings analysis and rebalancing with Alpaca integration
- **[Position Sizer]({{ '/en/skills/position-sizer/' | relative_url }})** -- Risk-based position sizing with portfolio constraints
- **[Futures Position Sizer]({{ '/en/skills/futures-position-sizer/' | relative_url }})** -- Contract-based futures position sizing (multiplier/tick-value aware)
- **[Volatility Target Sizer]({{ '/en/skills/volatility-target-sizer/' | relative_url }})** -- Holding weight and trade quantity from a chosen target volatility (user-supplied CSV, sizing arithmetic only)
- **[Trader Memory Core]({{ '/en/skills/trader-memory-core/' | relative_url }})** -- Track theses from idea to postmortem with persistent state

### I want to find trending themes

- **[Theme Detector]({{ '/en/skills/theme-detector/' | relative_url }})** -- Cross-sector theme detection with lifecycle assessment
- **[Scenario Analyzer]({{ '/en/skills/scenario-analyzer/' | relative_url }})** -- News-driven 18-month scenario projections

### I want to trade earnings momentum

- **Earnings Trade Analyzer** -- 5-factor scoring of post-earnings reactions
- **PEAD Screener** -- Post-earnings pullback-to-breakout pattern detection
- **Earnings Calendar** -- Upcoming earnings dates with timing information

### I want to validate a strategy

- **[Backtest Expert]({{ '/en/skills/backtest-expert/' | relative_url }})** -- Professional-grade backtesting framework
- **[manifoldbt Backtester]({{ '/en/skills/manifoldbt-backtester/' | relative_url }})** -- Executes a strategy spec and produces the metrics backtest-expert scores
- **Strategy Pivot Designer** -- Generate new approaches when optimization stalls
- **[Strategy Portfolio Analyzer]({{ '/en/skills/strategy-portfolio-analyzer/' | relative_url }})** -- Compare what funding a candidate does to a multi-strategy portfolio, against cash and passive controls
- **[Portfolio Complement Search]({{ '/en/skills/portfolio-complement-search/' | relative_url }})** -- Shortlist additions to a portfolio under a fixed trial budget and funding rules
- **[Intraday Market State Builder]({{ '/en/skills/intraday-market-state-builder/' | relative_url }})** -- Check what the watchlist showed before a late trade or correction arrived
- **[Adaptive Position Sizer]({{ '/en/skills/adaptive-position-sizer/' | relative_url }})** -- Test whether adjusting risk per trade improves results after costs under unchanged entry and exit rules
- **[AI Judgment Backtester]({{ '/en/skills/ai-judgment-backtester/' | relative_url }})** -- Check whether AI adds value after costs and delays under the same position limits
- **[AI Trade Opportunity Ranker]({{ '/en/skills/ai-trade-opportunity-ranker/' | relative_url }})** -- See which five of thirty rebound candidates to review first
- **[Trade Signal Monitor]({{ '/en/skills/trade-signal-monitor/' | relative_url }})** -- Find the charts that just qualified and check which results have expired
- **[Rebound Episode Analyzer]({{ '/en/skills/rebound-episode-analyzer/' | relative_url }})** -- Check how many declines support a rebound strategy and what add-ons contributed
- **[Blind Backtest Replication]({{ '/en/skills/blind-backtest-replication/' | relative_url }})** -- Compare blinded submissions against a frozen reference run
- **[Lookahead Bias Tester]({{ '/en/skills/lookahead-bias-tester/' | relative_url }})** -- Test earlier decisions against changes to future inputs
- **[Execution Feasibility Analyzer]({{ '/en/skills/execution-feasibility-analyzer/' | relative_url }})** -- Check whether orders could be funded and filled
- **[Portfolio Ledger Reconciler]({{ '/en/skills/portfolio-ledger-reconciler/' | relative_url }})** -- Trace the first cash, holdings or NAV discrepancy in a simulated account
- **[Strategy Ablation Analyzer]({{ '/en/skills/strategy-ablation-analyzer/' | relative_url }})** -- Compare a strategy with and without each rule under the same capital and cost assumptions
- **[Strategy Robustness Tester]({{ '/en/skills/strategy-robustness-tester/' | relative_url }})** -- Test whether small changes reverse a strategy’s advantage over the same benchmark
- **[Strategy Signal Library]({{ '/en/skills/strategy-signal-library/' | relative_url }})** -- Check whether each daily signal was knowable at the decision time
- **[Genetic Strategy Search]({{ '/en/skills/genetic-strategy-search/' | relative_url }})** -- Compare genetic and random searches for daily rules with equal trial budgets
- **[Research Sequence Runner]({{ '/en/skills/research-sequence-runner/' | relative_url }})** -- Resume a study without repeating the final evaluation
- **[Forward Test Designer]({{ '/en/skills/forward-test-designer/' | relative_url }})** -- Work out how long a forward test must run and when to stop
- **[Start Date Risk Analyzer]({{ '/en/skills/start-date-risk-analyzer/' | relative_url }})** -- Check how often starting in different months led to a first-year loss and how long recovery took
- **[Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }})** -- Keep an append-only record of every trial, revision, rejection and holdout view

---

## API Requirements Matrix

[Check FMP access by mode, including saved files, alternatives and request estimates]({{ '/en/fmp-access/' | relative_url }}).

[AI Trade Opportunity Ranker]({{ '/en/skills/ai-trade-opportunity-ranker/' | relative_url }}) can run offline. Only the optional Jev mode requires `TYPESAFE_API_KEY`.

| Skill | FMP | FINVIZ Elite | Alpaca |
|-------|-----|--------------|--------|
| Adaptive Position Sizer | -- | -- | -- |
| AI Judgment Backtester | -- | -- | -- |
| AI Trade Opportunity Ranker | -- | -- | -- |
| Backtest Expert | -- | -- | -- |
| Breadth Chart Analyst | -- | -- | -- |
| Breakout Breadth Analyzer | Optional | -- | -- |
| Breakout Trade Planner | -- | -- | -- |
| CANSLIM Screener | Required | -- | -- |
| Contrarian Setup Gate | -- | -- | -- |
| COT Contrarian Detector | Required | -- | -- |
| Cross-Sectional Edge Miner | -- | -- | -- |
| Crypto Regime Analyzer | -- | -- | -- |
| Data Quality Checker | -- | -- | -- |
| Dividend Growth Pullback Screener | Required | Recommended | -- |
| Dividend Growth Ranker | -- | -- | -- |
| Downtrend Duration Analyzer | Required | -- | -- |
| Drawdown Circuit Breaker | -- | -- | -- |
| Dual Axis Skill Reviewer | -- | -- | -- |
| Earnings Calendar | Required | -- | -- |
| Earnings Trade Analyzer | Required | -- | -- |
| Economic Calendar Fetcher | Required | -- | -- |
| FXMacroData Calendar | -- | -- | -- |
| Edge Candidate Agent | Optional | -- | -- |
| Edge Concept Synthesizer | -- | -- | -- |
| Edge Hint Extractor | -- | -- | -- |
| Edge Pipeline Orchestrator | -- | -- | -- |
| Edge Signal Aggregator | -- | -- | -- |
| Edge Strategy Designer | -- | -- | -- |
| Edge Strategy Reviewer | -- | -- | -- |
| Exposure Coach | -- | -- | -- |
| Failed Rally Screener | Optional | -- | -- |
| Finviz Screener | -- | Optional | -- |
| Forward Test Designer | -- | -- | -- |
| FTD Detector | Required | -- | -- |
| Futures Position Sizer | -- | -- | -- |
| IBD Distribution Day Monitor | Required | -- | -- |
| Institutional Flow Tracker | Required | -- | -- |
| Kanchi Dividend Review Monitor | Recommended | -- | -- |
| Kanchi Dividend SOP | Recommended | -- | -- |
| Kanchi Dividend US Tax Accounting | -- | -- | -- |
| Macro Regime Detector | Optional | -- | -- |
| manifoldbt Backtester | -- | -- | -- |
| Market Breadth Analyzer | -- | -- | -- |
| Market Environment Analysis | -- | -- | -- |
| Market News Analyst | -- | -- | -- |
| Market Top Detector | Required | -- | -- |
| MT5 Robot Tester | -- | -- | -- |
| News Reaction Failure Analyzer | Required | -- | -- |
| Options Strategy Advisor | Optional | -- | -- |
| Pair Trade Screener | Required | -- | -- |
| Parabolic Short Trade Planner | Required | -- | Optional |
| PEAD Screener | Required | -- | -- |
| Portfolio Complement Search | -- | -- | -- |
| Portfolio Ledger Reconciler | -- | -- | -- |
| Portfolio Manager | -- | -- | Optional |
| Position Sizer | -- | -- | -- |
| Pre-Trade Discipline Gate | -- | -- | -- |
| Event Edge Miner | -- | -- | -- |
| Quant Method Selector | -- | -- | -- |
| Intraday Market State Builder | -- | -- | -- |
| Rebound Episode Analyzer | -- | -- | -- |
| Relative Strength Ranker | Optional | -- | -- |
| Residual Edge Analyzer | -- | -- | -- |
| Scenario Analyzer | -- | -- | -- |
| Sector Analyst | -- | -- | -- |
| Signal Postmortem | Optional | -- | -- |
| Skill Designer | -- | -- | -- |
| Skill Idea Miner | -- | -- | -- |
| Skill Integration Tester | -- | -- | -- |
| Stanley Druckenmiller Investment | -- | -- | -- |
| Start Date Risk Analyzer | -- | -- | -- |
| Stockbee 20% Study | Required | -- | -- |
| Stockbee Episodic Pivot Analyzer | Optional | -- | -- |
| Stockbee Exhaustion Hammer Screener | Required | -- | -- |
| Stockbee Momentum Burst Screener | Required | -- | -- |
| Stockbee Setup Fluency Trainer | Optional | -- | -- |
| Strategy Ablation Analyzer | -- | -- | -- |
| Strategy Pivot Designer | -- | -- | -- |
| Strategy Portfolio Analyzer | -- | -- | -- |
| Technical Analyst | Optional | -- | -- |
| Theme Detector | Optional | Recommended | -- |
| Trade Hypothesis Ideator | -- | -- | -- |
| Trade Performance Coach | -- | -- | -- |
| Trade Signal Monitor | -- | -- | -- |
| Trader Memory Core | Optional | -- | -- |
| Trading Skills Navigator | -- | -- | -- |
| Uptrend Analyzer | -- | -- | -- |
| US Market Bubble Detector | -- | -- | -- |
| US Stock Analysis | -- | -- | -- |
| US Undervalued Growth Screener | Recommended | -- | -- |
| Value Dividend Screener | Required | Recommended | -- |
| VCP Intraday Entry | -- | -- | -- |
| VCP Screener | Required | -- | -- |
| Volatility Target Sizer | -- | -- | -- |
| Weekly Performance Digest | -- | -- | -- |
| Exit Manager | -- | -- | -- |
| Blind Backtest Replication | -- | -- | -- |
| Lookahead Bias Tester | -- | -- | -- |
| Execution Feasibility Analyzer | -- | -- | -- |
| Trading Strategy Auditor | -- | -- | -- |
| Strategy Research Journal | -- | -- | -- |
| Strategy Robustness Tester | -- | -- | -- |
| Strategy Signal Library | -- | -- | -- |
| Genetic Strategy Search | -- | -- | -- |
| Research Sequence Runner | -- | -- | -- |
| Japan Trader Tax Guide | -- | -- | -- |

"--" means not required. "Required" means the skill cannot run without that provider; "Recommended" means the provider is the preferred path but a fallback exists; "Optional" means it only enhances functionality.
