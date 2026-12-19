---
layout: default
title: Getting Started
parent: English
nav_order: 1
lang_peer: /ja/getting-started/
permalink: /en/getting-started/
---

# Getting Started
{: .no_toc }

Installation instructions, API key setup, and a hands-on tutorial to run your first skill.
{: .fs-6 .fw-300 }

New to the project? The [FAQ]({{ '/en/faq/' | relative_url }}) answers common
questions about access, cost, safety, and scope. New to the trading vocabulary
used below? Keep the [Glossary]({{ '/en/glossary/' | relative_url }}) open as a
plain-language reference.

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## Preview the Outputs

These illustrated excerpts use fictional data. They show what a recommendation, risk review, and closed-trade review can look like before you install a skill. They are not live data or trading instructions.

Select a preview to open the full-size SVG; on a phone, zoom after opening.

[![Illustrative Navigator recommendation for a 15-minute daily market check and its three required skills]({{ '/assets/previews/navigator-recommendation.svg' | relative_url }})]({{ '/assets/previews/navigator-recommendation.svg' | relative_url }})

**Find a starting path:** [Trading Skills Navigator]({{ '/en/skills/trading-skills-navigator/' | relative_url }}) recommends a workflow from your goal.

[![Illustrative market posture with 36 percent exposure ceiling, REDUCE_ONLY, and LOW confidence because critical inputs are missing]({{ '/assets/previews/market-posture.svg' | relative_url }})]({{ '/assets/previews/market-posture.svg' | relative_url }})

**Review the daily posture:** [Market Regime Daily]({{ '/en/workflows/' | relative_url }}) ends with a human decision gate.

[![Illustrative weekly digest with four fictional closed trades, 50 percent win rate, and 75 dollars realized profit]({{ '/assets/previews/weekly-digest.svg' | relative_url }})]({{ '/assets/previews/weekly-digest.svg' | relative_url }})

**Review completed trades:** [Weekly Performance Digest]({{ '/en/skills/weekly-performance-digest/' | relative_url }}) summarizes outcomes and lessons.

**Make your first report:** Follow the [Offline Quick Start]({{ '/en/offline-quickstart/' | relative_url }}) after these previews. It uses fictional inputs without provider keys, then helps you choose a path with the Navigator.

---

## Prerequisites

> **What this actually costs:** Claude Web Skills are currently available on
> Free, Pro, Max, Team, and Enterprise accounts. Claude Code has separate account
> requirements and is not included with the Claude.ai Free plan. FMP, FINVIZ
> Elite, and Alpaca are optional or skill-specific integrations; the five-skill
> starter path does not require a paid market-data API subscription. Verify
> current access in Anthropic's
> [Skills help](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
> and [Claude Code setup guide](https://code.claude.com/docs/en/getting-started).
{: .note }

| Item | Required | Description |
|------|----------|-------------|
| Claude Account | Yes | Claude Web account with Skills access, or a separately eligible Claude Code account |
| Python 3.11.5+ | For script-based skills | Not needed for the TraderMonty Research web plugin. Required for the shared repository environment. Standalone packaged skills may retain Python 3.9 support. Most skills use Python-based data fetching |
| FMP API Key | Optional | Financial Modeling Prep API. Required by screening skills (free tier available) |
| FINVIZ Elite | Optional | Speeds up dividend screeners 70-80% and improves Theme Detector coverage |
| Alpaca Account | Optional | Required only for Portfolio Manager skill (free paper trading available) |

---

## Installation

To try a few skills with no setup, start with the TraderMonty Research plugin in the Claude web app. For the full set of skills, install the Claude Code plugins.

### Claude Code plugin (recommended)

Add this repository as a plugin marketplace, then install the packs you want. Type these in Claude Code:

```text
/plugin marketplace add tradermonty/claude-trading-skills
/plugin install trading-skills-analysis@claude-trading-skills
/plugin install trading-skills-screeners@claude-trading-skills
/reload-plugins
```

From a terminal, the same commands are `claude plugin marketplace add ...` and `claude plugin install ...`.

| Plugin | What it contains |
|---|---|
| `trading-skills-analysis` | Market regime, breadth, news and chart analysis |
| `trading-skills-screeners` | Equity screeners and candidate discovery |
| `trading-skills-backtesting` | Backtests, edge research and strategy design |
| `trading-skills-portfolio` | Portfolio, position sizing, journaling and dividend operations |

> Skills that run Python scripts still need their Python dependencies and, for some, an API key. Each skill lists its dependencies in `skills/<skill-name>/requirements.txt` in this repository. See [API key setup](#api-key-setup) below. The command examples on this page that start with `python3 skills/...` run from a clone of this repository.
{: .note }

### Claude web app: TraderMonty Research plugin (try it in the browser)

TraderMonty Research is a small edition of these skills, listed in Claude's plugin directory. It needs no Python and no API key, and uses Claude's web search. The first published edition has three skills: single-stock analysis (`us-stock-analysis`), ranking of market-moving news (`market-news-analyst`) and choosing statistical methods for trading research (`quant-method-selector`). The current source adds 18-month scenarios from a news headline (`scenario-analyzer`), from edition 0.2.0 on, so a listing updated since then shows four; `directory/edition.json` is the list the source is built from. The directory can refuse an update that adds a skill, so your listing can be one edition behind the source. Asking for a scenario analysis is the check: if `scenario-analyzer` does not answer, you have the three-skill edition, and the `.skill` upload in the next section adds it.

1. Sign in to [claude.ai](https://claude.ai) and open **Customize > Plugins**.
2. Search for `TraderMonty` and open **TraderMonty Research**. You can also open the [plugin page](https://claude.ai/customize/plugins/id/e1541e8f-0710-4566-945e-448eb1ae5f72%40anthropic-plugin-directory) directly.
3. Click **Add**. The button changes to **Added**.
4. Click **Try in chat**, or start a new chat, and ask, for example, "Analyze AAPL" or "What moved the markets this week?"

The search is the availability check: if TraderMonty Research does not appear for your account or plan, this edition is not open to it, and the individual `.skill` upload in the next section is the working alternative.

The other skills in this repository are not in this edition yet. To use them in the web app, upload them one at a time as described in the next section.

### Claude web app: upload individual skills

1. If [GitHub Releases](https://github.com/tradermonty/claude-trading-skills/releases/latest) is empty, open [skill-packages/](https://github.com/tradermonty/claude-trading-skills/tree/main/skill-packages), choose one file such as `position-sizer.skill`, and click **Download raw file**. This is a development snapshot of `main`. Use the same commit for any related files.
   When a tagged release is available, prefer its `.skill` asset and [verify the download](https://github.com/tradermonty/claude-trading-skills/blob/main/docs/dev/release-compatibility.md) with `SHA256SUMS` from the same tag. That checksum does not cover other revisions.
2. For an individual account, open **Settings > Capabilities** and enable **Code execution and file creation**. Team and Enterprise users may need an organization owner to enable Skills.
3. Open **Customize > Skills** and upload the downloaded `.skill` file.
4. Confirm that the skill appears in Customize > Skills, and enable it if needed.

The repository archive from GitHub’s **Code > Download ZIP** cannot be uploaded as an individual skill.

> See Anthropic's [current Skills help](https://support.claude.com/en/articles/12512180-use-skills-in-claude) for account-specific setup and troubleshooting.
{: .note }

### Claude Code: copy individual skills from a clone

```bash
# 1. Clone the repository
git clone https://github.com/tradermonty/claude-trading-skills.git

# 2. Copy the desired skill folder to your personal Claude Code skills directory
mkdir -p ~/.claude/skills
cp -r claude-trading-skills/skills/finviz-screener ~/.claude/skills/

# 3. Enter the checkout for the Python commands below
cd claude-trading-skills

# 4. Restart only if the top-level skills directory was created after startup
```

Run the following repository commands from this checkout root.

> Claude Code can also discover project-only skills from
> `.claude/skills/`. See the
> [Claude Code setup guide](https://code.claude.com/docs/en/getting-started)
> for supported accounts and installation.
{: .note }

> `.skill` packages are built from source folders with tests and local build artifacts omitted. Edit a source folder to customize a skill, then run `python3 scripts/package_skills.py --skill <skill-name>` before distributing it via the web app.
{: .tip }

---

## API Key Setup

### Financial Modeling Prep (FMP)

The primary data API used by most screening skills for fundamentals, quotes, and historical prices.

**Sign up:** [https://site.financialmodelingprep.com/developer/docs](https://site.financialmodelingprep.com/developer/docs)

```bash
# Set via environment variable (recommended)
export FMP_API_KEY=your_key_here

# Or pass as a command-line argument when running scripts
python3 skills/canslim-screener/scripts/screen_canslim.py --api-key YOUR_KEY
```

#### FMP plans (as of 2026-11)
{: #fmp-plans }

Prices and limits below were read on 2026-11-14 from the Personal Use tab of FMP's pricing page (open `site.financialmodelingprep.com/pricing-plans` in a browser). They cover personal-use plans only. FMP changes plans and runs promotions, so check the page for current prices and for commercial plans. This is the only place in this repository that lists FMP prices; other pages link here.

| Plan | Monthly | Billed annually | Rate limit | Notes |
|------|---------|-----------------|------------|-------|
| Basic (free) | Free | -- | 250 calls/day | End-of-day data, profile and reference data |
| Starter | $29/month | $19.00/month | 300 calls/minute | Up to 5 years of history, US coverage |
| Premium | $69/month | $49.00/month | 750 calls/minute | Up to 30 years of history |
| Ultimate | $139/month | $99.00/month | 3,000 calls/minute | Full history, global coverage |

The free plan is enough for small universes that use endpoints included in Basic. The stock screener is not included in Basic (see below). The paid plans state their limits per minute; the page also lists other plan limits, so check it before sizing a large run.

Plan-gated endpoints (as of 2026-11):
The stock/company screener and economic calendar endpoints returned HTTP 402 on a Basic key.

The per-symbol analysis endpoints the dividend screeners use after screening (ratios, income-statement, stock dividends, historical prices) were also reported returning HTTP 402 in a synthetic review for issue #777; that has not been verified on a live Basic key. When any of them is plan-gated, the screeners report the run as plan-gated instead of returning zero candidates.

Institutional-ownership (13F) data was also unavailable on the same key; it was an unavailable dataset, not an HTTP refusal. Skills that rely on these endpoints need a plan that includes them; check `site.financialmodelingprep.com/pricing-plans`.

### FINVIZ Elite

Speeds up dividend screener execution (70-80% faster) and provides full industry coverage for Theme Detector.

| Plan | Cost | Notes |
|------|------|-------|
| Monthly | $39.50/mo | Real-time data, fast API access |
| Annual | $299.50/yr (~$24.96/mo) | Best value with annual discount |

**Sign up:** [https://elite.finviz.com/](https://elite.finviz.com/)

```bash
export FINVIZ_API_KEY=your_key_here
```

### Alpaca Trading

Required for Portfolio Manager to retrieve live holdings for analysis and
rebalancing proposals. This read-and-analyze integration does not submit broker orders;
separate human confirmation and execution are required.

| Plan | Cost | Notes |
|------|------|-------|
| Paper Trading | Free | Simulated environment, full API access |
| Live Trading | Free (no commissions) | Stocks and ETFs |

**Sign up:** [https://alpaca.markets/](https://alpaca.markets/)

```bash
export ALPACA_API_KEY="your_api_key_id"
export ALPACA_SECRET_KEY="your_secret_key"
export ALPACA_PAPER="true"  # set to "false" for live trading
```

---

## Your First Skill -- FinViz Screener

FinViz Screener is the easiest skill to try because it requires **no API key**. It is in the `trading-skills-screeners` plugin. You describe screening criteria in natural language, and Claude builds a FinViz filter URL and opens the results in Chrome.

### Example Prompt

Tell Claude:

```
Find stocks with EPS growth > 25% and price above SMA200
```

### What Claude Does

1. **Parses** your natural language and maps it to FinViz filter codes:
   - `fa_epsqoq_o25` (Quarterly EPS growth > 25%)
   - `ta_sma200_pa` (Price above SMA200)
2. **Presents** the selected filters in a table for your confirmation.
3. **Builds** the URL and opens the FinViz screener results page in Chrome.

### Expected Output

- Chrome opens with the FinViz Screener results matching your criteria.
- Stocks are displayed in a sortable table.
- Switch between Overview, Valuation, Financial, and Technical views for deeper analysis.

> For advanced usage including Japanese input, programmatic mode, and 14+ pre-built recipes, see the [FinViz Screener Guide]({{ '/en/skills/finviz-screener/' | relative_url }}).
{: .tip }

---

## Troubleshooting

### Skill Not Loading

| Cause | Fix |
|-------|-----|
| `name` field in SKILL.md does not match the folder name | Verify that `name` in the YAML frontmatter exactly matches the skill folder name |
| Skill folder placed in the wrong directory | Confirm the folder is inside Claude Code's Skills directory |
| Plugin installed but its skills do not appear | Run `/plugin` to check that the plugin is installed and enabled, then run `/reload-plugins` |
| Top-level skills directory created after this session started | Restart Claude Code once. Changes inside an existing skills directory are detected automatically |

### API Key Errors

```
ERROR: FMP API key not found. Set FMP_API_KEY environment variable or use --api-key argument.
```

**Fix:**
1. Verify the environment variable is set: `echo $FMP_API_KEY`
2. Add `export FMP_API_KEY=your_key` to your shell config (`.zshrc` or `.bashrc`) and reload it
3. As a fallback, pass the key directly with `--api-key YOUR_KEY`

### Python Dependency Errors

```
ModuleNotFoundError: No module named 'requests'
```

**Fix:**

```bash
pip install requests beautifulsoup4 lxml pandas numpy yfinance
```

> Required dependencies vary by skill. Check the Prerequisites section in each skill's guide for specifics.
{: .note }

### FMP API Rate Limit

```
ERROR: 429 Too Many Requests - Rate limit exceeded
```

**Fix:**
1. The script automatically retries after 60 seconds.
2. If you hit the free tier limit (250 calls/day), it resets at midnight UTC.
3. Reduce the analysis scope with `--max-candidates` to lower API usage.
4. For frequent use, consider a paid FMP plan. See [FMP plans](#fmp-plans) for current prices and limits.
