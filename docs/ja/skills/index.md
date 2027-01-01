---
layout: default
title: スキルガイド
parent: 日本語
nav_order: 3
has_children: true
lang_peer: /en/skills/
permalink: /ja/skills/
---

# スキルガイド

各スキルの実践ガイドです。具体的な使用例、ワークフローの解説、活用のコツを含みます。

手動作成ガイド（★マーク）は10セクション構成の詳細ガイドです。自動生成ガイドはSKILL.mdから概要・前提条件・ワークフロー・リソース一覧を抽出したものです。

> 検索は英語スキル名（"CANSLIM", "VCP", "FinViz"等）での検索を推奨します。日本語の部分一致検索は制限があります。
{: .note }

---

## 利用可能なガイド

| スキル | 概要 | API |
|--------|------|-----|
| [Adaptive Position Sizer]({{ '/ja/skills/adaptive-position-sizer/' | relative_url }}) ★ | Test whether sizing trades by predicted net R improves a frozen strategy after costs | <span class="badge badge-free">API不要</span> |
| [AI Judgment Backtester]({{ '/ja/skills/ai-judgment-backtester/' | relative_url }}) ★ | Compare recorded AI judgments with the original rules and a feature-only ranking after costs | <span class="badge badge-free">API不要</span> |
| [AI Trade Opportunity Ranker]({{ '/ja/skills/ai-trade-opportunity-ranker/' | relative_url }}) ★ | Prioritize intraday charts for human review by strategy from a Trade Radar snapshot or pre-screened shortlist | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">Jev任意</span> |
| [Backtest Expert]({{ '/ja/skills/backtest-expert/' | relative_url }}) ★ | Expert guidance for systematic backtesting of trading strategies | <span class="badge badge-free">API不要</span> |
| [Blind Backtest Replication]({{ '/ja/skills/blind-backtest-replication/' | relative_url }}) ★ | Prepare separate reviewer and author bundles, freeze each independent backtest submission before opening results,... | <span class="badge badge-free">API不要</span> |
| [Breadth Chart Analyst]({{ '/ja/skills/breadth-chart-analyst/' | relative_url }}) | This skill should be used when analyzing market breadth charts, specifically the S&P 500 Breadth Index (200-Day MA... | <span class="badge badge-free">API不要</span> |
| [Breakout Breadth Analyzer]({{ '/ja/skills/breakout-breadth-analyzer/' | relative_url }}) ★ | Measure how often recent US-stock 63-session high-update breakouts kept a gain five sessions later (the breakout... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Breakout Trade Planner]({{ '/ja/skills/breakout-trade-planner/' | relative_url }}) | Generate Minervini-style breakout trade plans from VCP screener output with worst-case risk calculation, portfolio... | <span class="badge badge-free">API不要</span> |
| [CANSLIM Screener]({{ '/ja/skills/canslim-screener/' | relative_url }}) ★ | Screen US stocks using William O'Neil's CANSLIM growth stock methodology | <span class="badge badge-api">FMP必須</span> |
| [Contrarian Setup Gate]({{ '/ja/skills/contrarian-setup-gate/' | relative_url }}) | Synthesize the three Jason Shapiro contrarian-pipeline verdicts (COT crowding, news-reaction failure, weekly... | <span class="badge badge-free">API不要</span> |
| [COT Contrarian Detector]({{ '/ja/skills/cot-contrarian-detector/' | relative_url }}) | Detect crowded speculative positioning in CFTC futures markets (COT report analysis) to find contrarian setups using... | <span class="badge badge-api">FMP必須</span> |
| [Cross Sectional Edge Miner]({{ '/ja/skills/cross-sectional-edge-miner/' | relative_url }}) ★ | Compare historical US equity signals with simple momentum on identical month-end universes | <span class="badge badge-free">API不要</span> |
| [Crypto Regime Analyzer]({{ '/ja/skills/crypto-regime-analyzer/' | relative_url }}) | Quantifies crypto market regime health using free, keyless public data (CoinGecko + Binance funding) | <span class="badge badge-free">API不要</span> |
| [Data Quality Checker]({{ '/ja/skills/data-quality-checker/' | relative_url }}) | Validate data quality in market analysis documents and blog articles before publication, and check point-in-time... | <span class="badge badge-free">API不要</span> |
| [Dividend Growth Pullback Screener]({{ '/ja/skills/dividend-growth-pullback-screener/' | relative_url }}) | Use this skill to find high-quality dividend growth stocks (12%+ annual dividend growth, 1 | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">FINVIZ任意</span> |
| [Dividend Growth Ranker]({{ '/ja/skills/dividend-growth-ranker/' | relative_url }}) | Screen and rank US dividend growers using the researched G1 rules: four completed calendar years of regular... | <span class="badge badge-free">API不要</span> |
| [Downtrend Duration Analyzer]({{ '/ja/skills/downtrend-duration-analyzer/' | relative_url }}) | Analyze historical downtrend durations and generate interactive HTML histograms showing typical correction lengths... | <span class="badge badge-api">FMP必須</span> |
| [Drawdown Circuit Breaker]({{ '/ja/skills/drawdown-circuit-breaker/' | relative_url }}) | Evaluate account-level drawdown circuit breaker rules from trader-memory-core state and decide whether new trade... | <span class="badge badge-free">API不要</span> |
| [Dual Axis Skill Reviewer]({{ '/ja/skills/dual-axis-skill-reviewer/' | relative_url }}) | Review skills in any project using a dual-axis method: (1) deterministic code-based checks (structure, scripts,... | <span class="badge badge-free">API不要</span> |
| [Earnings Calendar]({{ '/ja/skills/earnings-calendar/' | relative_url }}) | This skill retrieves upcoming earnings announcements for US stocks using the Financial Modeling Prep (FMP) API | <span class="badge badge-api">FMP必須</span> |
| [Earnings Trade Analyzer]({{ '/ja/skills/earnings-trade-analyzer/' | relative_url }}) | Analyze recent post-earnings stocks using a 5-factor scoring system (Gap Size, Pre-Earnings Trend, Volume Trend,... | <span class="badge badge-api">FMP必須</span> |
| [Economic Calendar Fetcher]({{ '/ja/skills/economic-calendar-fetcher/' | relative_url }}) | Fetch upcoming economic events and data releases using FMP API | <span class="badge badge-api">FMP必須</span> |
| [Edge Candidate Agent]({{ '/ja/skills/edge-candidate-agent/' | relative_url }}) | Generate and prioritize US equity long-side edge research tickets from EOD observations, then export pipeline-ready... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Edge Concept Synthesizer]({{ '/ja/skills/edge-concept-synthesizer/' | relative_url }}) | Abstract detector tickets and hints into reusable edge concepts with thesis, invalidation signals, and strategy... | <span class="badge badge-free">API不要</span> |
| [Edge Hint Extractor]({{ '/ja/skills/edge-hint-extractor/' | relative_url }}) | Extract edge hints from daily market observations and news reactions, with optional LLM ideation, and output... | <span class="badge badge-free">API不要</span> |
| [Edge Pipeline Orchestrator]({{ '/ja/skills/edge-pipeline-orchestrator/' | relative_url }}) | Orchestrate the full edge research pipeline from candidate detection through strategy design, review, revision, and... | <span class="badge badge-free">API不要</span> |
| [Edge Signal Aggregator]({{ '/ja/skills/edge-signal-aggregator/' | relative_url }}) | Aggregate and rank signals from multiple edge-finding skills (edge-candidate-agent, theme-detector, sector-analyst,... | <span class="badge badge-free">API不要</span> |
| [Edge Strategy Designer]({{ '/ja/skills/edge-strategy-designer/' | relative_url }}) | Convert abstract edge concepts into strategy draft variants and optional exportable ticket YAMLs for... | <span class="badge badge-free">API不要</span> |
| [Edge Strategy Reviewer]({{ '/ja/skills/edge-strategy-reviewer/' | relative_url }}) | Critically review strategy drafts from edge-strategy-designer for edge plausibility, overfitting risk, sample size... | <span class="badge badge-free">API不要</span> |
| [Event Edge Miner]({{ '/ja/skills/event-edge-miner/' | relative_url }}) ★ | Measure post-earnings drift against same-industry peers from historical release timestamps, first prints, prior... | <span class="badge badge-free">API不要</span> |
| [Execution Feasibility Analyzer]({{ '/ja/skills/execution-feasibility-analyzer/' | relative_url }}) ★ | Replay frozen long-only order intents against timestamped quotes, shared cash and separate settlement calendars | <span class="badge badge-free">API不要</span> |
| [Exit Manager]({{ '/ja/skills/exit-manager/' | relative_url }}) | Evaluate exit rules for saved long positions without placing broker orders | <span class="badge badge-free">API不要</span> |
| [Exposure Coach]({{ '/ja/skills/exposure-coach/' | relative_url }}) | Generate a one-page Market Posture summary with net exposure ceiling, growth-vs-value bias, participation breadth,... | <span class="badge badge-free">API不要</span> |
| [Failed Rally Screener]({{ '/ja/skills/failed-rally-screener/' | relative_url }}) ★ | Screen US stocks and ETFs for a major run-up, a correction and a failed rebound on completed daily and weekly bars | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Finviz Screener]({{ '/ja/skills/finviz-screener/' | relative_url }}) ★ | Build and open FinViz screener URLs from natural language requests | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FINVIZ任意</span> |
| [Forward Test Designer]({{ '/ja/skills/forward-test-designer/' | relative_url }}) ★ | Plan a forward test before it starts | <span class="badge badge-free">API不要</span> |
| [FTD Detector]({{ '/ja/skills/ftd-detector/' | relative_url }}) | Detects Follow-Through Day (FTD) signals for market bottom confirmation using William O'Neil's methodology | <span class="badge badge-api">FMP必須</span> |
| [Futures Position Sizer]({{ '/ja/skills/futures-position-sizer/' | relative_url }}) | Calculate contract-based futures position sizes from a direction, entry, and stop-loss, using verified per-symbol... | <span class="badge badge-free">API不要</span> |
| [Fxmacrodata Calendar]({{ '/ja/skills/fxmacrodata-calendar/' | relative_url }}) | Fetch official FXMacroData macro release-calendar events for trade planning, macro regime checks, and event-risk filters | <span class="badge badge-free">API不要</span> |
| [Genetic Strategy Search]({{ '/ja/skills/genetic-strategy-search/' | relative_url }}) ★ | Compare genetic and random searches over a bounded family of daily long-or-flat rules | <span class="badge badge-free">API不要</span> |
| [Ibd Distribution Day Monitor]({{ '/ja/skills/ibd-distribution-day-monitor/' | relative_url }}) | Detect IBD-style Distribution Days for QQQ/SPY (close down at least 0 | <span class="badge badge-api">FMP必須</span> |
| [Institutional Flow Tracker]({{ '/ja/skills/institutional-flow-tracker/' | relative_url }}) | Use this skill to track institutional investor ownership changes and portfolio flows using 13F filings data | <span class="badge badge-api">FMP必須</span> |
| [Intraday Market State Builder]({{ '/ja/skills/intraday-market-state-builder/' | relative_url }}) ★ | Build ordered, point-in-time intraday watchlist snapshots from timestamped bars and optional trades and quotes | <span class="badge badge-free">API不要</span> |
| [Japan Trader Tax Guide]({{ '/ja/skills/japan-trader-tax-guide/' | relative_url }}) | Educational workflow and reference guide for Japan-resident solo traders holding US stocks and ETFs | <span class="badge badge-free">API不要</span> |
| [Kanchi Dividend Review Monitor]({{ '/ja/skills/kanchi-dividend-review-monitor/' | relative_url }}) | Monitor dividend portfolios with Kanchi-style forced-review triggers (T1-T6) and convert anomalies into... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Kanchi Dividend SOP]({{ '/ja/skills/kanchi-dividend-sop/' | relative_url }}) | Convert Kanchi-style dividend investing into a repeatable US-stock operating procedure | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Kanchi Dividend US Tax Accounting]({{ '/ja/skills/kanchi-dividend-us-tax-accounting/' | relative_url }}) | Provide US dividend tax and account-location workflow for Kanchi-style income portfolios | <span class="badge badge-free">API不要</span> |
| [Lookahead Bias Tester]({{ '/ja/skills/lookahead-bias-tester/' | relative_url }}) ★ | Test whether earlier backtest decisions change when future observations are removed or modified | <span class="badge badge-free">API不要</span> |
| [Macro Regime Detector]({{ '/ja/skills/macro-regime-detector/' | relative_url }}) | Detect structural macro regime transitions (1-2 year horizon) using cross-asset ratio analysis | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Manifoldbt Backtester]({{ '/ja/skills/manifoldbt-backtester/' | relative_url }}) | Runs a declarative strategy spec over OHLCV bars with the manifoldbt Rust engine, pairs the fill log into round... | <span class="badge badge-free">API不要</span> |
| [Market Breadth Analyzer]({{ '/ja/skills/market-breadth-analyzer/' | relative_url }}) ★ | Quantifies market breadth health using TraderMonty's public CSV data | <span class="badge badge-free">API不要</span> |
| [Market Environment Analysis]({{ '/ja/skills/market-environment-analysis/' | relative_url }}) | Comprehensive market environment analysis and reporting tool | <span class="badge badge-free">API不要</span> |
| [Market News Analyst]({{ '/ja/skills/market-news-analyst/' | relative_url }}) ★ | This skill should be used when analyzing recent market-moving news events and their impact on equity markets and... | <span class="badge badge-free">API不要</span> |
| [Market Top Detector]({{ '/ja/skills/market-top-detector/' | relative_url }}) | Assesses heuristic market top risk using O'Neil Distribution Days, Minervini Leading Stock Deterioration, and Monty... | <span class="badge badge-api">FMP必須</span> |
| [Mt5 Robot Tester]({{ '/ja/skills/mt5-robot-tester/' | relative_url }}) | Select the best MetaTrader 5 trading robots (Expert Advisors) that have not been backtested yet, by running the MT5... | <span class="badge badge-free">API不要</span> |
| [News Reaction Failure Analyzer]({{ '/ja/skills/news-reaction-failure-analyzer/' | relative_url }}) | Judge whether a market FAILED to react to news favorable to a crowded speculative position — step 2 of Jason... | <span class="badge badge-api">FMP必須</span> |
| [Options Strategy Advisor]({{ '/ja/skills/options-strategy-advisor/' | relative_url }}) | Options trading strategy analysis and simulation tool | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Pair Trade Screener]({{ '/ja/skills/pair-trade-screener/' | relative_url }}) | Statistical arbitrage tool for identifying and analyzing pair trading opportunities | <span class="badge badge-api">FMP必須</span> |
| [Parabolic Short Trade Planner]({{ '/ja/skills/parabolic-short-trade-planner/' | relative_url }}) | Screen US equities for parabolic exhaustion patterns and generate conditional pre-market short plans, then evaluate... | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">Alpaca任意</span> |
| [PEAD Screener]({{ '/ja/skills/pead-screener/' | relative_url }}) | Screen post-earnings gap-up stocks for PEAD (Post-Earnings Announcement Drift) patterns | <span class="badge badge-api">FMP必須</span> |
| [Portfolio Complement Search]({{ '/ja/skills/portfolio-complement-search/' | relative_url }}) ★ | Screen a bounded pool of strategies for additions to an existing portfolio | <span class="badge badge-free">API不要</span> |
| [Portfolio Ledger Reconciler]({{ '/ja/skills/portfolio-ledger-reconciler/' | relative_url }}) ★ | Rebuild daily cash, holdings and NAV from fills and corporate actions | <span class="badge badge-free">API不要</span> |
| [Portfolio Manager]({{ '/ja/skills/portfolio-manager/' | relative_url }}) | Comprehensive portfolio analysis using Alpaca MCP Server integration to fetch holdings and positions, then analyze... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">Alpaca任意</span> |
| [Position Sizer]({{ '/ja/skills/position-sizer/' | relative_url }}) ★ | Calculate risk-based position sizes for long stock trades | <span class="badge badge-free">API不要</span> |
| [Pre Trade Discipline Gate]({{ '/ja/skills/pre-trade-discipline-gate/' | relative_url }}) | Evaluate a local pre-trade checklist before manual order entry, blocking planless, oversized, revenge-risk,... | <span class="badge badge-free">API不要</span> |
| [Quant Method Selector]({{ '/ja/skills/quant-method-selector/' | relative_url }}) ★ | Choose and combine statistical analysis, feature diagnostics, machine learning, and validation methods for trading... | <span class="badge badge-free">API不要</span> |
| [Rebound Episode Analyzer]({{ '/ja/skills/rebound-episode-analyzer/' | relative_url }}) ★ | Group repeated rebound signals into selloff episodes | <span class="badge badge-free">API不要</span> |
| [Relative Strength Ranker]({{ '/ja/skills/relative-strength-ranker/' | relative_url }}) ★ | Rank an explicitly defined US-stock universe by multi-period Relative Strength using actual cross-sectional... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Research Sequence Runner]({{ '/ja/skills/research-sequence-runner/' | relative_url }}) ★ | Resume an interrupted offline strategy study, inspect eliminations, freeze one candidate and release one final... | <span class="badge badge-free">API不要</span> |
| [Residual Edge Analyzer]({{ '/ja/skills/residual-edge-analyzer/' | relative_url }}) | Separate a strategy return series into declared baseline exposure and residual edge with returns-based OLS... | <span class="badge badge-free">API不要</span> |
| [Scenario Analyzer]({{ '/ja/skills/scenario-analyzer/' | relative_url }}) | Skill that analyzes 18-month scenarios from a news headline | <span class="badge badge-free">API不要</span> |
| [Sector Analyst]({{ '/ja/skills/sector-analyst/' | relative_url }}) | This skill should be used when analyzing sector rotation patterns and market cycle positioning | <span class="badge badge-free">API不要</span> |
| [Signal Postmortem]({{ '/ja/skills/signal-postmortem/' | relative_url }}) | Record and analyze post-trade outcomes for signals generated by edge pipeline and other skills | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Skill Designer]({{ '/ja/skills/skill-designer/' | relative_url }}) | Design new Claude skills from structured idea specifications | <span class="badge badge-free">API不要</span> |
| [Skill Idea Miner]({{ '/ja/skills/skill-idea-miner/' | relative_url }}) | Mine Claude Code session logs for skill idea candidates | <span class="badge badge-free">API不要</span> |
| [Skill Integration Tester]({{ '/ja/skills/skill-integration-tester/' | relative_url }}) | Validate multi-skill workflows defined in CLAUDE | <span class="badge badge-free">API不要</span> |
| [Stanley Druckenmiller Investment]({{ '/ja/skills/stanley-druckenmiller-investment/' | relative_url }}) | Druckenmiller Strategy Synthesizer - Integrates 8 upstream skill outputs (Market Breadth, Uptrend Analysis, Market... | <span class="badge badge-free">API不要</span> |
| [Start Date Risk Analyzer]({{ '/ja/skills/start-date-risk-analyzer/' | relative_url }}) ★ | Measure how starting in different months changes early losses, drawdown and time to regain opening capital | <span class="badge badge-free">API不要</span> |
| [Stockbee 20pct Study]({{ '/ja/skills/stockbee-20pct-study/' | relative_url }}) | Build and maintain a Stockbee-style daily 20% mover study for US equities by scanning +20%/-20% movers, classifying... | <span class="badge badge-api">FMP必須</span> |
| [Stockbee Episodic Pivot Analyzer]({{ '/ja/skills/stockbee-episodic-pivot-analyzer/' | relative_url }}) | Analyze Stockbee-style Day 1 Episodic Pivot candidates from earnings, guidance raises, M&A, FDA/regulatory... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Stockbee Exhaustion Hammer Screener]({{ '/ja/skills/stockbee-exhaustion-hammer-screener/' | relative_url }}) | Screen US stocks for Stockbee-style selling-exhaustion hammer setups using prior momentum, pullback depth,... | <span class="badge badge-api">FMP必須</span> |
| [Stockbee Momentum Burst Screener]({{ '/ja/skills/stockbee-momentum-burst-screener/' | relative_url }}) | Screen US stocks for Stockbee-style short-term Momentum Burst setups using 4% breakout, dollar breakout, range... | <span class="badge badge-api">FMP必須</span> |
| [Stockbee Setup Fluency Trainer]({{ '/ja/skills/stockbee-setup-fluency-trainer/' | relative_url }}) | Build a Stockbee-style setup model book from momentum-burst screener candidates, then update 3-day and 5-day forward... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Strategy Ablation Analyzer]({{ '/ja/skills/strategy-ablation-analyzer/' | relative_url }}) ★ | Measure what each strategy rule contributes using paired backtests, leave-one-out comparisons and selected interactions | <span class="badge badge-free">API不要</span> |
| [Strategy Pivot Designer]({{ '/ja/skills/strategy-pivot-designer/' | relative_url }}) | Detect backtest iteration stagnation and generate structurally different strategy pivot proposals when parameter... | <span class="badge badge-free">API不要</span> |
| [Strategy Portfolio Analyzer]({{ '/ja/skills/strategy-portfolio-analyzer/' | relative_url }}) ★ | Compare explicit, fully funded, long-only allocations of one starting capital across several strategies from dated... | <span class="badge badge-free">API不要</span> |
| [Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }}) ★ | Keep an offline, append-only research journal for a strategy family | <span class="badge badge-free">API不要</span> |
| [Strategy Robustness Tester]({{ '/ja/skills/strategy-robustness-tester/' | relative_url }}) ★ | Test a frozen daily trading rule against adjacent parameters, delayed entry and exit, price noise and random entry... | <span class="badge badge-free">API不要</span> |
| [Strategy Signal Library]({{ '/ja/skills/strategy-signal-library/' | relative_url }}) ★ | Evaluate historical daily OHLCV conditions at a recorded decision time | <span class="badge badge-free">API不要</span> |
| [Technical Analyst]({{ '/ja/skills/technical-analyst/' | relative_url }}) | This skill should be used when analyzing weekly price charts for stocks, stock indices, cryptocurrencies, or forex pairs | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Theme Detector]({{ '/ja/skills/theme-detector/' | relative_url }}) ★ | Detect and analyze trending market themes across sectors | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> <span class="badge badge-optional">FINVIZ任意</span> |
| [Trade Hypothesis Ideator]({{ '/ja/skills/trade-hypothesis-ideator/' | relative_url }}) | Rank trading hypotheses from evidence, design a strategy from a goal, or check a research blueprint | <span class="badge badge-free">API不要</span> |
| [Trade Performance Coach]({{ '/ja/skills/trade-performance-coach/' | relative_url }}) | Review closed trades, partial exits, and monthly trade aggregates for process adherence, risk discipline, execution... | <span class="badge badge-free">API不要</span> |
| [Trade Signal Monitor]({{ '/ja/skills/trade-signal-monitor/' | relative_url }}) ★ | Track intraday changes in a fixed watchlist, confirm new chart-review candidates by strategy, and expire stale... | <span class="badge badge-free">API不要</span> |
| [Trader Memory Core]({{ '/ja/skills/trader-memory-core/' | relative_url }}) | Track investment theses across their lifecycle — from screening idea to closed position with postmortem | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Trading Skills Navigator]({{ '/ja/skills/trading-skills-navigator/' | relative_url }}) | Recommend the right trading workflow, skillset, API profile, and setup path from a natural-language goal | <span class="badge badge-free">API不要</span> |
| [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }}) ★ | Independently audit a completed backtest before forward testing | <span class="badge badge-free">API不要</span> |
| [Uptrend Analyzer]({{ '/ja/skills/uptrend-analyzer/' | relative_url }}) | Analyzes market breadth using Monty's Uptrend Ratio Dashboard data to diagnose the current market environment | <span class="badge badge-free">API不要</span> |
| [US Market Bubble Detector]({{ '/ja/skills/us-market-bubble-detector/' | relative_url }}) ★ | Evaluates market bubble risk through quantitative data-driven analysis using the revised Minsky/Kindleberger... | <span class="badge badge-free">API不要</span> |
| [US Stock Analysis]({{ '/ja/skills/us-stock-analysis/' | relative_url }}) ★ | Comprehensive US stock analysis including fundamental analysis (financial metrics, business quality, valuation),... | <span class="badge badge-free">API不要</span> |
| [US Undervalued Growth Screener]({{ '/ja/skills/us-undervalued-growth-screener/' | relative_url }}) | Autonomously screen NYSE, Nasdaq, and NYSE American operating-company stocks for undervalued-growth/GARP... | <span class="badge badge-free">API不要</span> <span class="badge badge-optional">FMP任意</span> |
| [Value Dividend Screener]({{ '/ja/skills/value-dividend-screener/' | relative_url }}) | Screen US stocks for high-quality dividend opportunities combining value characteristics (P/E ratio under 20, P/B... | <span class="badge badge-api">FMP必須</span> <span class="badge badge-optional">FINVIZ任意</span> |
| [VCP Intraday Entry]({{ '/ja/skills/vcp-intraday-entry/' | relative_url }}) | Check a frozen daily VCP trade plan against completed US regular-session 5-minute bars and same-slot relative volume | <span class="badge badge-free">API不要</span> |
| [VCP Screener]({{ '/ja/skills/vcp-screener/' | relative_url }}) ★ | Screen S&P 500 or all US-listed stocks for Mark Minervini's Volatility Contraction Pattern (VCP), with a broader... | <span class="badge badge-api">FMP必須</span> |
| [Volatility Target Sizer]({{ '/ja/skills/volatility-target-sizer/' | relative_url }}) | Compute a volatility-targeted holding weight and the trade quantity needed to reach it, from a user-supplied price CSV | <span class="badge badge-free">API不要</span> |
| [Weekly Performance Digest]({{ '/ja/skills/weekly-performance-digest/' | relative_url }}) | Generate a weekly performance summary from closed trader-memory-core theses — win rate, expectancy, profit factor,... | <span class="badge badge-free">API不要</span> |

★ = 使用例・トラブルシューティング・CLIリファレンスを含む詳細ガイド

全スキルの一覧は[スキルカタログ]({{ '/ja/skill-catalog/' | relative_url }})を参照してください。
