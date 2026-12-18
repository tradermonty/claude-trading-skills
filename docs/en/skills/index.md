---
layout: default
title: Skill Guides
parent: English
nav_order: 3
has_children: true
lang_peer: /ja/skills/
permalink: /en/skills/
---

# Skill Guides
{: .no_toc }

Practical guides for individual skills with real-world examples, workflow explanations, and tips for power users.

Hand-written guides (marked with ★) follow a detailed 10-section structure. Auto-generated guides provide an overview, prerequisites, workflow, and resource listing extracted from each skill's SKILL.md.

---

## Available Guides

| Skill | Description | API |
|-------|-------------|-----|
| [Backtest Expert]({{ '/en/skills/backtest-expert/' | relative_url }}) ★ | Expert guidance for systematic backtesting of trading strategies | <span class="badge badge-free">No API</span> |
| [Breadth Chart Analyst]({{ '/en/skills/breadth-chart-analyst/' | relative_url }}) | This skill should be used when analyzing market breadth charts, specifically the S&P 500 Breadth Index (200-Day MA... | <span class="badge badge-free">No API</span> |
| [Breakout Breadth Analyzer]({{ '/en/skills/breakout-breadth-analyzer/' | relative_url }}) ★ | Measure how often recent US-stock 63-session high-update breakouts kept a gain five sessions later (the breakout... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Breakout Trade Planner]({{ '/en/skills/breakout-trade-planner/' | relative_url }}) | Generate Minervini-style breakout trade plans from VCP screener output with worst-case risk calculation, portfolio... | <span class="badge badge-free">No API</span> |
| [CANSLIM Screener]({{ '/en/skills/canslim-screener/' | relative_url }}) ★ | Screen US stocks using William O'Neil's CANSLIM growth stock methodology | <span class="badge badge-api">FMP Required</span> |
| [Contrarian Setup Gate]({{ '/en/skills/contrarian-setup-gate/' | relative_url }}) | Synthesize the three Jason Shapiro contrarian-pipeline verdicts (COT crowding, news-reaction failure, weekly... | <span class="badge badge-free">No API</span> |
| [COT Contrarian Detector]({{ '/en/skills/cot-contrarian-detector/' | relative_url }}) | Detect crowded speculative positioning in CFTC futures markets (COT report analysis) to find contrarian setups using... | <span class="badge badge-api">FMP Required</span> |
| [Cross Sectional Edge Miner]({{ '/en/skills/cross-sectional-edge-miner/' | relative_url }}) ★ | Compare historical US equity signals with simple momentum on identical month-end universes | <span class="badge badge-free">No API</span> |
| [Crypto Regime Analyzer]({{ '/en/skills/crypto-regime-analyzer/' | relative_url }}) | Quantifies crypto market regime health using free, keyless public data (CoinGecko + Binance funding) | <span class="badge badge-free">No API</span> |
| [Data Quality Checker]({{ '/en/skills/data-quality-checker/' | relative_url }}) | Validate data quality in market analysis documents and blog articles before publication, and check point-in-time... | <span class="badge badge-free">No API</span> |
| [Dividend Growth Pullback Screener]({{ '/en/skills/dividend-growth-pullback-screener/' | relative_url }}) | Use this skill to find high-quality dividend growth stocks (12%+ annual dividend growth, 1 | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">FINVIZ Optional</span> |
| [Dividend Growth Ranker]({{ '/en/skills/dividend-growth-ranker/' | relative_url }}) | Screen and rank US dividend growers using the researched G1 rules: four completed calendar years of regular... | <span class="badge badge-free">No API</span> |
| [Downtrend Duration Analyzer]({{ '/en/skills/downtrend-duration-analyzer/' | relative_url }}) | Analyze historical downtrend durations and generate interactive HTML histograms showing typical correction lengths... | <span class="badge badge-api">FMP Required</span> |
| [Drawdown Circuit Breaker]({{ '/en/skills/drawdown-circuit-breaker/' | relative_url }}) | Evaluate account-level drawdown circuit breaker rules from trader-memory-core state and decide whether new trade... | <span class="badge badge-free">No API</span> |
| [Dual Axis Skill Reviewer]({{ '/en/skills/dual-axis-skill-reviewer/' | relative_url }}) | Review skills in any project using a dual-axis method: (1) deterministic code-based checks (structure, scripts,... | <span class="badge badge-free">No API</span> |
| [Earnings Calendar]({{ '/en/skills/earnings-calendar/' | relative_url }}) | This skill retrieves upcoming earnings announcements for US stocks using the Financial Modeling Prep (FMP) API | <span class="badge badge-api">FMP Required</span> |
| [Earnings Trade Analyzer]({{ '/en/skills/earnings-trade-analyzer/' | relative_url }}) | Analyze recent post-earnings stocks using a 5-factor scoring system (Gap Size, Pre-Earnings Trend, Volume Trend,... | <span class="badge badge-api">FMP Required</span> |
| [Economic Calendar Fetcher]({{ '/en/skills/economic-calendar-fetcher/' | relative_url }}) | Fetch upcoming economic events and data releases using FMP API | <span class="badge badge-api">FMP Required</span> |
| [Edge Candidate Agent]({{ '/en/skills/edge-candidate-agent/' | relative_url }}) | Generate and prioritize US equity long-side edge research tickets from EOD observations, then export pipeline-ready... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Edge Concept Synthesizer]({{ '/en/skills/edge-concept-synthesizer/' | relative_url }}) | Abstract detector tickets and hints into reusable edge concepts with thesis, invalidation signals, and strategy... | <span class="badge badge-free">No API</span> |
| [Edge Hint Extractor]({{ '/en/skills/edge-hint-extractor/' | relative_url }}) | Extract edge hints from daily market observations and news reactions, with optional LLM ideation, and output... | <span class="badge badge-free">No API</span> |
| [Edge Pipeline Orchestrator]({{ '/en/skills/edge-pipeline-orchestrator/' | relative_url }}) | Orchestrate the full edge research pipeline from candidate detection through strategy design, review, revision, and... | <span class="badge badge-free">No API</span> |
| [Edge Signal Aggregator]({{ '/en/skills/edge-signal-aggregator/' | relative_url }}) | Aggregate and rank signals from multiple edge-finding skills (edge-candidate-agent, theme-detector, sector-analyst,... | <span class="badge badge-free">No API</span> |
| [Edge Strategy Designer]({{ '/en/skills/edge-strategy-designer/' | relative_url }}) | Convert abstract edge concepts into strategy draft variants and optional exportable ticket YAMLs for... | <span class="badge badge-free">No API</span> |
| [Edge Strategy Reviewer]({{ '/en/skills/edge-strategy-reviewer/' | relative_url }}) | Critically review strategy drafts from edge-strategy-designer for edge plausibility, overfitting risk, sample size... | <span class="badge badge-free">No API</span> |
| [Event Edge Miner]({{ '/en/skills/event-edge-miner/' | relative_url }}) ★ | Measure post-earnings drift against same-industry peers from historical release timestamps, first prints, prior... | <span class="badge badge-free">No API</span> |
| [Exit Manager]({{ '/en/skills/exit-manager/' | relative_url }}) | Evaluate exit rules for saved long positions without placing broker orders | <span class="badge badge-free">No API</span> |
| [Exposure Coach]({{ '/en/skills/exposure-coach/' | relative_url }}) | Generate a one-page Market Posture summary with net exposure ceiling, growth-vs-value bias, participation breadth,... | <span class="badge badge-free">No API</span> |
| [Failed Rally Screener]({{ '/en/skills/failed-rally-screener/' | relative_url }}) ★ | Screen US stocks and ETFs for a major run-up, a correction and a failed rebound on completed daily and weekly bars | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Finviz Screener]({{ '/en/skills/finviz-screener/' | relative_url }}) ★ | Build and open FinViz screener URLs from natural language requests | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FINVIZ Optional</span> |
| [FTD Detector]({{ '/en/skills/ftd-detector/' | relative_url }}) | Detects Follow-Through Day (FTD) signals for market bottom confirmation using William O'Neil's methodology | <span class="badge badge-api">FMP Required</span> |
| [Futures Position Sizer]({{ '/en/skills/futures-position-sizer/' | relative_url }}) | Calculate contract-based futures position sizes from a direction, entry, and stop-loss, using verified per-symbol... | <span class="badge badge-free">No API</span> |
| [Fxmacrodata Calendar]({{ '/en/skills/fxmacrodata-calendar/' | relative_url }}) | Fetch official FXMacroData macro release-calendar events for trade planning, macro regime checks, and event-risk filters | <span class="badge badge-free">No API</span> |
| [Ibd Distribution Day Monitor]({{ '/en/skills/ibd-distribution-day-monitor/' | relative_url }}) | Detect IBD-style Distribution Days for QQQ/SPY (close down at least 0 | <span class="badge badge-api">FMP Required</span> |
| [Institutional Flow Tracker]({{ '/en/skills/institutional-flow-tracker/' | relative_url }}) | Use this skill to track institutional investor ownership changes and portfolio flows using 13F filings data | <span class="badge badge-api">FMP Required</span> |
| [Kanchi Dividend Review Monitor]({{ '/en/skills/kanchi-dividend-review-monitor/' | relative_url }}) | Monitor dividend portfolios with Kanchi-style forced-review triggers (T1-T5) and convert anomalies into... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Kanchi Dividend SOP]({{ '/en/skills/kanchi-dividend-sop/' | relative_url }}) | Convert Kanchi-style dividend investing into a repeatable US-stock operating procedure | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Kanchi Dividend US Tax Accounting]({{ '/en/skills/kanchi-dividend-us-tax-accounting/' | relative_url }}) | Provide US dividend tax and account-location workflow for Kanchi-style income portfolios | <span class="badge badge-free">No API</span> |
| [Macro Regime Detector]({{ '/en/skills/macro-regime-detector/' | relative_url }}) | Detect structural macro regime transitions (1-2 year horizon) using cross-asset ratio analysis | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Manifoldbt Backtester]({{ '/en/skills/manifoldbt-backtester/' | relative_url }}) | Runs a declarative strategy spec over OHLCV bars with the manifoldbt Rust engine, pairs the fill log into round... | <span class="badge badge-free">No API</span> |
| [Market Breadth Analyzer]({{ '/en/skills/market-breadth-analyzer/' | relative_url }}) ★ | Quantifies market breadth health using TraderMonty's public CSV data | <span class="badge badge-free">No API</span> |
| [Market Environment Analysis]({{ '/en/skills/market-environment-analysis/' | relative_url }}) | Comprehensive market environment analysis and reporting tool | <span class="badge badge-free">No API</span> |
| [Market News Analyst]({{ '/en/skills/market-news-analyst/' | relative_url }}) ★ | This skill should be used when analyzing recent market-moving news events and their impact on equity markets and... | <span class="badge badge-free">No API</span> |
| [Market Top Detector]({{ '/en/skills/market-top-detector/' | relative_url }}) | Assesses heuristic market top risk using O'Neil Distribution Days, Minervini Leading Stock Deterioration, and Monty... | <span class="badge badge-api">FMP Required</span> |
| [Mt5 Robot Tester]({{ '/en/skills/mt5-robot-tester/' | relative_url }}) | Select the best MetaTrader 5 trading robots (Expert Advisors) that have not been backtested yet, by running the MT5... | <span class="badge badge-free">No API</span> |
| [News Reaction Failure Analyzer]({{ '/en/skills/news-reaction-failure-analyzer/' | relative_url }}) | Judge whether a market FAILED to react to news favorable to a crowded speculative position — step 2 of Jason... | <span class="badge badge-api">FMP Required</span> |
| [Options Strategy Advisor]({{ '/en/skills/options-strategy-advisor/' | relative_url }}) | Options trading strategy analysis and simulation tool | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Pair Trade Screener]({{ '/en/skills/pair-trade-screener/' | relative_url }}) | Statistical arbitrage tool for identifying and analyzing pair trading opportunities | <span class="badge badge-api">FMP Required</span> |
| [Parabolic Short Trade Planner]({{ '/en/skills/parabolic-short-trade-planner/' | relative_url }}) | Screen US equities for parabolic exhaustion patterns and generate conditional pre-market short plans, then evaluate... | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">Alpaca Optional</span> |
| [PEAD Screener]({{ '/en/skills/pead-screener/' | relative_url }}) | Screen post-earnings gap-up stocks for PEAD (Post-Earnings Announcement Drift) patterns | <span class="badge badge-api">FMP Required</span> |
| [Portfolio Manager]({{ '/en/skills/portfolio-manager/' | relative_url }}) | Comprehensive portfolio analysis using Alpaca MCP Server integration to fetch holdings and positions, then analyze... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">Alpaca Optional</span> |
| [Position Sizer]({{ '/en/skills/position-sizer/' | relative_url }}) ★ | Calculate risk-based position sizes for long stock trades | <span class="badge badge-free">No API</span> |
| [Pre Trade Discipline Gate]({{ '/en/skills/pre-trade-discipline-gate/' | relative_url }}) | Evaluate a local pre-trade checklist before manual order entry, blocking planless, oversized, revenge-risk,... | <span class="badge badge-free">No API</span> |
| [Quant Method Selector]({{ '/en/skills/quant-method-selector/' | relative_url }}) ★ | Choose and combine statistical analysis, feature diagnostics, machine learning, and validation methods for trading... | <span class="badge badge-free">No API</span> |
| [Relative Strength Ranker]({{ '/en/skills/relative-strength-ranker/' | relative_url }}) ★ | Rank an explicitly defined US-stock universe by multi-period Relative Strength using actual cross-sectional... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Residual Edge Analyzer]({{ '/en/skills/residual-edge-analyzer/' | relative_url }}) | Separate a strategy return series into declared baseline exposure and residual edge with returns-based OLS... | <span class="badge badge-free">No API</span> |
| [Scenario Analyzer]({{ '/en/skills/scenario-analyzer/' | relative_url }}) | Skill that analyzes 18-month scenarios from a news headline | <span class="badge badge-free">No API</span> |
| [Sector Analyst]({{ '/en/skills/sector-analyst/' | relative_url }}) | This skill should be used when analyzing sector rotation patterns and market cycle positioning | <span class="badge badge-free">No API</span> |
| [Signal Postmortem]({{ '/en/skills/signal-postmortem/' | relative_url }}) | Record and analyze post-trade outcomes for signals generated by edge pipeline and other skills | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Skill Designer]({{ '/en/skills/skill-designer/' | relative_url }}) | Design new Claude skills from structured idea specifications | <span class="badge badge-free">No API</span> |
| [Skill Idea Miner]({{ '/en/skills/skill-idea-miner/' | relative_url }}) | Mine Claude Code session logs for skill idea candidates | <span class="badge badge-free">No API</span> |
| [Skill Integration Tester]({{ '/en/skills/skill-integration-tester/' | relative_url }}) | Validate multi-skill workflows defined in CLAUDE | <span class="badge badge-free">No API</span> |
| [Stanley Druckenmiller Investment]({{ '/en/skills/stanley-druckenmiller-investment/' | relative_url }}) | Druckenmiller Strategy Synthesizer - Integrates 8 upstream skill outputs (Market Breadth, Uptrend Analysis, Market... | <span class="badge badge-free">No API</span> |
| [Stockbee 20pct Study]({{ '/en/skills/stockbee-20pct-study/' | relative_url }}) | Build and maintain a Stockbee-style daily 20% mover study for US equities by scanning +20%/-20% movers, classifying... | <span class="badge badge-api">FMP Required</span> |
| [Stockbee Episodic Pivot Analyzer]({{ '/en/skills/stockbee-episodic-pivot-analyzer/' | relative_url }}) | Analyze Stockbee-style Day 1 Episodic Pivot candidates from earnings, guidance raises, M&A, FDA/regulatory... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Stockbee Exhaustion Hammer Screener]({{ '/en/skills/stockbee-exhaustion-hammer-screener/' | relative_url }}) | Screen US stocks for Stockbee-style selling-exhaustion hammer setups using prior momentum, pullback depth,... | <span class="badge badge-api">FMP Required</span> |
| [Stockbee Momentum Burst Screener]({{ '/en/skills/stockbee-momentum-burst-screener/' | relative_url }}) | Screen US stocks for Stockbee-style short-term Momentum Burst setups using 4% breakout, dollar breakout, range... | <span class="badge badge-api">FMP Required</span> |
| [Stockbee Setup Fluency Trainer]({{ '/en/skills/stockbee-setup-fluency-trainer/' | relative_url }}) | Build a Stockbee-style setup model book from momentum-burst screener candidates, then update 3-day and 5-day forward... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Strategy Pivot Designer]({{ '/en/skills/strategy-pivot-designer/' | relative_url }}) | Detect backtest iteration stagnation and generate structurally different strategy pivot proposals when parameter... | <span class="badge badge-free">No API</span> |
| [Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }}) ★ | Keep an offline, append-only research journal for a strategy family | <span class="badge badge-free">No API</span> |
| [Technical Analyst]({{ '/en/skills/technical-analyst/' | relative_url }}) | This skill should be used when analyzing weekly price charts for stocks, stock indices, cryptocurrencies, or forex pairs | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Theme Detector]({{ '/en/skills/theme-detector/' | relative_url }}) ★ | Detect and analyze trending market themes across sectors | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> <span class="badge badge-optional">FINVIZ Optional</span> |
| [Trade Hypothesis Ideator]({{ '/en/skills/trade-hypothesis-ideator/' | relative_url }}) | Rank trading hypotheses from evidence, design a strategy from a goal, or check a research blueprint | <span class="badge badge-free">No API</span> |
| [Trade Performance Coach]({{ '/en/skills/trade-performance-coach/' | relative_url }}) | Review closed trades, partial exits, and monthly trade aggregates for process adherence, risk discipline, execution... | <span class="badge badge-free">No API</span> |
| [Trader Memory Core]({{ '/en/skills/trader-memory-core/' | relative_url }}) | Track investment theses across their lifecycle — from screening idea to closed position with postmortem | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Trading Skills Navigator]({{ '/en/skills/trading-skills-navigator/' | relative_url }}) | Recommend the right trading workflow, skillset, API profile, and setup path from a natural-language goal | <span class="badge badge-free">No API</span> |
| [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }}) ★ | Independently audit a completed backtest before forward testing | <span class="badge badge-free">No API</span> |
| [Uptrend Analyzer]({{ '/en/skills/uptrend-analyzer/' | relative_url }}) | Analyzes market breadth using Monty's Uptrend Ratio Dashboard data to diagnose the current market environment | <span class="badge badge-free">No API</span> |
| [US Market Bubble Detector]({{ '/en/skills/us-market-bubble-detector/' | relative_url }}) ★ | Evaluates market bubble risk through quantitative data-driven analysis using the revised Minsky/Kindleberger... | <span class="badge badge-free">No API</span> |
| [US Stock Analysis]({{ '/en/skills/us-stock-analysis/' | relative_url }}) ★ | Comprehensive US stock analysis including fundamental analysis (financial metrics, business quality, valuation),... | <span class="badge badge-free">No API</span> |
| [US Undervalued Growth Screener]({{ '/en/skills/us-undervalued-growth-screener/' | relative_url }}) | Autonomously screen NYSE, Nasdaq, and NYSE American operating-company stocks for undervalued-growth/GARP... | <span class="badge badge-free">No API</span> <span class="badge badge-optional">FMP Optional</span> |
| [Value Dividend Screener]({{ '/en/skills/value-dividend-screener/' | relative_url }}) | Screen US stocks for high-quality dividend opportunities combining value characteristics (P/E ratio under 20, P/B... | <span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">FINVIZ Optional</span> |
| [VCP Intraday Entry]({{ '/en/skills/vcp-intraday-entry/' | relative_url }}) | Check a frozen daily VCP trade plan against completed US regular-session 5-minute bars and same-slot relative volume | <span class="badge badge-free">No API</span> |
| [VCP Screener]({{ '/en/skills/vcp-screener/' | relative_url }}) ★ | Screen S&P 500 or all US-listed stocks for Mark Minervini's Volatility Contraction Pattern (VCP), with a broader... | <span class="badge badge-api">FMP Required</span> |
| [Volatility Target Sizer]({{ '/en/skills/volatility-target-sizer/' | relative_url }}) | Compute a volatility-targeted holding weight and the trade quantity needed to reach it, from a user-supplied price CSV | <span class="badge badge-free">No API</span> |
| [Weekly Performance Digest]({{ '/en/skills/weekly-performance-digest/' | relative_url }}) | Generate a weekly performance summary from closed trader-memory-core theses — win rate, expectancy, profit factor,... | <span class="badge badge-free">No API</span> |

★ = Hand-written detailed guide with examples, troubleshooting, and CLI reference.

See the [Skill Catalog]({{ '/en/skill-catalog/' | relative_url }}) for additional descriptions of all skills.
