# Report Template

Step 4 report structure used by `SKILL.md`.

Use the supplied `evaluation_coverage` block for the headline and reason counts.
For `partial` or `not_evaluable`, state that screening is incomplete. A retained
row with `evaluation_unavailable` may use fallback scores and is not fully
evaluated. If coverage is incomplete and the result count is zero, say **undetermined**
rather than "no opportunities". A legacy zero exit does not establish complete
evaluation, and a no-report run supplies console diagnostics, not a new JSON
artifact.

If the block is absent, replace the evaluated headline below with
`**Total Results:** [N] stocks · **Evaluation coverage:** not reported / unknown`.
Omit unavailable reason counts and do not invent a denominator or verdict from
the number of rows. Copy per-row gaps when supplied; an absent gap mapping does
not independently verify the inputs. Omit conditional notes that do not apply.

```markdown
# Value Dividend Stock Screening Report

**Generated:** [Timestamp]
**Screening Criteria:**
- Dividend Yield: >= 3.5%
- P/E Ratio: <= 20
- P/B Ratio: <= 2
- Dividend Growth (3Y CAGR): >= 5%
- Revenue Trend: Positive over 3 years
- EPS Trend: Positive over 3 years

**Total Results:** [N] stocks · **Evaluated:** [E] / [U] symbols ([verdict])
**Not evaluated:** [reason: count; omit when there are no unavailable members]

[For incomplete coverage: Screening is incomplete. The ranking describes the
returned rows; rows with input gaps keep fallback scores and were not fully evaluated.]
[For zero results with incomplete coverage: **Result: undetermined.** Required
evidence was unavailable; this does not establish that no opportunities exist.]

---

## Top 20 Stocks Ranked by Composite Score

| Rank | Symbol | Company | Yield | P/E | Div Growth | Score |
|------|--------|---------|-------|-----|------------|-------|
| 1 | [TICKER] | [Name] | [%] | [X.X] | [%] | [XX.X] |
| ... |

---

## Detailed Analysis

### 1. [SYMBOL] - [Company Name] (Score: XX.X)

**Sector:** [Sector Name]
**Market Cap:** $[X.XX]B
**Current Price:** $[XX.XX]

**Input gaps:** [component: reason from evaluation_unavailable; none reported if empty]
[When gaps are present: Scores/ranking are retained, but this row was not fully evaluated.]

**Valuation Metrics:**
- Dividend Yield: [X.X]%
- P/E Ratio: [XX.X]
- P/B Ratio: [X.X]

**Growth Profile (3-Year):**
- Dividend CAGR: [X.X]% [✓ Consistent / ⚠ One cut]
- Revenue CAGR: [X.X]%
- EPS CAGR: [X.X]%

**Dividend Sustainability:**
- Payout Ratio: [XX]%
- FCF Payout Ratio: [XX]%
- FCF Observed: [amount or unavailable] ([POSITIVE / ZERO / NEGATIVE / MISSING_DATA])
- FCF Coverage: [COVERED / AT_LIMIT / INSUFFICIENT_FCF / ZERO_FCF / NEGATIVE_FCF / MISSING_DATA / NO_DIVIDEND]
- Decision Basis: [EARNINGS_AND_FCF / FFO]
- Status: [✓ Sustainable / ⚠ Not confirmed]; Bonus: [0 / 10] points
- Explanation: [sustainability_note]

**Financial Health:**
- Debt-to-Equity: [X.XX]
- Current Ratio: [X.XX]
- Status: [✓ Healthy / ⚠ Caution]

**Quality Metrics:**
- ROE: [XX]%
- Net Profit Margin: [XX]%
- Quality Score: [XX]/100

**Investment Considerations:**
- [Key strength 1]
- [Key strength 2]
- [Risk factor or consideration]

---

[Repeat for other top stocks]

---

## Portfolio Construction Guidance

**Diversification Recommendations:**
- Sector breakdown of top 20 results
- Suggested allocation strategy
- Concentration risk warnings

**Monitoring Recommendations:**
- Key metrics to track quarterly
- Warning signs for each position
- Rebalancing triggers

**Risk Considerations:**
- Market cap concentration
- Sector biases in results
- Economic sensitivity warnings
```
