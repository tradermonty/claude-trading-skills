---
name: scenario-analyzer
description: |
  Builds 18-month scenarios from a news headline: base, bull and bear cases
  with probabilities, 1st/2nd/3rd-order sector impacts, the US-listed companies
  most exposed in each direction, and a second pass that challenges the first.
  Produces general research, not personalized investment advice.
  Example: "Fed raises rates by 50bp — what are the 18-month scenarios?"
  Triggers: headline scenario analysis, 18-month outlook, sector impact of
  a news event, medium-to-long-term market scenarios
---

# Scenario Analyzer

## Overview

This skill analyzes the medium-to-long-term (18-month) market scenarios that
start from a news headline. It runs two passes in sequence: a primary scenario
analysis, then a critical review pass that challenges the first from the standpoint
of a skeptical second analyst. Both passes run in the same conversation, so the
review is a structured self-critique, not an independent opinion; the checklists in
Pass B are there to make it do real work. The final report integrates both.

The output is general research. It lays out scenarios, probabilities with their
rationale, sector impacts, the companies most exposed, risks and what to
monitor. It never states a buy, sell or hold view, a target price, a position
size or an allocation.

## When to Use This Skill

Use this skill when:

- You want to analyze the medium-to-long-term market impact of a news headline
- You want to construct multiple 18-month scenarios
- You want sector and company exposure organized into 1st/2nd/3rd-order effects
- You need an analysis that is challenged by a critical review pass

**Examples:**
- "Fed raises interest rates by 50bp, signals more hikes ahead" — build the 18-month scenarios
- "China announces new tariffs on US semiconductors" — which sectors are most exposed?
- "OPEC+ agrees to cut oil production by 2 million barrels per day" — scenario analysis

## Prerequisites

- **API Keys**: None (uses Claude's web search and web fetch only)
- **MCP Servers**: None
- If web search is unavailable, say so. Ask the user to paste the relevant articles, or
  mark the news section as unavailable and base the analysis on the references. Never
  invent sources, dates or figures.
- The same rule applies to past analogous events: cite a source for any figure, such
  as a past price move, or describe the precedent qualitatively.

## Architecture

    ┌─────────────────────────────────────────────────────────────────────┐
    │                    Skill workflow                                    │
    │                                                                      │
    │  Phase 1: Preparation                                                │
    │  ├─ Headline parsing                                                 │
    │  ├─ Event type classification                                        │
    │  └─ Reference loading                                                │
    │                                                                      │
    │  Phase 2: Two analysis passes                                        │
    │  ├─ Pass A: primary scenario analysis                                │
    │  └─ Pass B: critical review that challenges Pass A                   │
    │                                                                      │
    │  Phase 3: Integration & report                                       │
    └─────────────────────────────────────────────────────────────────────┘

## Workflow

### Phase 1: Preparation

#### Step 1.1: Headline Parsing

Parse the headline provided by the user.

1. **Headline check**
   - Confirm a headline was provided
   - If not provided, ask the user for input

2. **Keyword extraction**
   - Key entities (company names, country names, institution names)
   - Numeric data (rates, prices, quantities)
   - Actions (raise, cut, announce, agree, etc.)

#### Step 1.2: Event Type Classification

Classify the headline into one of the following categories:

| Category | Examples |
|----------|----------|
| Monetary Policy | FOMC, ECB, BOJ, rate hike, rate cut, QE/QT |
| Geopolitics | War, sanctions, tariffs, trade friction |
| Regulation & Policy | Environmental regulation, financial regulation, antitrust |
| Technology | AI, EV, renewables, semiconductors |
| Commodities | Crude oil, gold, copper, agricultural products |
| Corporate & M&A | Acquisitions, bankruptcies, earnings, industry restructuring |

#### Step 1.3: Reference Loading

Based on the event type, load the relevant references:

- Read references/headline_event_patterns.md
- Read references/sector_sensitivity_matrix.md
- Read references/scenario_playbooks.md

**Reference contents:**
- `headline_event_patterns.md`: Historical event patterns and market reactions
- `sector_sensitivity_matrix.md`: Event × sector impact-magnitude matrix
- `scenario_playbooks.md`: Scenario-construction templates and best practices

---

### Phase 2: Two Analysis Passes

Run the passes in order. Finish Pass A completely before starting Pass B, and
in Pass B take the stance of a separate reviewer: do not defend Pass A.

#### Pass A: Primary Scenario Analysis

Work as a medium-to-long-term market analyst.

1. **Collect news.** Use web search to collect related news from the past 2 weeks:
   the headline event itself, policy and official statements, expert and analyst
   commentary, and sector-specific news. Prefer Tier 1 sources (The Wall Street
   Journal, Financial Times, Bloomberg, Reuters). Record the headline, source and date,
   key figures, and the initial market reaction if any. Check that enough news was
   collected before moving on.
2. **Build 3 scenarios** — Base/Bull/Bear, with probabilities that sum to 100%. Use the
   templates in `references/scenario_playbooks.md`. For each scenario give:
   - **Summary**: 1-2 sentences
   - **Assumptions**: the premises under which it holds
   - **Timeline**: 0-6 months, 6-12 months, 12-18 months
   - **Impact on economic indicators**: GDP, inflation, interest rates
   - **Rationale for the probability**, and the catalysts or signals that would make
     it more or less likely
3. **Analyze impacts in 3 levels**, stating the magnitude and not only the direction:
   - 1st-order (direct): the sectors the headline directly affects and that react first
   - 2nd-order (value chain / related industries): supply chains, customers, competitors,
     with the transmission path from the 1st-order impact
   - 3rd-order (macro / regulation / technology): broader structural change and its
     long-term implication
4. **Identify company exposure.** List 3-5 US-listed companies (ADRs included) with the
   clearest positive exposure and 3-5 with the clearest negative exposure. For each give
   the mechanism of the exposure and how the company fared during past analogous
   events, when such a precedent exists. For negative exposure, note vulnerabilities
   that amplify it, such as high debt or thin margins.
5. **Stay objective.** Base every judgment on data and state the rationale. Write
   everything in English.

**Pass A output:**
- List of related news articles
- Details of the 3 scenarios (Base/Bull/Bear)
- Sector impact analysis (1st/2nd/3rd-order)
- Company exposure lists (positive and negative), with the mechanism and past analogue
  for each

#### Pass B: Critical Review

Work as a second analyst whose job is to find what Pass A got wrong. Go through every
angle below; do not skip one because Pass A looks reasonable.

1. **Blind spots.** Are all affected sectors covered? Check spillover beyond the US
   (Europe, Asia, emerging markets), other asset classes (bonds, commodities, FX),
   regulatory risk and tail risk. Typical misses: the upstream and downstream supply
   chain, indirect effects on competitors, FX effects on earnings, the labor market and
   consumer behavior. Name any company whose exposure Pass A missed.
2. **Scenario probabilities.** Do they sum to 100%? Is the Base Case weight justified
   (typically 50-65% absent special circumstances)? Watch for status-quo bias (too much
   on the Base Case), an under-weighted Bear Case, and a lazily symmetric Bull/Bear split.
3. **Logic of the impact chain.** Is the transmission from 1st to 2nd to 3rd order clear?
   Are immediate and delayed effects separated, and feedback loops considered? Flag
   causation confused with correlation, skipped intermediate steps, and impacts stated
   without a magnitude.
4. **Bias.** Optimism bias (risks downplayed, the worst case excluded), pessimism bias
   (recovery and adaptation downplayed, positive catalysts ignored) and confirmation
   bias (only interpretations that fit the headline, opposing data ignored).
5. **Alternative scenarios.** Consider a policy response (government or central bank
   intervention), a technology shift, an unexpected geopolitical change and a black
   swan. For each that matters, give a probability, catalysts and impact.
6. **Timeline realism.** Can the assumed changes happen within 18 months? Are the phase
   boundaries right? Is the pace consistent with historical precedent? Are delays such
   as regulatory approval or capex lead times considered?

Give constructive and specific feedback in English. Disagree where the evidence
supports it; do not simply restate Pass A.

**Pass B output:**
- Overall assessment, including what Pass A did well
- Blind spots, with any additional exposed companies
- Probability revisions written as old% → new% with the reason
- Logic gaps in the impact chain
- Bias found
- Alternative scenarios
- Timeline: proposed revisions to the phases or the pace
- The points the final report must change, in priority order, and areas that need
  further research

---

### Phase 3: Integration & Report

#### Step 3.1: Integrate the Passes

Integrate both passes into the final assessment.

**Integration points:**
1. Fill in the blind spots raised in the review
2. Adjust the probability allocation if the review justifies it, and say why
3. Note where the review changed the picture and where it did not
4. State what to monitor and which signals would move the outlook toward the bull or
   the bear scenario

#### Step 3.2: Write the Report

Write the final report in the following format.

Template begins on the next line and ends at the line "End of template".

# Headline Scenario Analysis Report

**Analyzed at**: YYYY-MM-DD HH:MM
**Target headline**: [the input headline]
**Event type**: [classification category]

---

## 1. Related News Articles
[news list from Pass A, with source and date]

## 2. Scenario Overview (through 18 months out)

### Base Case (XX% probability)
[summary, assumptions, 0-6 / 6-12 / 12-18-month timeline, impact on GDP, inflation
and rates, rationale for the probability]

### Bull Case (XX% probability)
[same fields]

### Bear Case (XX% probability)
[same fields]

## 3. Sector / Industry Impact

### 1st-Order Impact (direct)
| Sector | Impact (direction and magnitude) | Reason |

### 2nd-Order Impact (value chain / related industries)
| Sector | Impact | Transmission path |

### 3rd-Order Impact (macro / regulation / technology)
| Area | Impact | Long-term implication |

## 4. Companies with Positive Exposure (3-5 tickers)
| Ticker | Company | Exposure mechanism | Scenario it depends on | Past analogous events |

## 5. Companies with Negative Exposure (3-5 tickers)
| Ticker | Company | Exposure mechanism | Scenario it depends on | Past analogous events |

## 6. Critical Review
[Pass B output]

## 7. Synthesis

### What Changed After the Review
[adjustments made in response to Pass B]

### Key Risks
[list of key risks]

### What to Monitor
[indicators and events, and the signals that would favor the bull or the bear case]

---
**Generated by**: scenario-analyzer skill. This report is AI-generated general research,
not personalized investment advice. The companies listed show exposure to the event;
they are not recommendations.

End of template

#### Step 3.3: Deliver the Report

1. Present the report in the conversation
2. If the user works in a project folder and asks for a file, save it as
   `reports/scenario_analysis_<topic>_YYYYMMDD.md` (create `reports/` if needed)
3. Do not save into the project root

---

## Output

**Output contents:**
- List of related news articles
- 3 scenarios — Base/Bull/Bear (with probability allocation)
- Sector impact analysis (1st/2nd/3rd-order)
- Companies with positive and negative exposure, with mechanisms
- Critical review pass
- Synthesis: changes after review, key risks and what to monitor

## Resources

### References
- `references/headline_event_patterns.md` - Event patterns and market reactions
- `references/sector_sensitivity_matrix.md` - Sector sensitivity matrix
- `references/scenario_playbooks.md` - Scenario-construction templates

---

## Important Notes

### Language
- All analysis and output are in **English**
- Stock tickers remain in their standard (English) symbols

### Target Market
- Company exposure lists cover **US-listed equities only**
- ADRs included

### Time Horizon
- Scenarios target **18 months**
- Described in 3 phases: 0-6 months / 6-12 months / 12-18 months

### Probability Allocation
- Base + Bull + Bear = **100%**
- Each scenario's probability is described with its rationale

### Critical Review
- **Mandatory** (always run Pass B, through every angle)
- Review results are reflected in the synthesis

### Research, Not Advice
- Exposure lists describe how a company is affected by the event; they are not
  picks, rankings or recommendations
- Do not give a buy, sell or hold view, a target price, a position size or an allocation

---

## Quality Checklist

Confirm the following before finalizing the report:

- [ ] Is the headline parsed correctly?
- [ ] Is the event type classification appropriate?
- [ ] Do the 3 scenario probabilities sum to 100%?
- [ ] Are the 1st/2nd/3rd-order impacts logically connected?
- [ ] Was enough news collected, with sources, and nothing invented?
- [ ] Does every past-analogue figure have a source?
- [ ] Is each company exposure backed by a concrete mechanism?
- [ ] Is the Pass B review included, and does it challenge Pass A?
- [ ] Does the synthesis say what changed after the review?
- [ ] Does the report avoid buy/sell/hold views, target prices, sizes and allocations?

## Edition notice

This edition is for general research only. Present every output as AI-generated general research, not as personalized investment advice. Never give a personalized buy, sell or hold recommendation, a target price, a position size or an allocation. When the user asks whether to buy or invest, lay out the considerations, the main risks and what to monitor, and suggest that they consult a qualified professional.
