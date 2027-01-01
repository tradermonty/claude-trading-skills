# Claude Trading Skills

<p align="center">
<a href="https://www.star-history.com/tradermonty/claude-trading-skills"><picture><source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=rank&theme=dark" /><img alt="Star History Rank" src="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=rank" /></picture></a>
<a href="https://www.star-history.com/tradermonty/claude-trading-skills"><picture><source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=trending&theme=dark" /><img alt="GitHub Trending Repository of the Day" src="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=trending" /></picture></a>
</p>

**Data handling:** [Privacy policy](docs/en/privacy.md) · [Security policy](SECURITY.md)

Claude Trading Skills started as a personal project to use AI to improve my own trading process.

Claude Trading Skills is a Claude Skills-based toolkit for individual investors and traders. It has two pillars:

- **Investing and discretionary trading**: long-term investing, ETFs, and dividend stocks as the core, with disciplined swing trading as a satellite when market conditions are favorable.
- **Quant and strategy research**: turn trading ideas into hypotheses, check the data, run backtests with realistic costs, and audit the results before any capital is put at risk.

The goal is not to outsource buy/sell decisions to AI. The goal is to structure market review, risk management, strategy research, trade planning, journaling, and continuous improvement. It is open source because the workflows, checklists, and review habits behind better trading decisions can improve through shared practice.

This is not a signal service or a promise of profitability. It is a toolkit for traders who want to build a better decision process.

The project follows a **first for self, open for others** stance: it is built first as a practical workflow the author uses, then shared openly for others who face similar constraints.

📖 **Documentation site:** <https://tradermonty.github.io/claude-trading-skills/>

**Project vision:** [`PROJECT_VISION.md`](PROJECT_VISION.md) · [Community guide for workflow recipes and postmortems](docs/dev/community.md)

日本語版READMEは[`README.ja.md`](README.ja.md)をご覧ください。

## Which Setup Fits You

- **Browser** · Find [TraderMonty Research](docs/en/getting-started.md#claude-web-app-tradermonty-research-plugin-try-it-in-the-browser) in Claude for US stocks, market news and research methods. No scripts, Python or API keys needed. Try “What changed in Microsoft’s margins last quarter, and what risks should I watch?” If the plugin or the [source edition’s](directory/edition.json) 18-month scenarios are missing, [upload an individual `.skill`](#use-with-claude-web-app).

- **No market-data key** · Practice a risk review with the [fictional demo](docs/en/offline-quickstart.md). It runs offline after setup with Python `>=3.11.5,<3.14` and `uv`. On the [five-skill starter path](#no-api-key-starter-path), the breadth and uptrend checks download public CSVs.

- **Claude Code** · Install the full catalog or just the [marketplace packs](docs/en/getting-started.md#claude-code-plugin-recommended) you need. Check each skill’s [prerequisites](https://tradermonty.github.io/claude-trading-skills/en/skills/) and [API requirements](docs/en/skill-catalog.md#api-requirements-matrix).

**[Detailed skill catalog](#detailed-skill-catalog)** · [Browse by category on the docs site](https://tradermonty.github.io/claude-trading-skills/en/skill-catalog/)

## Disclaimer

This repository is for educational, research, and process-improvement purposes only. It is not financial advice, investment advisory service, tax advice, legal advice, a signal service, or a broker execution platform. Trading and investing involve risk, including loss of principal. Past performance, backtests, screens, reports, and AI-generated analysis do not guarantee future results. All trading decisions, position sizing, tax/regulatory compliance, and broker usage are the user's responsibility.

The project is provided under the MIT License, **AS IS, WITHOUT WARRANTY**.

## Who This Is For

This repository is designed for:

- Time-constrained individual investors
- Long-term investors who also want disciplined swing-trading upside
- Dividend and ETF investors who want structured portfolio review
- Traders who want to manage risk before finding trade candidates
- Investors who want to journal and improve their decision process
- Individual researchers who want to test systematic strategy ideas with costs, out-of-sample checks, and a record of every trial

It is not designed for live auto-trading bots, signal outsourcing, or short-term scalping. The research skills test and audit strategies; they do not place orders.

## Recommended Starting Path

New users should start with one of these operational workflows. Each link points to a machine-readable manifest under [`workflows/`](workflows/) that names the exact skills, decision gates, and artifacts in order.

| Goal | Workflow | Anchor Skills | API Profile |
| --- | --- | --- | --- |
| 15-minute daily market check | [`market-regime-daily`](workflows/market-regime-daily.yaml) | market-breadth-analyzer, uptrend-analyzer, exposure-coach | No API for basic path |
| Weekly long-term portfolio review | [`core-portfolio-weekly`](workflows/core-portfolio-weekly.yaml) ([sample](examples/workflows/core-portfolio-weekly/sample-run/)) | portfolio-manager, kanchi-dividend-review-monitor, trader-memory-core | Alpaca required; manual CSV is a degraded fallback |
| Find swing candidates only when risk is allowed | [`swing-opportunity-daily`](workflows/swing-opportunity-daily.yaml) ([sample](examples/workflows/swing-opportunity-daily/sample-run/)) | vcp-screener, drawdown-circuit-breaker, technical-analyst, position-sizer, trader-memory-core, pre-trade-discipline-gate | FMP for screeners; local state for risk and discipline gates |
| Record and learn from every closed trade | [`trade-memory-loop`](workflows/trade-memory-loop.yaml) | trader-memory-core, signal-postmortem | No API for manual path |
| Review monthly performance and adjust rules | [`monthly-performance-review`](workflows/monthly-performance-review.yaml) ([sample](examples/workflows/monthly-performance-review/sample-run/)) | trader-memory-core, signal-postmortem, backtest-expert | No API for manual path |

### Quant and Strategy Research Path

To research a systematic strategy, start with [`strategy-research-pipeline`](workflows/strategy-research-pipeline.yaml). It runs offline on a dated local daily (EOD) OHLCV parquet file, for long-side US equity ideas, and needs no paid API. It detects research tickets and hints; the backtest itself is a separate run.

The newer research skills are experimental or beta, and each has its own input requirements. They can be used one by one, in roughly this order. The research journal is opened first and kept open throughout:

1. `strategy-research-journal`: before any test, record the hypothesis, evaluation protocol, holdout, and search plan. Append every trial, revision, holdout view, and rejection as it happens; records imported later never count as predeclared
2. `quant-method-selector`: design the study and pick the methods and baselines
3. `data-quality-checker`: check a research_panel 1.0 snapshot before any study uses it
4. `cross-sectional-edge-miner` / `event-edge-miner`: look for evidence on that checked snapshot. `event-edge-miner` covers post-earnings drift and also needs release timestamps and consensus vintages
5. `manifoldbt-backtester`: run a simple single-symbol, long-only rule (SMA, EMA or RSI, with fees and slippage) over an OHLCV CSV or Parquet file, then score it with `backtest-expert`. Requires `pip install manifoldbt`
6. `trading-strategy-auditor`: audit a completed backtest. A Standard Audit needs a dated NAV or net-return series and a comparator series; manifoldbt's JSON supplies summary metrics only
7. `strategy-research-journal`: review the record (trial counts, holdout protection, rejections) and log the selection or rejection with its reasons. The research disposition itself comes from the auditor

These steps are separate runs today. Connecting them into one workflow, with a worked example, is on the [roadmap](PROJECT_VISION.md#15-near-term-priorities).

For a `SHADOW_REVIEW_CANDIDATE` audit with no blockers, register a forward test plan and obtain human approval before observation starts. [Research Shadow Monitoring](workflows/research-shadow-monitoring.yaml) checks local records against the calendar and distinguishes missing sessions from days with no signal. The [offline guide](docs/dev/research-shadow-monitoring.md) shows how to review the evidence without placing orders.

See [`workflows/README.md`](workflows/README.md) for how to read a manifest and run it manually. For a one-page "which workflow fits my situation?" guide, see [Find Your Workflow](docs/en/find-your-workflow.md) ([日本語](docs/ja/find-your-workflow.md)).

New here? Follow [Your First Week](docs/en/your-first-week.md) ([日本語](docs/ja/your-first-week.md)) from installation through a no-paid-data-API market check, first journal entry, and first weekly review.

### See Example Outputs

These visual excerpts use fictional data to show the kinds of results you can review before setting up a skill. They are illustrations, not live market readings or trading instructions.

Select a preview to open the full-size SVG; on a phone, zoom after opening.

[![Illustrative Navigator recommendation for a 15-minute daily market check, listing three required skills and a no-paid-API path](docs/assets/previews/navigator-recommendation.svg)](docs/assets/previews/navigator-recommendation.svg)

**Choose a workflow:** [Trading Skills Navigator](docs/en/skills/trading-skills-navigator.md) recommends a starting path from your goal.

[![Illustrative Market Posture Summary with a 36% exposure ceiling, REDUCE_ONLY posture, and LOW confidence because critical inputs are missing](docs/assets/previews/market-posture.svg)](docs/assets/previews/market-posture.svg)

**Review market risk:** The [market-regime-daily workflow](workflows/market-regime-daily.yaml) ends with an Exposure Coach posture for human review, not an order.

[![Illustrative Weekly Performance Digest for four fictional closed trades with a 50% win rate and 75 dollars realized profit](docs/assets/previews/weekly-digest.svg)](docs/assets/previews/weekly-digest.svg)

**Learn from closed trades:** [Weekly Performance Digest](docs/en/skills/weekly-performance-digest.md) summarizes realized outcomes and process lessons.

**Try it yourself:** [Offline Quick Start](docs/en/offline-quickstart.md) takes you from these previews to a fictional report and then the Navigator, without provider keys.

### What This Actually Costs

Claude Web Skills are currently available on Free, Pro, Max, Team, and
Enterprise accounts; see Anthropic's
[current Skills help](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
because access can change. Claude Code has separate account requirements, and
the Claude.ai Free plan does not include it; see the
[Claude Code setup guide](https://code.claude.com/docs/en/getting-started).
FMP, FINVIZ Elite, and Alpaca are optional data or broker integrations for
specific workflows. The five-skill starter path below works with public CSVs,
chart screenshots, and local files, so it does not require a paid market-data
API subscription.

### No API Key Starter Path

If you do not have FMP / FINVIZ / Alpaca subscriptions, start with these five skills and run them manually:

1. `market-breadth-analyzer` — public CSV breadth scoring; no API key
2. `uptrend-analyzer` — public CSV uptrend participation; no API key
3. `position-sizer` — pure calculation; no I/O
4. `trader-memory-core` — local YAML journaling
5. `signal-postmortem` — review framework

This path lets you review market conditions, size trades, journal decisions, and review outcomes **without paid data APIs**. Note: "no API" does not mean "no external data" — these skills still need public CSVs, chart screenshots, or local files. See each skill's `integrations:` entry in [`skills-index.yaml`](skills-index.yaml) for exact input requirements.

> **Canonical source:** [`skills-index.yaml`](skills-index.yaml) is the authoritative index of all skills. If this README, `CLAUDE.md`, or docs disagree with the index, the index is correct. The same applies to multi-skill workflows — [`workflows/*.yaml`](workflows/) is canonical.

## Repository Layout
- `skills/<skill-name>/` – Source folder for each trading skill. Contains `SKILL.md`, reference material, and any helper scripts.
- `skills-index.yaml` – Canonical metadata index for every skill (id, category, integrations, workflows back-references).
- `workflows/` – Operational workflow manifests for the Core + Satellite routines (canonical, validator-enforced via `--strict-workflows`).
- `skill-packages/` – Pre-built `.skill` archives ready to upload to Claude's web app **Skills** tab.
- `docs/` – Documentation site content, generated skill pages, and `docs/dev/metadata-and-workflow-schema.md` (schema spec).
- `scripts/` – Repository-level automation, including the schema validator and one-shot bootstrap helper.
- `skillsets/` – Purpose-specific install bundles defining required / recommended / optional skills for major goals (6 skillsets shipped: market-regime, core-portfolio, dividend-income, swing-opportunity, trade-memory, strategy-research; consumed by the Navigator).

## Getting Started

First time here? Read the [FAQ](docs/en/faq.md) for plan, cost, safety, and scope
answers.

See the [Changelog](CHANGELOG.md) for changes and the [release compatibility and migration policy](docs/dev/release-compatibility.md) before updating an installed skill.

### Use with Claude Web App
1. Open the [latest release](https://github.com/tradermonty/claude-trading-skills/releases/latest). Download one asset such as `position-sizer.skill` and `SHA256SUMS` from the same tag. [Verify the download](docs/dev/release-compatibility.md#verify-one-download) before uploading it.
   If there are no releases yet, open the file in [skill-packages/](https://github.com/tradermonty/claude-trading-skills/tree/main/skill-packages) and click **Download raw file**. This is a development snapshot of `main`. Use the same commit for any related files.
2. For an individual account, open **Settings > Capabilities** and enable **Code execution and file creation**. Team and Enterprise users may need an organization owner to enable Skills.
3. Open **Customize > Skills**, upload the downloaded `.skill` file, confirm it appears in the list, and enable it if needed (see Anthropic's [current Skills help](https://support.claude.com/en/articles/12512180-use-skills-in-claude)).

> Note: the repository ZIP from GitHub's **Code > Download ZIP** is not a skill or plugin package and is not supported for upload. Upload one `.skill` file per skill instead, or install a theme plugin as described in [Install the agents skills marketplace](#install-the-agents-skills-marketplace).

### Use with Claude Code (desktop or CLI)
1. Clone or download this repository.
2. Copy the desired skill folder (e.g., `backtest-expert`) to `~/.claude/skills/` for personal use or `.claude/skills/` inside a project (see the [Claude Code setup guide](https://code.claude.com/docs/en/getting-started)).
3. Claude Code detects changes in an existing skills directory. Restart it only if you created the top-level skills directory after the session started.

> Tip: `.skill` packages are built from the source folders with tests and local build artifacts omitted. Edit a source folder if you want to customize a skill, then run `python3 scripts/package_skills.py --skill <skill-name>` before uploading to the web app.

### Install the agents skills marketplace

Primary entry: [`.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json). It lists four theme plugins (`analysis`, `screeners`, `backtesting`, `portfolio`). Each plugin root under [`plugins/`](plugins/) contains real copies of its skills (no symlinks), kept in sync from [`skills/`](skills/) so Codex and other installers that resolve paths inside the plugin directory can load them.

After editing a skill that a plugin ships, regenerate the copies:

```sh
python3 scripts/sync_plugin_skills.py
python3 scripts/sync_plugin_skills.py --check
```

```sh
# Any agent that reads .agents/plugins/marketplace.json:
# add this repository as a marketplace, then install e.g.
# trading-skills-analysis@claude-trading-skills
```

Claude Code and Codex manifests are included for those agents, but are secondary:

```sh
# Codex
codex plugin marketplace add tradermonty/claude-trading-skills
codex plugin add trading-skills-analysis@claude-trading-skills

# Claude Code
claude plugin marketplace add tradermonty/claude-trading-skills
claude plugin install trading-skills-analysis@claude-trading-skills
```

Replace `trading-skills-analysis` with `trading-skills-screeners`, `trading-skills-backtesting`, or `trading-skills-portfolio` as needed. Portfolio Manager can use a **third-party** Alpaca MCP server; configure it yourself ([setup guide](skills/portfolio-manager/references/alpaca-mcp-setup.md)) — this repo does not ship `.mcp.json` or bundle that server.

The portfolio pack also bundles `edge-candidate-agent`, which its hypothesis exporter needs at runtime. Install each skill's declared Python dependencies separately. Repository tools still need the repository they operate on: set `CLAUDE_TRADING_SKILLS_REPO` to a full checkout for the trader-memory launcher, and pass `--claude-md` and `--skills-dir` to the workflow validator when running it from a plugin cache.

## Supported platforms

The shared project environment supports Python **3.11 to 3.13** on Linux, Windows, and macOS. Packaged standalone skills retain a Python **3.9** source floor. A root-project combination counts as
*supported* only if it is exercised by the project's CI; other combinations in that range are
best-effort and unverified. See [docs/dev/compatibility-matrix.md](docs/dev/compatibility-matrix.md)
for the exact supported matrix and how it is enforced.

## Companion Work Package

Want a ready-to-run agent-style workflow? See the companion
[Hermes Trading Research Agent Work Package](https://github.com/tradermonty/hermes-trading-research-agent-work-package).

It packages these skills into a Hermes profile with task-oriented slash-command routines such as
`/pre-market-routine`, `/after-close-review`, `/trade-journal`, `/weekly-portfolio-review`, and
`/monthly-performance-review`.

This is a research, journaling, and risk-review assistant, **not** an automated trading system.
It does **not** place orders, provide a signal service, or run hidden scheduled jobs;
**human decision gates remain central**.

## Core Skill Areas

This repository contains skills across the following areas:

| Area | Example Skills |
| --- | --- |
| Market Regime | `market-breadth-analyzer`, `uptrend-analyzer`, `exposure-coach` |
| Core Portfolio | `portfolio-manager`, `us-undervalued-growth-screener` |
| Dividend Income | `kanchi-dividend-sop`, `value-dividend-screener`, `dividend-growth-pullback-screener` |
| Swing Opportunities | `vcp-screener`, `canslim-screener`, `breakout-trade-planner` |
| Trade Planning | `position-sizer`, `technical-analyst`, `pre-trade-discipline-gate` |
| Trade Memory | `trader-memory-core`, `signal-postmortem` |
| Strategy Research | `backtest-expert`, `manifoldbt-backtester`, `edge-pipeline-orchestrator` |
| Advanced Satellite | `parabolic-short-trade-planner`, `earnings-trade-analyzer`, `options-strategy-advisor` |

The detailed catalog below is **auto-generated** from `skills-index.yaml` by `scripts/generate_catalog_from_index.py`. To update a skill's description, edit its `skills-index.yaml` entry and re-run the generator (`python3 scripts/generate_catalog_from_index.py`). For a more navigable version, use the documentation site. For an auto-generated overview of skill lifecycle, test coverage, and runtime health, see the [Quality Dashboard](https://tradermonty.github.io/claude-trading-skills/en/quality-dashboard/).

## Detailed Skill Catalog

<!-- skills-index:start name="catalog-en" -->
<!-- This section is auto-generated from skills-index.yaml by scripts/generate_catalog_from_index.py. Do not edit by hand — edit the index and re-run the generator. -->

### Market Regime

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Breadth Chart Analyst** (`breadth-chart-analyst`) | This skill should be used when analyzing market breadth charts, specifically the S&P 500 Breadth Index (200-Day MA based) and the US Stock Market Uptrend Stock Ratio charts. | `chart_image` **required** | standalone | production |
| **Breakout Breadth Analyzer** (`breakout-breadth-analyzer`) | Measure how often recent US-stock 63-session high breakouts kept a gain after costs five sessions later, pooled over 20 sessions, with point-in-time data checks. | `csv_input` optional, `local_calculation` —, `fmp` optional | standalone | experimental |
| **COT Contrarian Detector** (`cot-contrarian-detector`) | Detects crowded speculative (large-speculator) positioning in CFTC futures markets using Commitment of Traders data, implementing step 1 of Jason Shapiro's contrarian methodology. | `fmp` **required** | workflow_step | production |
| **Crypto Regime Analyzer** (`crypto-regime-analyzer`) | Quantifies crypto market regime health (0-100 composite, 100 = risk-on) from six components using free keyless public data. | `coingecko` **required**, `binance_funding` _recommended_, `prices_json` optional | standalone | beta |
| **Downtrend Duration Analyzer** (`downtrend-duration-analyzer`) | Analyze historical downtrend durations and generate interactive HTML histograms showing typical correction lengths by sector and market cap. | `fmp` **required** | research_only | production |
| **Exposure Coach** (`exposure-coach`) | Generate a one-page Market Posture summary with net exposure ceiling, growth-vs-value bias, participation breadth, and new-entry-allowed vs cash-priority recommendation by integrating signals from breadth, regime, and flow analysis skills. | `local_calculation` — | workflow_step | production |
| **FTD Detector** (`ftd-detector`) | Detects Follow-Through Day (FTD) signals for market bottom confirmation using William O'Neil's methodology. | `fmp` **required** | standalone | production |
| **IBD Distribution Day Monitor** (`ibd-distribution-day-monitor`) | Detect IBD-style Distribution Days for QQQ/SPY (close down at least 0.2% on higher volume), track 25-session expiration and 5% invalidation, count d5/d15/d25 clusters, classify market risk (NORMAL/CAUTION/HIGH/SEVERE), and emit TQQQ/QQQ... | `fmp` **required** | standalone | production |
| **Macro Regime Detector** (`macro-regime-detector`) | Detect structural macro regime transitions (1-2 year horizon) using cross-asset ratio analysis. | `yfinance` **required**, `fmp` optional | workflow_step | production |
| **Market Breadth Analyzer** (`market-breadth-analyzer`) | Quantifies market breadth health using TraderMonty's public CSV data. | `public_csv` **required** | workflow_step | production |
| **Market Environment Analysis** (`market-environment-analysis`) | Comprehensive market environment analysis and reporting tool. | `websearch` **required**, `chart_image` optional | workflow_step | production |
| **Market News Analyst** (`market-news-analyst`) | This skill should be used when analyzing recent market-moving news events and their impact on equity markets and commodities. | `websearch` **required** | workflow_step | production |
| **Market Top Detector** (`market-top-detector`) | Assesses heuristic market top risk using O'Neil Distribution Days, Minervini Leading Stock Deterioration, and Monty Defensive Sector Rotation. | `fmp` **required**, `public_csv` optional | workflow_step | production |
| **News Reaction Failure Analyzer** (`news-reaction-failure-analyzer`) | Judges whether a market failed to react to news favorable to a crowded speculative position, implementing step 2 of Jason Shapiro's contrarian methodology with a Monte-Carlo-verified drift-significance verdict test. | `fmp` **required**, `websearch` **required** | workflow_step | production |
| **Sector Analyst** (`sector-analyst`) | This skill should be used when analyzing sector rotation patterns and market cycle positioning. | `chart_image` **required** | workflow_step | production |
| **Uptrend Analyzer** (`uptrend-analyzer`) | Analyzes market breadth using Monty's Uptrend Ratio Dashboard data to diagnose the current market environment. | `public_csv` **required** | workflow_step | production |
| **US Market Bubble Detector** (`us-market-bubble-detector`) | Evaluates market bubble risk through quantitative data-driven analysis using the revised Minsky/Kindleberger framework v2.1. | `user_input` **required** | standalone | production |

### Core Portfolio

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Portfolio Manager** (`portfolio-manager`) | Comprehensive portfolio analysis using Alpaca MCP Server integration to fetch holdings and positions, then analyze asset allocation, risk metrics, individual stock positions, diversification, and generate rebalancing recommendations. | `alpaca` optional | workflow_step | production |
| **US Undervalued Growth Screener** (`us-undervalued-growth-screener`) | Screen and rank US-listed small- and mid-cap undervalued-growth stocks with a generated stable-first FMP client, persistent SQLite cache, adaptive listing enumeration, FY1 estimate normalization, verified 20-day liquidity, deterministic four-lane discovery, forward same-basis valuation, standard and SBC-adjusted FCF, dilution, peer, cycle and LOE controls, strict final evaluation, prepublication audit, and a self-contained evidence bundle. | `fmp` _recommended_, `alternate_market_data` optional, `sec_edgar` **required**, `company_ir` **required**, `official_macro` **required**, `local_calculation` — | standalone | beta |

### Dividend Income

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Dividend Growth Pullback Screener** (`dividend-growth-pullback-screener`) | Use this skill to find high-quality dividend growth stocks (12%+ annual dividend growth, 1.5%+ yield) that are experiencing temporary pullbacks, identified by RSI oversold conditions (RSI ≤40). | `fmp` **required**, `finviz` _recommended_ | workflow_step | production |
| **Dividend Growth Ranker** (`dividend-growth-ranker`) | Ranks regular dividend growth over four completed calendar years with the fixed G1 rules, auditable exclusions, and up to ten 10% target weights plus a BIL remainder. Offline research screen. | `snapshot_json` **required**, `local_calculation` —, `fmp_mcp` optional | standalone | beta |
| **Japan Trader Tax Guide** (`japan-trader-tax-guide`) | Educational guide for Japan-resident solo traders holding US stocks and ETFs covering New NISA vs tokutei-kouza placement, 10% US dividend withholding and foreign tax credit interplay, and swing-trade capital-gains basics. Not tax advice. | `local_calculation` — | standalone | beta |
| **Kanchi Dividend Review Monitor** (`kanchi-dividend-review-monitor`) | Monitor dividend portfolios with Kanchi-style forced-review triggers (T1-T6) and convert anomalies into OK/WARN/REVIEW states without auto-selling. | `fmp` _recommended_ | workflow_step | production |
| **Kanchi Dividend SOP** (`kanchi-dividend-sop`) | Convert Kanchi-style dividend investing into a repeatable US-stock operating procedure. | `fmp` _recommended_ | workflow_step | production |
| **Kanchi Dividend US Tax Accounting** (`kanchi-dividend-us-tax-accounting`) | Provide US dividend tax and account-location workflow for Kanchi-style income portfolios. | `local_calculation` — | workflow_step | production |
| **Value Dividend Screener** (`value-dividend-screener`) | Screen US stocks for high-quality dividend opportunities combining value characteristics (P/E ratio under 20, P/B ratio under 2), attractive yields (3% or higher), and consistent growth (dividend/revenue/EPS trending up over 3 years). | `fmp` **required**, `finviz` _recommended_ | workflow_step | production |

### Swing Opportunity

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Breakout Trade Planner** (`breakout-trade-planner`) | Generate Minervini-style breakout trade plans from VCP screener output with worst-case risk calculation, portfolio heat management, and Alpaca-compatible order templates (stop-limit bracket for pre-placement, limit bracket for post-confi... | `local_calculation` — | workflow_step | production |
| **CANSLIM Screener** (`canslim-screener`) | Screen US stocks using William O'Neil's CANSLIM growth stock methodology. | `fmp` **required** | workflow_step | production |
| **Finviz Screener** (`finviz-screener`) | Build and open FinViz screener URLs from natural language requests. | `finviz` optional | standalone | production |
| **Relative Strength Ranker** (`relative-strength-ranker`) | Rank a declared US-stock universe using dated adjusted prices, actual cross-sectional percentiles, and auditable coverage. | `snapshot_json` **required**, `local_calculation` —, `fmp` optional, `fmp_mcp` optional | standalone | beta |
| **Stockbee Exhaustion Hammer Screener** (`stockbee-exhaustion-hammer-screener`) | Screen US stocks for Stockbee-style selling-exhaustion hammer candidates using quality/liquidity gates, prior momentum, pullback depth, undercut/reclaim, hammer geometry, volume confirmation, market gate, and risk-distance filters. | `fmp` **required**, `prices_json` optional, `profiles_json` optional, `local_calculation` — | workflow_step | beta |
| **Stockbee Momentum Burst Screener** (`stockbee-momentum-burst-screener`) | Screen US stocks for Stockbee-style 3-5 day momentum burst candidates using 4% breakout, dollar breakout, range expansion, volume expansion, setup quality, and risk-distance filters. | `fmp` **required**, `prices_json` optional, `local_calculation` — | workflow_step | beta |
| **Theme Detector** (`theme-detector`) | Detect and analyze trending market themes across sectors. | `fmp` optional, `finviz` _recommended_ | workflow_step | production |
| **VCP Intraday Entry** (`vcp-intraday-entry`) | Check a frozen daily VCP plan against completed US regular-session 5-minute bars and same-slot relative volume, as offline signal, replay or alert-only live checks. Never submits orders. | `snapshot_json` **required**, `planner_screener_json` optional | standalone | beta |
| **VCP Screener** (`vcp-screener`) | Screen S&P 500 or all US-listed stocks for Mark Minervini's VCP and related bases, with a Focus List and breakouts-today flags. | `fmp` **required** | workflow_step | production |

### Trade Planning

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Contrarian Setup Gate** (`contrarian-setup-gate`) | Offline synthesis gate that combines COT crowding, news-reaction failure, and weekly price-action confirmation into one actionable setup_status via a fail-closed precedence state machine, implementing the decision center of Jason Shapiro's contrarian methodology. | `local_calculation` — | workflow_step | production |
| **Drawdown Circuit Breaker** (`drawdown-circuit-breaker`) | Account-level circuit breaker that reads trader-memory-core state and decides whether new trade risk is allowed today using daily loss limits, losing-streak cooldowns, and weekly/monthly drawdown halts. | `local_calculation` — | workflow_step | production |
| **Exit Manager** (`exit-manager`) | Evaluate exit rules for saved long positions without placing broker orders. Reject invalid snapshots and return decisions with reasons. | `user_input` **required** | standalone | production |
| **Futures Position Sizer** (`futures-position-sizer`) | Calculate contract-based futures position sizes from a direction, entry, and stop-loss, using a verified 23-market contract-spec table (multiplier, tick size, tick value), implementing step 4 of Jason Shapiro's contrarian pipeline. | `local_calculation` — | workflow_step | production |
| **Position Sizer** (`position-sizer`) | Calculate risk-based position sizes for long stock trades. | `local_calculation` — | workflow_step | production |
| **Pre-Trade Discipline Gate** (`pre-trade-discipline-gate`) | Offline manual-execution checklist gate that blocks planless, oversized, revenge-risk, market-regime-blocked, or circuit-breaker-blocked entries and journals the result. | `local_calculation` — | workflow_step | production |
| **Technical Analyst** (`technical-analyst`) | This skill should be used when analyzing weekly price charts for stocks, stock indices, cryptocurrencies, or forex pairs. | `chart_image` **required**, `fmp` optional | workflow_step | production |
| **US Stock Analysis** (`us-stock-analysis`) | Comprehensive US stock analysis including fundamental analysis (financial metrics, business quality, valuation), technical analysis (indicators, chart patterns, support/resistance), stock comparisons, and investment report generation. | `user_input` **required**, `websearch` **required** | standalone | production |
| **Volatility Target Sizer** (`volatility-target-sizer`) | Computes a volatility-targeted holding weight and the trade quantity to reach it from a price CSV, with user-chosen target volatility, cap, no-trade band and optional trend multiplier. Sizing arithmetic only; not a trading signal. | `local_calculation` — | standalone | experimental |

### Trade Memory

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Signal Postmortem** (`signal-postmortem`) | Record and analyze post-trade outcomes for signals generated by edge pipeline and other skills. | `local_calculation` —, `fmp` optional | workflow_step | production |
| **Stockbee Setup Fluency Trainer** (`stockbee-setup-fluency-trainer`) | Build a Stockbee-style setup model book from momentum-burst screener candidates, then update 3-day and 5-day forward outcomes with MFE/MAE, stop-hit status, outcome tags, and cohort statistics. | `prices_json` optional, `fmp` optional, `local_calculation` — | workflow_step | beta |
| **Trade Hypothesis Ideator** (`trade-hypothesis-ideator`) | Rank hypotheses from market data or trade logs, design a strategy from a goal, or validate a research blueprint offline. Only unlinked cards qualify for YAML export. | `local_calculation` — | workflow_step | production |
| **Trade Performance Coach** (`trade-performance-coach`) | Review closed trades, partial exits, and monthly aggregates for process adherence, risk discipline, execution quality, and evidence-based trading behavior patterns, then produce next-session operating rules. | `local_calculation` — | workflow_step | production |
| **Trader Memory Core** (`trader-memory-core`) | Track investment theses across their lifecycle — from screening idea to closed position with postmortem. | `fmp` optional | workflow_step | production |
| **Weekly Performance Digest** (`weekly-performance-digest`) | Generate a weekly performance summary from closed trades with win rate, expectancy, and pattern analysis. | `local_calculation` — | standalone | production |

### Strategy Research

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Adaptive Position Sizer** (`adaptive-position-sizer`) | Test whether varying risk per trade improves Sharpe after costs without deepening drawdowns. Replay the same stock signals with fixed risk, a simple rule and Ridge regression. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **AI Judgment Backtester** (`ai-judgment-backtester`) | Replay intraday choices under the same capital limits, costs and execution rules. Compare recorded AI judgments with the original rules and a feature-only ranking. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **AI Trade Opportunity Ranker** (`ai-trade-opportunity-ranker`) | Rank a watchlist or shortlist independently for four intraday setups. Compare the original order with each review list using recorded answers or optional Jev judgments. | `user_input` **required**, `jev` optional | research_only | experimental |
| **Backtest Expert** (`backtest-expert`) | Expert guidance for systematic backtesting of trading strategies. | `user_input` **required** | workflow_step | production |
| **Blind Backtest Replication** (`blind-backtest-replication`) | Compare a frozen independent implementation with the author’s backtest after all reviewers submit. Identify the first mismatch and export A1 replay evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Cross-Sectional Edge Miner** (`cross-sectional-edge-miner`) | Compare three equity signals with momentum on matched historical cohorts using rank IC, quintiles, next-open returns, costs and overlap-aware intervals. | `csv_input` **required** | research_only | experimental |
| **Edge Candidate Agent** (`edge-candidate-agent`) | Generate and prioritize US equity long-side edge research tickets from EOD observations, then export pipeline-ready candidate specs for trade-strategy-pipeline Phase I. | `fmp` optional | workflow_step | production |
| **Edge Concept Synthesizer** (`edge-concept-synthesizer`) | Abstract detector tickets and hints into reusable edge concepts with thesis, invalidation signals, and strategy playbooks before strategy design/export. | `local_calculation` — | internal_component | production |
| **Edge Hint Extractor** (`edge-hint-extractor`) | Extract edge hints from daily market observations and news reactions, with optional LLM ideation, and output canonical hints.yaml for downstream concept synthesis and auto detection. | `local_calculation` — | workflow_step | production |
| **Edge Pipeline Orchestrator** (`edge-pipeline-orchestrator`) | Orchestrate the full edge research pipeline from candidate detection through strategy design, review, revision, and export. | `local_calculation` — | research_only | production |
| **Edge Signal Aggregator** (`edge-signal-aggregator`) | Aggregate and rank signals from multiple edge-finding skills (edge-candidate-agent, theme-detector, sector-analyst, institutional-flow-tracker) into a prioritized conviction dashboard with weighted scoring, deduplication, and contradicti... | `local_calculation` — | standalone | production |
| **Edge Strategy Designer** (`edge-strategy-designer`) | Convert abstract edge concepts into strategy draft variants and optional exportable ticket YAMLs for edge-candidate-agent export/validation. | `local_calculation` — | internal_component | production |
| **Edge Strategy Reviewer** (`edge-strategy-reviewer`) | Critically review strategy drafts from edge-strategy-designer for edge plausibility, overfitting risk, sample size adequacy, and execution realism. | `local_calculation` — | internal_component | production |
| **Event Edge Miner** (`event-edge-miner`) | Compare earnings surprises and initial price reactions with industry peers across four horizons using pre-release consensus, busy-day splits and delayed entries. | `csv_input` **required** | research_only | experimental |
| **Execution Feasibility Analyzer** (`execution-feasibility-analyzer`) | Replay orders against available prices, cash and settlement dates. Compare feasible fills with idealized results and export a ledger and A4 fills. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Forward Test Designer** (`forward-test-designer`) | Plan a forward test before it starts. Estimate the independent trades and calendar time needed to detect a worthwhile effect, check error rates with a seeded simulation and fix looks and stop rules. | `local_calculation` —, `user_input` **required** | workflow_step | experimental |
| **Genetic Strategy Search** (`genetic-strategy-search`) | Compare genetic and random searches for daily trading rules with equal trial budgets. Track failed attempts and check frozen finalists on separate validation data. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Intraday Market State Builder** (`intraday-market-state-builder`) | Reconstruct a watchlist from data received by a chosen cutoff. Separate closed and partial bars, flag stale or missing observations and estimate trade flow from quotes. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Lookahead Bias Tester** (`lookahead-bias-tester`) | Check whether removing or changing future data alters earlier decisions, orders or NAV. Report untested inputs and export A2 perturbation evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **manifoldbt Backtester** (`manifoldbt-backtester`) | Runs a declarative strategy spec over OHLCV bars with the manifoldbt Rust engine and emits the eight inputs backtest-expert scores. | `manifoldbt` **required**, `ohlcv_file` **required** | research_only | beta |
| **MT5 Robot Tester** (`mt5-robot-tester`) | Batch-test MetaTrader 5 Expert Advisors through a resumable three-round local pipeline, rank results, and retain deterministic parameter and symbol learnings. | `mt5_local_files` **required**, `local_calculation` — | research_only | beta |
| **Portfolio Complement Search** (`portfolio-complement-search`) | Test one addition at a time against the same portfolio, cash and passive alternatives. Track every allocation and shortlist candidates for independent evaluation after costs. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Portfolio Ledger Reconciler** (`portfolio-ledger-reconciler`) | Rebuild daily cash, holdings and NAV from recorded fills, settlements and corporate actions. Trace the first discrepancy against independent snapshots to the relevant events. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Quant Method Selector** (`quant-method-selector`) | Select statistical, feature-analysis, machine-learning, and validation methods for trading research, with explicit baselines and implementation handoffs. | — | research_only | experimental |
| **Rebound Episode Analyzer** (`rebound-episode-analyzer`) | Group repeat signals within a decline. Compare first entries and add-ons under the same capital limit, match historical controls and check whether a few episodes dominate results. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Research Sequence Runner** (`research-sequence-runner`) | Resume an offline strategy study from verified results, track exclusions and freeze one candidate before releasing a final evaluation to a trusted runner. Review missing audit evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Residual Edge Analyzer** (`residual-edge-analyzer`) | Separate strategy return performance into declared baseline exposure and residual edge using HAC regression, rolling stability, baseline sensitivity, and regime diagnostics. | `local_calculation` — | research_only | beta |
| **Scenario Analyzer** (`scenario-analyzer`) | Analyze 18-month scenarios from news headlines via scenario-analyst agent with strategy-reviewer second opinion; outputs primary/secondary/tertiary impact analysis and stock picks. | `websearch` **required** | workflow_step | production |
| **Stanley Druckenmiller Investment** (`stanley-druckenmiller-investment`) | Druckenmiller Strategy Synthesizer - Integrates 8 upstream skill outputs (Market Breadth, Uptrend Analysis, Market Top, Macro Regime, FTD Detector, VCP Screener, Theme Detector, CANSLIM Screener) into a unified conviction score (0-100),... | `local_calculation` — | workflow_step | production |
| **Start Date Risk Analyzer** (`start-date-risk-analyzer`) | Compare losses, drawdowns and recovery across starting months over 3, 6 and 12 months. Separate ongoing strategy history from independent new-account replays and flag missing observations. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Stockbee 20% Study** (`stockbee-20pct-study`) | Build a daily Stockbee-style +20%/-20% mover event study, classify catalysts and setup context, update forward outcomes, and export evidence-backed edge hints without treating movers as buy/sell signals. | `fmp` **required**, `prices_json` optional, `news_events_json` optional, `websearch` optional, `local_calculation` — | workflow_step | beta |
| **Strategy Ablation Analyzer** (`strategy-ablation-analyzer`) | Measure each rule's contribution by adding or removing it from a strategy. Compare paired net returns and drawdowns against cash and exposure-matched controls, and check interactions between rules. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Strategy Pivot Designer** (`strategy-pivot-designer`) | Detect backtest iteration stagnation and generate structurally different strategy pivot proposals when parameter tuning reaches a local optimum. | `local_calculation` — | research_only | production |
| **Strategy Portfolio Analyzer** (`strategy-portfolio-analyzer`) | Compare explicit fully funded long-only allocations of one capital across strategies with cash and passive controls, redundancy from returns and holdings, risk contributions and a crisis-benefit versus normal-drag split; never optimizes weights or authorizes trading. | `local_calculation` —, `user_input` **required** | research_only | beta |
| **Strategy Research Journal** (`strategy-research-journal`) | Keep an offline append-only journal of hypotheses, revisions, trials, rejections and holdout access across backtest rounds; counts attempts transparently and never authorizes trading. | `local_calculation` —, `user_input` **required** | workflow_step | beta |
| **Strategy Robustness Tester** (`strategy-robustness-tester`) | Compare reruns of a frozen strategy after small parameter changes, delayed fills, price noise and randomized entry timing. Check the baseline and flag missing trials before exporting sensitivity evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Strategy Signal Library** (`strategy-signal-library`) | Evaluate six daily indicators and their conditions using only data available at each decision. Trace the source bars and explain why a result is true, false or unknown. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Trade Signal Monitor** (`trade-signal-monitor`) | Track intraday setups by symbol and strategy in watchlist order. See which candidates just appeared, which persisted and which expired while the feed was silent. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Trading Strategy Auditor** (`trading-strategy-auditor`) | Audit a completed backtest by binding evidence files to the run, recomputing metrics from dated series, and ending with one research disposition; never authorizes live trading. | `local_calculation` —, `csv_input` **required** | workflow_step | beta |

### Advanced Satellite

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Earnings Trade Analyzer** (`earnings-trade-analyzer`) | Analyze recent post-earnings stocks using a 5-factor scoring system (Gap Size, Pre-Earnings Trend, Volume Trend, MA200 Position, MA50 Position). | `fmp` **required** | workflow_step | production |
| **Failed Rally Screener** (`failed-rally-screener`) | Track US stocks and ETFs after a heated weekly run-up and correction, flag failed rebounds, and record daily and weekly 20-period SMA breakdowns on completed bars. | `csv_input` optional, `fmp` optional | research_only | experimental |
| **Institutional Flow Tracker** (`institutional-flow-tracker`) | Use this skill to track institutional investor ownership changes and portfolio flows using 13F filings data. | `fmp` **required** | standalone | production |
| **Options Strategy Advisor** (`options-strategy-advisor`) | Options trading strategy analysis and simulation tool. | `fmp` optional | standalone | production |
| **Pair Trade Screener** (`pair-trade-screener`) | Statistical arbitrage tool for identifying and analyzing pair trading opportunities. | `fmp` **required** | standalone | production |
| **Parabolic Short Trade Planner** (`parabolic-short-trade-planner`) | Screen US equities for parabolic exhaustion patterns and generate conditional pre-market short plans, then evaluate intraday trigger fires from live 5-min bars. | `fmp` **required**, `alpaca` optional | standalone | production |
| **PEAD Screener** (`pead-screener`) | Screen post-earnings gap-up stocks for PEAD (Post-Earnings Announcement Drift) patterns. | `fmp` **required** | workflow_step | production |
| **Stockbee Episodic Pivot Analyzer** (`stockbee-episodic-pivot-analyzer`) | Analyze Stockbee-style Day 1 Episodic Pivot candidates from earnings, guidance, M&A, FDA, analyst, contract, product, short-squeeze, and story/theme catalysts using catalyst quality, gap/range expansion, volume shock, neglect/revaluation context, liquidity, and EP-day-low risk. | `catalyst_events_json` **required**, `fmp` optional, `local_calculation` — | workflow_step | beta |

### Meta / Development Tooling

| Skill | Summary | Integrations | Role | Status |
|---|---|---|---|---|
| **Data Quality Checker** (`data-quality-checker`) | Check market analysis documents and point-in-time equity panels, and compare snapshots across providers offline for differences in membership, prices, corporate actions and delistings. | `local_calculation` — | standalone | production |
| **Dual Axis Skill Reviewer** (`dual-axis-skill-reviewer`) | Review skills in any project using a dual-axis method: (1) deterministic code-based checks (structure, scripts, tests, execution safety) and (2) LLM deep review findings. | `local_calculation` — | workflow_step | production |
| **Earnings Calendar** (`earnings-calendar`) | This skill retrieves upcoming earnings announcements for US stocks using the Financial Modeling Prep (FMP) API. | `fmp` **required** | standalone | production |
| **Economic Calendar Fetcher** (`economic-calendar-fetcher`) | Fetch upcoming economic events and data releases using FMP API. | `fmp` **required** | standalone | production |
| **FXMacroData Calendar** (`fxmacrodata-calendar`) | Fetch official-source macro release-calendar events using FXMacroData for trade planning and event-risk filters. | `fxmacrodata` optional | standalone | beta |
| **Skill Designer** (`skill-designer`) | Design new Claude skills from structured idea specifications. | `local_calculation` — | internal_component | production |
| **Skill Idea Miner** (`skill-idea-miner`) | Mine Claude Code session logs for skill idea candidates. | `local_calculation` — | internal_component | production |
| **Skill Integration Tester** (`skill-integration-tester`) | Validate multi-skill workflows defined in CLAUDE.md by checking skill existence, inter-skill data contracts (JSON schema compatibility), file naming conventions, and handoff integrity. | `local_calculation` — | standalone | production |
| **Trading Skills Navigator** (`trading-skills-navigator`) | Recommend the right workflow, skillset, API profile, and setup path from a natural-language trading goal. | `local_calculation` — | standalone | production |
<!-- skills-index:end name="catalog-en" -->

## Additional Workflow Examples

The main Core + Satellite starting path is described above. The examples below show additional ways to compose skills, including advanced satellite and contributor workflows.

### Daily Market Monitoring
1. Use **Economic Calendar Fetcher** to check today's high-impact events (FOMC, NFP, CPI releases)
2. Use **Earnings Calendar** to identify major companies reporting today
3. Use **Market News Analyst** to review overnight developments and their market impact
4. Use **Breadth Chart Analyst** to assess overall market health and positioning

### Weekly Strategy Review
1. Use **Sector Analyst** to fetch CSV data and identify rotation patterns (optionally provide charts)
2. Use **Technical Analyst** on key indices and positions for trend confirmation
3. Use **Market Environment Analysis** for comprehensive macro briefing
4. Use **US Market Bubble Detector** to assess speculative excess and risk levels

### Individual Stock Research
1. Use **US Stock Analysis** for comprehensive fundamental and technical review
2. Use **Earnings Calendar** to check upcoming earnings dates
3. Use **Market News Analyst** to review recent company-specific news and sector developments
4. Use **Backtest Expert** to validate entry/exit strategies before position sizing

### Strategic Positioning
1. Use **Stanley Druckenmiller Investment** for macro theme identification
2. Use **Economic Calendar Fetcher** to time entries around major data releases
3. Use **Breadth Chart Analyst** and **Technical Analyst** for confirmation signals
4. Use **US Market Bubble Detector** for risk management and profit-taking guidance

### Earnings Momentum Trading
1. Use **Earnings Trade Analyzer** to score recent earnings reactions (gap size, trend, volume, MA position)
2. Use **PEAD Screener** (Mode B) with analyzer output to find PEAD setups (red candle pullbacks → breakout signals)
3. Use **Technical Analyst** to confirm weekly chart patterns and support/resistance levels
4. Use **Liquidity** filters in PEAD Screener to ensure position sizing feasibility
5. Monitor SIGNAL_READY stocks for breakout entries with defined stop-loss (red candle low) and 2R targets

### Income Portfolio Construction
1. Use **Value Dividend Screener** to identify high-quality dividend stocks with sustainable yields
2. Use **Dividend Growth Pullback Screener** to find growth-focused dividend stocks at attractive technical entry points
3. Use **US Stock Analysis** for deep-dive fundamental analysis on top candidates
4. Use **Earnings Calendar** to track upcoming earnings for portfolio holdings
5. Use **Market Environment Analysis** to assess macro conditions for dividend strategies
6. Use **Backtest Expert** to validate dividend capture or growth strategies

### Kanchi Dividend Workflow (US Stocks)
1. Use **Kanchi Dividend SOP** to run Kanchi's 5-step process and create buy plans with invalidation conditions
2. Use **Kanchi Dividend Review Monitor** on a daily/weekly/quarterly cadence to generate `OK/WARN/REVIEW` queues
3. Use **Kanchi Dividend US Tax Accounting** to align holdings with qualified-dividend assumptions and account location
4. Feed `REVIEW` findings back into **Kanchi Dividend SOP** before adding to positions

### Options Strategy Development
1. Use **Options Strategy Advisor** to simulate and compare options strategies using Black-Scholes pricing
2. Use **Technical Analyst** to identify optimal entry timing and support/resistance levels
3. Use **Earnings Calendar** to plan earnings-based options strategies
4. Use **US Stock Analysis** to validate fundamental thesis before deploying capital
5. Review Greeks and P/L scenarios to select optimal strategy (covered calls, spreads, straddles, etc.)

### Portfolio Review & Rebalancing
1. Use **Portfolio Manager** to fetch current holdings via Alpaca MCP and analyze portfolio health
2. Review asset allocation, sector diversification, and risk metrics (beta, volatility, concentration)
3. Review position-level flags (HOLD/ADD/TRIM/SELL candidates) based on thesis validation
4. Use **Market Environment Analysis** and **US Market Bubble Detector** to assess macro conditions
5. Review a rebalancing plan and decide manually which actions, if any, to take

### Statistical Arbitrage Opportunities
1. Use **Pair Trade Screener** to identify cointegrated stock pairs within sectors
2. Analyze mean-reversion metrics (half-life, z-score) and hedge ratios
3. Use **Technical Analyst** to confirm technical setups for both legs of the pair
4. Monitor entry/exit signals based on z-score thresholds
5. Track spread convergence and manage market-neutral positions

### Skill Quality & Automation

- **Data Quality Checker** (`data-quality-checker`)
  - Validates data quality in market analysis documents and blog articles before publication.
  - 5 check categories: price scale inconsistencies (ETF vs futures digit hints), instrument notation consistency, date/weekday mismatches (English + Japanese), allocation total errors (section-limited), and unit mismatches.
  - Advisory mode — flags issues as warnings for human review, exit 0 even with findings.
  - Supports full-width Japanese characters (％, 〜), range notation (50-55%), and year inference for dates without explicit year.
  - No API key required — works offline on local markdown files.

- **Skill Designer** (`skill-designer`)
  - Generates Claude CLI prompts for designing new skills from structured idea specifications.
  - Embeds repository conventions (structure guide, quality checklist, SKILL.md template) into the prompt.
  - Lists existing skills to prevent duplication. Used by the skill auto-generation pipeline's daily flow.
  - No API key required.

- **Dual-Axis Skill Reviewer** (`dual-axis-skill-reviewer`)
  - Reviews skill quality using a dual-axis method: deterministic auto scoring (structure, workflow, execution safety, artifacts, tests) and optional LLM deep review.
  - 5-category auto axis (0-100): Metadata & Use Case (20), Workflow Coverage (25), Execution Safety & Reproducibility (25), Supporting Artifacts (10), Test Health (20).
  - Detects `knowledge_only` skills (no scripts, references only) and adjusts scoring expectations to avoid unfair penalties.
  - Optional LLM axis for qualitative review (correctness, risk, missing logic, maintainability) with configurable weight blending.
  - Supports `--all` flag to review every skill at once, `--skip-tests` for quick triage, and `--project-root` for cross-project review.
  - No API key required.

- **Skill Idea Miner** (`skill-idea-miner`)
  - Mines Claude Code session logs for skill idea candidates, scores them for novelty/feasibility/trading value, and maintains a prioritized backlog.
  - Used by the weekly skill auto-generation pipeline. Can also be run manually.
  - No API key required.

## Contributor Automation

The self-improvement and skill-generation pipelines are maintainer workflows,
not beginner trading steps. See the [Skill Automation Quickstart](docs/dev/skill-automation.md)
([日本語](docs/dev/skill-automation.ja.md)) for behavior, side effects, manual commands, and macOS scheduling.

## Customization & Contribution
- Update `SKILL.md` files to tweak trigger descriptions or capability notes; ensure the frontmatter name matches the folder name when zipping.
- See the [contribution guide](CONTRIBUTING.md) for setup, tests and adding skills. Read the [Code of Conduct](CODE_OF_CONDUCT.md) and [security policy](SECURITY.md) before posting. [Community guidelines and workflow sharing](docs/dev/community.md) · GitHub Discussions (planned)
- When distributing updates, regenerate the matching `.skill` file in `skill-packages/` so web-app users get the latest version:
  ```bash
  python3 scripts/package_skills.py --skill <skill-name>
  ```

## API Requirements

Several skills require API keys for data access:

### Skills Requiring APIs

<!-- skills-index:start name="api-requirements-en" -->
<!-- Generated by scripts/generate_catalog_from_index.py; do not edit by hand. -->

For each skill's FMP, FINVIZ Elite and Alpaca requirements, see the [API Requirements Matrix](docs/en/skill-catalog.md#api-requirements-matrix), generated from [skills-index.yaml](skills-index.yaml). Check the [individual skill guides](docs/en/skills/index.md) for mode-specific prerequisites and offline alternatives before configuring credentials.
<!-- skills-index:end name="api-requirements-en" -->

### API Setup

**Financial Modeling Prep (FMP) API:**
- Free tier: 250 requests/day. The free plan does not serve every endpoint: several skills need the stock screener, economic calendar, 13F ownership or some quote endpoints and require a paid plan (see [FMP plans](https://tradermonty.github.io/claude-trading-skills/en/getting-started/#fmp-plans) and the API Requirements Matrix)
- Sign up: https://financialmodelingprep.com/developer/docs
- Set environment variable: `export FMP_API_KEY=your_key_here`
- Or provide key via command-line argument when prompted

**FINVIZ Elite API:**
- Subscription: $39.50/month or $299.50/year
- Sign up: https://elite.finviz.com/
- Set environment variable: `export FINVIZ_API_KEY=your_key_here`
- Provides fast pre-screening for dividend screeners

**Alpaca Trading API:**
- Free paper trading account available
- Sign up: https://alpaca.markets/
- Requires Alpaca MCP Server configuration
- Set environment variables:
  ```bash
  export ALPACA_API_KEY="your_api_key_id"
  export ALPACA_SECRET_KEY="your_secret_key"
  export ALPACA_PAPER="true"  # or "false" for live trading
  ```

**Web search (optional backend):**
- Skills that list `websearch` (such as `market-news-analyst` and `market-environment-analysis`) use the built-in WebSearch / WebFetch tools by default; nothing changes if you keep them
- You can add any web search MCP server or CLI to your Claude setup instead. [Firecrawl](https://www.firecrawl.dev/) is one example ([install docs](https://docs.firecrawl.dev/mcp-server)), and its finance sources are listed on [Firecrawl Alexandria](https://alexandria.firecrawl.dev/categories/finance). [SpecStream](https://specstream.ai/) is another ([install docs](https://specstream.ai/docs/mcp/claude)). So is [SearchApi](https://www.searchapi.io/) ([install docs](https://www.searchapi.io/integrations/mcp)). [TinyFish](https://www.tinyfish.ai/) works the same way ([install docs](https://docs.tinyfish.ai/mcp-integration)). The Apify MCP server ([install docs](https://docs.apify.com/mcp)) can run search Actors such as [Google News Scraper](https://apify.com/khadinakbar/google-news-scraper) and [Google SERP Scraper](https://apify.com/khadinakbar/scrape-google-serp); it needs an Apify account, and these Actors are paid per use
- The skills don't switch backends on their own, so ask Claude to use the one you added

## Support & Further Reading
- Claude Skills launch overview: https://www.anthropic.com/news/skills
- Claude Code Skills how-to: https://docs.claude.com/en/docs/claude-code/skills
- Financial Modeling Prep API: https://financialmodelingprep.com/developer/docs
- See also (complementary third-party repo): for timer-driven US watchlist price alerts, see [us-watchlist-alerts](https://github.com/eli-alvarado/us-watchlist-alerts)

Questions or suggestions? Open an issue or include guidance alongside the relevant skill folder so future users know how to get the most from these trading assistants.

## Star History

<a href="https://www.star-history.com/?repos=tradermonty%2Fclaude-trading-skills&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=tradermonty/claude-trading-skills&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=tradermonty/claude-trading-skills&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=tradermonty/claude-trading-skills&type=date&legend=top-left" />
 </picture>
</a>

## License

All skills and reference materials in this repository are provided for educational and research purposes.
