# Claude Trading Skills Project Vision

Version: 0.3
Last updated: 2026-12-19

Japanese version: [PROJECT_VISION.ja.md](PROJECT_VISION.ja.md)

Claude Trading Skills is a Claude Skills-based decision and research OS for individual investors and traders.

It has two pillars that share one risk, record, and review layer:

- **Investing and discretionary trading**: use long-term investing as the foundation, take disciplined swing-trading opportunities only when market conditions allow, and improve through journaling and review.
- **Quant and strategy research**: record each hypothesis and its test plan before testing, check the data, test with realistic costs, audit the results, and log every trial as it happens, all before any capital is put at risk.

## 1. Mantra

**Empower solo traders, growing together.**

This project exists to help individual traders move beyond isolated discretionary decisions and build repeatable processes, explicit risk management, journaling, review, and continuous improvement loops with Claude Skills.

Here, **solo** does not mean isolated. The project is designed for traders who make their own decisions and take their own risk, while allowing workflows, reviews, and improvement practices to grow through shared practice.

## 2. Important Notice and Disclaimer

This repository provides Claude Skills and related materials for educational, research, and process-improvement purposes. It does not provide financial advice, investment advisory services, trading signals, broker execution, tax advice, or legal advice.

Investing and trading involve risk, including loss of principal. Historical data, backtests, screening results, sample reports, and AI-generated analysis do not guarantee future results. All trading decisions, position sizing, risk management, tax/regulatory compliance, and broker usage decisions are solely the user's responsibility.

This project is provided under the MIT License. The software and materials are provided **"AS IS, WITHOUT WARRANTY"**, as stated in the license.

## 3. Origin and Why It Is Open Source

This project started because the author wanted to use AI to improve his own trading process.

For individual traders, especially those who invest and trade while also having work, family, or other life responsibilities, time, information overload, emotional control, and risk management are real constraints. Claude Trading Skills was created to make it easier to maintain a process for market review, candidate generation, trade planning, risk management, journaling, and review under those constraints.

The project is first and foremost a practical tool that the author uses daily and weekly. It exists to improve the author's own trading process, build a more resilient decision process, and keep learning from records and reviews. At the same time, it is open source because the same workflows may be useful to other people facing similar constraints.

The stance is **first for self, open for others**. The first user is the author. Even when outside feedback is limited, the project should keep improving as a tool the author actually uses. On top of that, the project aims to let workflows, reviews, and improvement practices accumulate as shared practical knowledge for individual traders.

The author's interest has since grown from discretionary decisions toward systematic, quantitative strategy research. Under the same **first for self** stance, the project grows with that practice: quant research is now a second pillar of this repository, not a separate project.

Claude Trading Skills does not provide a finished formula for winning. The author is also a trader still learning. This repository is not a place to hand out "answers." It is a place to share practical workflows that help individual traders strengthen their judgment, manage risk, learn from records, and improve gradually.

## 4. Core Thesis

The goal of this project is not to predict markets better than everyone else.

The goal is to help individual investors and traders make decisions that are more structured, risk-aware, reviewable, and improvable.

The core flow of this project is not:

```text
Ask -> Signal -> Trade
```

The core loop is:

```text
Plan -> Trade -> Record -> Review -> Improve
```

The research pillar follows the same idea with its own loop:

```text
Declare -> Data check -> Test -> Validate -> Decide
```

The research record starts at Declare, before any test: the hypothesis, the evaluation protocol, the holdout, and the search plan. Every trial, revision, and holdout view is then appended as it happens, and the final step reviews that record. A record written after the fact does not count as a predeclaration.

Here the product is not a strategy that looks good in one backtest. It is evidence that a researcher can trust and revisit later. A rejected hypothesis is a valid result.

Claude Trading Skills is not a signal engine. It aims to be a **decision-process OS** that helps individual traders use AI to build a more resilient decision process while consistently managing judgment, risk, records, and improvement.

## 5. Purpose

Claude Trading Skills is a repository of Claude Skills focused on US stocks, ETFs, dividend investing, swing trading, macro analysis, and systematic (quant) strategy research, with options and event-driven strategies included where appropriate.

The skills support decisions such as:

- Understanding market conditions
- Screening trade or investment candidates
- Building trade plans
- Calculating position size
- Reviewing portfolio risk
- Recording trade hypotheses
- Reviewing outcomes and identifying improvements
- Testing new strategy ideas
- Designing research and choosing statistical and machine-learning methods
- Testing systematic strategies with costs and out-of-sample checks
- Auditing backtest results and recording every trial, including rejected ones

The project is not merely a collection of useful analysis tools. It aims to be a **decision-support system** for individual traders.

In particular, it aims to help individual investors who use long-term investing as their base and want to use limited time efficiently for swing trading when market conditions allow, without taking excessive risk and while improving through records and review. It also aims to help individuals research systematic strategies with the discipline of a professional research process: explicit hypotheses, checked data, honest validation, and a full record of what was tried.

## 6. What This Project Is / Is Not

| This project is | This project is not |
| --- | --- |
| A decision-support system | Financial advice or investment advisory service |
| A trading workflow toolkit | A buy/sell signal service |
| A risk management and review framework | A profit guarantee system |
| A Claude Skills repository | A broker execution platform |
| A system that supports the trader's learning loop | A fully automated trading bot |
| A systematic strategy research workbench | A live order-execution or always-on trading system |

Research work may be automated: data checks, backtests, metrics, and audits can run without a human at each step. The decision to trade a strategy, and every live order, stays with the user.

This project does not replace the trader's judgment. It helps make the trader's decision process explicit, repeatable, reviewable, and improvable.

Final decisions and risk responsibility always remain with the user. The detailed disclaimer is centralized in "Important Notice and Disclaimer," and this stance should not change as the project grows.

## 7. Target Users

The project serves two primary groups: **time-constrained individual investors and swing traders**, and **individual researchers of systematic strategies**.

The first group uses long-term investing and dividend investing as the foundation for wealth building, while seeking additional return through short- to medium-term swing trades when market conditions are favorable. They have work, family, or life constraints, so they need to make daily decisions more efficient and systematize risk management and journaling.

The second group researches systematic strategies on their own: they want to test ideas with realistic costs and honest validation, and to keep a record of every trial before trading anything.

### Primary Users

The first users to prioritize are:

| Persona | Main Goal | Needed Path |
| --- | --- | --- |
| Part-time swing trader | Daily market review, candidate generation, trade planning | `market-regime-daily` / `swing-opportunity-daily` |
| Growth investor who wants stronger risk control | Separate offensive markets from defensive markets | `market-regime` / `exposure` workflow |
| Dividend and long-term investor | Find dividend stocks, review holdings, check portfolio structure | `core-portfolio` / `dividend-income` |
| Individual quant / systematic researcher | Turn an idea into evidence that a strategy works or does not | `strategy-research` / `strategy-research-pipeline` |

### Secondary / Advanced Users

The project can also support:

| Persona | Main Goal | Needed Path |
| --- | --- | --- |
| Event / earnings trader | Find opportunities after earnings, news, or economic events | `advanced-satellite` / `earnings-event` |
| Short-strategy trader | Monitor weak stocks or overextended stocks in risk-off environments | `advanced-satellite` / `risk-off-short` |
| Algo strategy developer | Validate a simple rule or an existing Expert Advisor in an external engine (manifoldbt; MT5 Strategy Tester on Windows) | `manifoldbt-backtester` / `mt5-robot-tester` |
| Advanced user | Extend custom workflows, YAML manifests, and CLI tools | manifests / scripts / API matrix |

This project is not primarily designed for:

- Users expecting a live auto-trading bot from this repository
- Users who want guaranteed profit or outsourced trading signals
- Users who do not want to manage risk or keep records
- Users focused only on short-term scalping

## 8. Two Pillars

### Pillar 1: Core + Satellite

Investors and traders in the first pillar operate with a **Core + Satellite** structure:

- **Core**: Long-term investing, dividend stocks, ETFs, portfolio management
- **Satellite**: Swing trading, themes, breakouts, post-earnings momentum
- **Advanced Satellite**: Short strategies, event strategies, options strategies where appropriate
- **Shared Layer**: Market regime, risk management, position sizing, journaling, review

The key is not to mix the purpose, timeframe, and risk profile of Core and Satellite activities.

This pillar provides an operating process for individual investors who use long-term wealth building as the foundation and seek disciplined short- to medium-term trading opportunities only when market conditions allow.

Advanced Satellite includes areas with higher risk, more complex assumptions, or additional execution constraints. Short strategies, event strategies, and options strategies should only be used with sufficient experience, explicit loss limits, manual review, understanding of API and broker constraints, and pre-validated workflows. A heavily implemented skill is not necessarily part of the first recommended path for the first pillar's primary user.

### Pillar 2: Quant and Strategy Research

The second pillar supports systematic research from idea to evidence:

- **Hypothesis and iteration**: `trade-hypothesis-ideator`, the `edge-*` skills, `stockbee-20pct-study` (needs FMP), `strategy-pivot-designer`
- **Research design and methods**: `quant-method-selector`
- **Data check**: `data-quality-checker` (research panel structural check)
- **Evidence**: `cross-sectional-edge-miner`, `event-edge-miner`
- **Testing**: `manifoldbt-backtester`, `backtest-expert`, `mt5-robot-tester`
- **Audit**: `trading-strategy-auditor`, `residual-edge-analyzer`
- **Research record, from the first step**: `strategy-research-journal`, started before any test and appended at every step

Most of these skills are still experimental or beta.

Quant research and automated execution are separate choices. Where the first pillar's skills support the instrument and position structure, research results can inform a manual trade plan through their planning, sizing, and journaling skills. Many of those skills assume long US equity positions; FX strategies tested in MT5, for example, are outside their scope.

### What Belongs in This Repository

| Work | Where |
| --- | --- |
| Hypothesis generation, data checks, statistical analysis, backtests, strategy audits | This repository |
| Designing strategy specs and blueprints; operating and validating external backtest engines | This repository |
| Always-on systems, live orders, order reconciliation, recovery and incident handling | A separate repository |

## 9. Current State

This repository already contains many skills. Broadly, they cover:

- **Market analysis**: Market regime, breadth, sectors, macro, news, bubble risk
- **Screening**: CANSLIM, VCP, dividend stocks, post-earnings momentum, themes, institutional flows
- **Trade planning**: Breakouts, Parabolic Short, position sizing, exposure management
- **Portfolio and records**: Portfolio management, hypothesis tracking, trade records, postmortems
- **Strategy and quant research**: Edge research pipeline, strategy ideation, method selection, cross-sectional and event studies, backtest engines, audits, residual analysis, research journal
- **Quality and meta-skills**: Skill design, review, integration testing, improvement loops

Individual skills have become substantial. From a user's perspective, several problems remain:

- It is hard to know which skill to use
- It is hard to see how multiple skills should be sequenced
- The full before-and-after trade workflow is not yet clearly packaged
- GitHub and `.skill` files can be intimidating for less technical users
- Skill outputs are not yet fully connected to a continuous learning loop
- The quant research skills are not yet connected end to end. The current `strategy-research-pipeline` workflow leaves the backtest to a separate run, and the newer research skills are not in any workflow yet

The next stage is less about adding more skills and more about **bundling skills into usable forms**, **guiding users to the right path**, and **turning them into operational workflows**.

## 10. Strategic Direction: From Skill Collection to Trading OS

The next direction of the project can be summarized as:

> From a skill collection to a Trading OS for solo traders.

By Trading OS, we mean a workflow layer that connects market context, risk budgeting, strategy selection, candidate generation, trade planning, manual execution gates, journaling, review, and improvement for daily and weekly investment decisions. The same OS also covers the research loop, from hypothesis to audited and recorded evidence.

This Trading OS is not meant to make individual traders win easily. It is meant to help them stay in the game, manage risk, learn from records, and improve their decision process gradually, even with limited time.

The ideal experience looks like this:

1. A user describes what kind of trading or investing they want to do in natural language
2. The system understands their goals, experience, time budget, risk tolerance, and API environment
3. It recommends an appropriate skillset and workflow
4. The user can review market conditions, risk, candidates, and trade plans in order
5. After the trade, the user records the hypothesis and outcome, then feeds the lessons into the next iteration

If this flow works, even users who are not comfortable with GitHub or tool setup can access the value of the project step by step.

## 11. Project Architecture

The project should be organized in these layers:

```text
1. Individual Skills
    |
2. Skill Inventory / API Matrix
    |
3. Skillsets
    |
4. Workflows
    |
5. Trading Skills Navigator
    |
6. User Entry Points
    |
7. Journal / Postmortem / Learning Loop
```

Each layer has a distinct role:

| Layer | Role |
| --- | --- |
| Skills | Small specialist capabilities for analysis, calculation, planning, and records |
| Skill Inventory / API Matrix | The single source of truth for use cases, required APIs, difficulty, and inputs/outputs |
| Skillsets | Purpose-specific bundles that define which skills belong together |
| Workflows | Operational sequences, decision gates, and artifact handoffs |
| Navigator | An interactive guide that recommends skillsets and workflows based on user goals |
| User Entry Points | Docs, starter prompts, CLI, future web UI, and other ways to start using the project |
| Learning Loop | Journaling, review, and improvement mechanisms that grow both the skills and the trader |

This structure reduces drift between skill source files, documentation, recommendation logic, and workflows. The Navigator provides interactive recommendations, while User Entry Points provide static docs, starter prompts, CLI tools, and future web UI paths.

## 12. Roadmap

### Phase 0: Vision and Metadata — ✅ complete for the metadata / SSoT layer (2026-05-17)

> **Status:** `skills-index.yaml` is the SSoT (PR #84). All currently indexed skills carry id / display_name / category / status / summary / integrations[] / timeframe / difficulty / inputs / outputs, and `--strict-metadata` is enforced in CI and the pre-push hook. No functional metadata/SSoT work remains; future work is routine docs maintenance.

First, organize the existing skill set and make the overall project easier to explain.

Main tasks:

- Document the project vision and roadmap
- Create `skills-index.yaml` or `skills-inventory.yaml`
- Update skill list, categories, and API requirements
- Structure each skill's use case, timeframe, difficulty, and required APIs
- Clean up stale descriptions and duplicated wording

Definition of done:

- `PROJECT_VISION.md` and `PROJECT_VISION.ja.md` exist
- `skills-index.yaml` or `skills-inventory.yaml` exists
- All skills have initial classifications for category, use case, required API, difficulty, and timeframe
- The API requirements matrix is current
- Docs are consistent with the actual number of skills, categories, and descriptions

### Phase 1: Trading Skills Navigator v0 — ✅ v0 implemented (2026-05-17)

> **Status:** `skills/trading-skills-navigator/` ships a deterministic recommender (`recommend.py`) that reads the repo-root SSoT and falls back to a bundled `metadata_snapshot.json` for the Claude Web App, plus manifest-driven setup. A 10-question recommendation regression suite already exists (`scripts/tests/test_recommend.py::CONTRACT`). Ongoing: UX polish, real-user smoke tests, and prompt examples.

Create a meta-skill that acts as the guide for this repository.

When the user says, "I want to do X," the Navigator recommends the right skills, combinations, setup path, and workflow.

Phase 1 focuses on interactive AI recommendations. It should guide users toward the right skillset and workflow based on their goals, experience, time budget, and API environment.

Example questions:

- "I want to invest long term but swing trade only when the market is favorable"
- "I have 15 minutes each morning and want to know whether I can take risk today"
- "I want to separate long-term holdings from short-term trading risk"
- "I want to review my holdings and dividend candidates this week"
- "I want to do swing trading"
- "I want to find dividend stocks"
- "I want to use short strategies"
- "I want to know what works without API keys"
- "I want a beginner-friendly starting path"

Definition of done:

- `skills/trading-skills-navigator/` exists
- It can return a recommended skillset and workflow for 10 representative user questions
- It can separate API-key and no-API paths
- It can explain setup paths for Claude Web App and Claude Code

### Phase 2: Skillsets — ✅ partial: 6 skillsets implemented

> **Status:** `skillsets/` ships `market-regime`, `core-portfolio`, `swing-opportunity`, `dividend-income`, `trade-memory`, and `strategy-research` manifests (with `skillsets/README.md`), guarded by `validate-skillsets` + the `skillset-docs-drift` gate, and consumed by the Navigator. `dividend-income` is a canonical `skills-index.yaml` category backed by `kanchi-dividend-weekly`. The remaining skillset candidate, `advanced-satellite`, is deferred and tracked in [#715](https://github.com/tradermonty/claude-trading-skills/issues/715).

Create purpose-specific manifests that bundle skills.

Initial candidates:

- `core-portfolio`
- `market-regime`
- `swing-opportunity`
- `trade-memory-loop`
- `dividend-income`
- `strategy-research`
- `advanced-satellite`

`advanced-satellite` includes higher-complexity strategies such as risk-off short, earnings event, options, and thematic momentum.

Definition of done:

- YAML manifests exist for the 7 major skillsets
- Each skillset defines required / recommended / optional skills
- Each skillset documents target users, timeframe, required APIs, and when not to use it
- The Navigator can use skillset manifests for recommendations

### Phase 3: Workflows — ✅ partially complete (2026-05-09)

> **Status:** PR #85 shipped the 5 Core + Satellite manifests (`core-portfolio-weekly`, `market-regime-daily`, `swing-opportunity-daily`, `trade-memory-loop`, `monthly-performance-review`) under `workflows/`, validated by `--strict-workflows`. The offline `strategy-research-pipeline` and the weekly `earnings-weekly` manifests are also shipped; `risk-off-short-daily` remains follow-up, tracked in [#715](https://github.com/tradermonty/claude-trading-skills/issues/715).

Skillsets are not enough for real operations. Trading requires sequence, decision gates, and artifact handoffs.

A typical workflow:

1. **Market Context**: Review market conditions
2. **Risk Budget**: Decide how much risk to take
3. **Strategy Selection**: Select which strategy is allowed today
4. **Candidate Generation**: Find candidates
5. **Trade Planning**: Define entry / stop / target / size
6. **Manual Execution Gate**: Review before any real order
7. **Monitoring**: Monitor triggers and invalidation
8. **Journal / Postmortem**: Record and review

Initial candidates:

- `core-portfolio-weekly`
- `market-regime-daily`
- `swing-opportunity-daily`
- `trade-memory-loop`
- `monthly-performance-review`

Advanced workflow candidates:

- `risk-off-short-daily`
- `earnings-weekly`
- `macro-morning-brief`
- `strategy-research-pipeline`

Definition of done:

- At least 3 operational workflows are defined in YAML
- Each workflow has inputs, outputs, decision gates, skills used, and manual review items
- There is a daily / weekly path that a part-time trader can run in 15-60 minutes
- Each trade workflow connects to a journal entry or postmortem
- At least 1 workflow can be explained end-to-end with sample data

### Phase 4: User-Friendly Entry Points — ✅ partially complete (2026-05-24)

> **Status:** README (EN/JA) has a Recommended Starting Path + No-API starter path keyed to the 5 workflows; generated workflow & skillset doc pages exist; the Navigator is the natural-language on-ramp; the dedicated [Find Your Workflow](docs/en/find-your-workflow.md) ([日本語](docs/ja/find-your-workflow.md)) on-ramp is now published (PR #142); and the [Hermes Trading Research Agent Work Package](https://github.com/tradermonty/hermes-trading-research-agent-work-package) companion is linked from the README (PR #140) as a ready-to-run agent-style usage path. Broader quickstart polish (starter prompts, API setup wizard, web UI) remains follow-up.

Make the project easier for users who are not comfortable with GitHub or `.skill` files.

Phase 4 focuses on static entry points and distribution paths. It should provide docs, quickstarts, starter prompts, CLI tools, and eventually web UI paths so a new user can start even without the Navigator.

Candidates:

- Core + Satellite quickstart
- ✅ ["Find Your Workflow" document](docs/en/find-your-workflow.md) (PR #142, merged 2026-05-24)
- 15-minute daily routine
- 60-minute weekly review
- Starter prompts
- Skill download checklist
- API setup guide
- `scripts/recommend_skills.py`
- Static recommender page
- ✅ [Hermes Trading Research Agent Work Package](https://github.com/tradermonty/hermes-trading-research-agent-work-package) companion link in README (PR #140, merged 2026-05-24)

Definition of done:

- A new user can choose a starting route within 5 minutes
- No-API and FMP / Alpaca paths are clearly separated
- A user can tell which `.skill` files to upload to Claude Web App
- Starter prompts are available for first use

### Phase 5: Learning Loop — ✅ partially complete (2026-05-24)

> **Status:** `trader-memory-core` + `signal-postmortem` + the `trade-memory-loop` and `monthly-performance-review` workflows close the Plan → Trade → Record → Review → Improve loop. Public end-to-end sample operating examples now ship under [`examples/workflows/`](examples/workflows/): the two workflows currently covered (`market-regime-daily` and `trade-memory-loop`) each have both a `sample-run/` (required-only) and a `sample-run-full-path/` (with the optional step exercised, PR #141, merged 2026-05-24). The full-path samples are deterministically reproducible via the real `calculate_exposure.py` / `thesis_store._validate_thesis()` paths. Adding equivalent samples for the remaining workflows (`core-portfolio-weekly`, `swing-opportunity-daily`, `monthly-performance-review`) is follow-up work.

Strengthen the mechanisms for recording trade outcomes and feeding them back into improvement.

Target loop:

```text
Plan -> Trade -> Record -> Review -> Improve -> Adjust Workflow
```

Related skills:

- `trader-memory-core`
- `signal-postmortem`
- `backtest-expert`
- `edge-signal-aggregator`
- `skill-integration-tester`
- `dual-axis-skill-reviewer`

Definition of done:

- At least 1 sample operating example exists for Plan -> Trade -> Record -> Review -> Improve
- Trade journal and postmortem templates are available
- The system can record which skill-derived signal or workflow input worked
- Failure cases can feed into workflow or skillset improvements

## 13. Success Metrics

Project success should not be measured only by returns or hit rate. The key question is whether the process is actually used, improved, and sustained.

Initial observable metrics:

- The author has used at least one of `market-regime-daily`, `core-portfolio-weekly`, or `trade-memory-loop` for 3+ months
- At least 3 workflows are defined in YAML or Markdown with inputs, outputs, decision gates, and record destinations
- At least 80% of major skills are registered in `skills-index.yaml` or `skills-inventory.yaml` with category, use case, required API, difficulty, and timeframe
- Trading Skills Navigator v0 returns reasonable skillset / workflow recommendations for 10 representative user questions under human review
- At least 80% of primary-path skills used by `core-portfolio`, `market-regime`, `swing-opportunity`, and `trade-memory-loop` pass the initial quality gate
- At least 1 public sample operating example tracks Plan -> Trade -> Record -> Review -> Improve
- At least 1 public end-to-end research example (research record opened before testing, data check, backtest, audit, record review) whose artifacts actually connect

Future external metrics:

- Real users provide workflow improvement feedback through GitHub issues, PRs, discussions, X, or similar channels
- A new user can choose a starting route from README or quickstart within 5 minutes
- Both no-API and FMP / Alpaca paths are verified to work

## 14. Design Principles

Future development should follow these principles:

1. **Process over prediction**
   - Prioritize repeatable decision processes over predictions themselves.

2. **Risk first**
   - Review market conditions and risk budget before candidates or signals.

3. **Human judgment stays central**
   - The project supports human judgment; it does not automate trading decisions. Research computations may be automated; the decision to trade and every live order stay with the human.

4. **Recommendations must be explainable**
   - The system should explain why a skill, workflow, or risk setting is suggested.

5. **Compose small skills**
   - Prefer small, focused skills composed together over large all-purpose skills.

6. **Accessible for beginners, extensible for advanced users**
   - Provide simple entry paths for non-GitHub users while keeping room for deep customization.

7. **Record and improve**
   - A trade does not end at execution; it ends when it is recorded, reviewed, and used for improvement.

8. **Maintain a single source of truth**
   - Skill metadata should live in as few canonical places as possible. Catalogs, API matrices, Navigator recommendations, and workflow manifests should be generated from or validated against shared metadata where possible.

9. **Evidence before conviction**
   - A strategy claim needs realistic costs, an out-of-sample or holdout check, and a count of the trials behind it. Rejecting a hypothesis is a successful outcome, not a failure.

## 15. Near-Term Priorities

Near-term work should proceed in this order:

- ✅ **Done (2026-05-09)**: Project vision documents (`PROJECT_VISION.md` / `PROJECT_VISION.ja.md`)
- ✅ **Done (2026-05-09)**: `skills-index.yaml` SSoT + validator (PR #84)
- ✅ **Done (2026-05-09)**: 5 core workflow manifests under `workflows/` (PR #85)
- ✅ **Done (2026-05-09)**: Auto-generated workflow doc pages (PR #86)
- ✅ **Done**: All indexed skills carry `timeframe` / `difficulty` / `inputs` / `outputs`; `--strict-metadata` enforced in CI + the pre-push hook
- ✅ **Done**: Trading Skills Navigator v0 (deterministic recommender + Web App snapshot fallback + manifest-driven setup)
- **Partial**: Major skillsets in YAML — 6 skillsets shipped (`market-regime`, `core-portfolio`, `dividend-income`, `swing-opportunity`, `trade-memory`, `strategy-research`); `advanced-satellite` deferred and tracked in [#715](https://github.com/tradermonty/claude-trading-skills/issues/715)
- ✅ **Done**: `dividend-income` skillset and `earnings-weekly` workflow shipped (the remaining scope of [#216](https://github.com/tradermonty/claude-trading-skills/issues/216))
- **Next**: Short-side roadmap — the `advanced-satellite` skillset and the `risk-off-short-daily` workflow — tracked in [#715](https://github.com/tradermonty/claude-trading-skills/issues/715)
- ✅ **Done (2026-05-24)**: Create "Find Your Workflow" documentation ([EN](docs/en/find-your-workflow.md) / [JA](docs/ja/find-your-workflow.md), PR #142)
- ✅ **Done (2026-05-24)**: Public end-to-end sample operating examples — both `sample-run/` (required-only) and `sample-run-full-path/` (with optional step) under [`examples/workflows/`](examples/workflows/) for `market-regime-daily` and `trade-memory-loop` (PR #141; required-only path shipped earlier in PR #118)
- ✅ **Done (2026-05-24)**: Companion work package — [Hermes Trading Research Agent](https://github.com/tradermonty/hermes-trading-research-agent-work-package) link added to README (PR #140)
- **Next (2026-12)**: Split the entry points into the two pillars in the README and the Trading Skills Navigator
- **Next (2026-12)**: Add a quant research skillset and bring the newer research skills into the research workflow
- **Next (2026-12)**: Publish one small end-to-end research example (research record opened before testing, data check, backtest, audit, record review) whose inputs and outputs actually connect
- **Later**: Add bundle builder or recommender CLI if needed
- **Later**: Explore a web app proof of concept

It is safer to build structured knowledge and a guide first, rather than jumping directly to web apps or bundle ZIPs.

### 2026-07-01 Repository Audit Priorities

A full repository audit on 2026-07-01 mapped the current state against the mission and produced the prioritized backlog below. Each item is tracked as a GitHub issue labeled `roadmap-2026-07`.

The guiding observation: the analysis and screening layers are already strong, while the mission-critical gaps are the "stop taking big losses" capability set (Priority A) and the "growing together" community foundation (Priority B).

**Priority A — mission-critical capability gaps (build first):**

- [#194](https://github.com/tradermonty/claude-trading-skills/issues/194) Account-level drawdown circuit breaker (daily loss limit / losing-streak cooldown / weekly drawdown halt)
- [#195](https://github.com/tradermonty/claude-trading-skills/issues/195) Pre-trade discipline gate (checklist before manual execution)
- [#196](https://github.com/tradermonty/claude-trading-skills/issues/196) Promote learning-loop skills out of beta (`trade-performance-coach`, `stockbee-setup-fluency-trainer`)
- [#197](https://github.com/tradermonty/claude-trading-skills/issues/197) Generalize deliberate practice (VCP / CANSLIM / breakout drills + paper-trading path)

**Priority B — "growing together" community foundation:**

- [#198](https://github.com/tradermonty/claude-trading-skills/issues/198) Community health files (CONTRIBUTING / CODE_OF_CONDUCT / SECURITY)
- [#199](https://github.com/tradermonty/claude-trading-skills/issues/199) Issue and PR templates aligned with welcomed contribution types
- [#201](https://github.com/tradermonty/claude-trading-skills/issues/201) GitHub Discussions with ground rules
- [#203](https://github.com/tradermonty/claude-trading-skills/issues/203) Slim the README for beginners (relocate contributor-only sections)

**Priority C — beginner onboarding:**

- [#200](https://github.com/tradermonty/claude-trading-skills/issues/200) Bilingual glossary
- [#202](https://github.com/tradermonty/claude-trading-skills/issues/202) FAQ page
- [#204](https://github.com/tradermonty/claude-trading-skills/issues/204) "Your First Week" onboarding guide
- [#206](https://github.com/tradermonty/claude-trading-skills/issues/206) Honest minimum-cost statement
- [#208](https://github.com/tradermonty/claude-trading-skills/issues/208) Sample runs for the remaining core workflows
- [#209](https://github.com/tradermonty/claude-trading-skills/issues/209) Output screenshots and visuals

**Priority D — housekeeping and quality debt:**

- [#212](https://github.com/tradermonty/claude-trading-skills/issues/212) Regenerate stale / missing `.skill` packages
- [#205](https://github.com/tradermonty/claude-trading-skills/issues/205) Fix stale counts in `trading-skills-navigator`
- [#207](https://github.com/tradermonty/claude-trading-skills/issues/207) Restart the stalled skill improvement loop
- [#214](https://github.com/tradermonty/claude-trading-skills/issues/214) Improve the 4 lowest-scoring skills

**Priority E — mid-term coverage:**

- [#210](https://github.com/tradermonty/claude-trading-skills/issues/210) Auto-generate the CI test matrix
- [#211](https://github.com/tradermonty/claude-trading-skills/issues/211) Test suites for skills that have none
- [#213](https://github.com/tradermonty/claude-trading-skills/issues/213) Small-account support (PDT rule / fractional shares / friction costs)
- [#215](https://github.com/tradermonty/claude-trading-skills/issues/215) Japan tax skill (NISA / tokutei-kouza / foreign tax credit)
- [#715](https://github.com/tradermonty/claude-trading-skills/issues/715) Short-side roadmap: `advanced-satellite` skillset and `risk-off-short-daily` workflow (split from #216)

## 16. Community and Governance

This project is published under the MIT License. Issues and PRs are welcome, but the project does not handle requests for financial advice, individual buy/sell recommendations, or profit guarantees.

Helpful contributions include:

- Workflow recipe improvements
- Skill metadata and API requirement fixes
- Documentation, starter prompt, and quickstart improvements
- Tests, fixtures, and runbooks
- Practical pitfalls and improvement ideas found through real use

For now, discussion and coordination should happen through GitHub Issues and Pull Requests. Rather than trying to grow a large community quickly, the project prioritizes keeping the tool useful for the author's own practice and accumulating improvements from actual use.

## 17. Long-Term Vision

Long term, this project should become a place where:

- Individual traders can find strategies and workflows that fit them
- Market regime can guide risk exposure
- Trade plans are explicit before execution
- Results are recorded after trades and used for learning
- Systematic ideas are tested, audited, and recorded before any capital is put at risk
- Skills and workflows improve through practice
- Beginners have approachable entry points and advanced users have room to extend

Eventually, users should be able to share workflow recipes, postmortem templates, strategy research notes, and skill improvement proposals so individual traders' practical knowledge can improve the whole project.

The essence of this project is not to hand traders an "answer."

It is to create an environment where traders can strengthen their judgment, manage risk, learn from records, and grow continuously.

**Empower solo traders, growing together.**
