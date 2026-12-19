---
name: edge-strategy-reviewer
description: >
  Critically review strategy drafts from edge-strategy-designer for edge
  plausibility, overfitting risk, sample size adequacy, and execution realism.
  Use when strategy_drafts/*.yaml exists and needs quality gate before pipeline
  export. Outputs PASS/REVISE/REJECT verdicts with confidence scores.
---

# Edge Strategy Reviewer

Deterministic quality gate for strategy drafts produced by `edge-strategy-designer`.

## When to Use

- After `edge-strategy-designer` generates `strategy_drafts/*.yaml`
- Before exporting drafts to `edge-candidate-agent` via the pipeline
- When manually validating a draft strategy for edge plausibility

## Prerequisites

- Strategy draft YAML files (output of `edge-strategy-designer`)
- Python 3.10+ with PyYAML

## Workflow

Before interpreting C2, ask **“How many distinct variants of this strategy did you test in total, including the ones you rejected?”** Report the count in your reply. Use zero only if no variant was tested, “at least N, total unknown” for partial records and “unknown” for missing history. Even one simple draft can be the best of many by chance. Discuss that risk separately from the script's score and verdict.

1. Load draft YAML files from `--drafts-dir` or a single `--draft` file
2. Evaluate each draft against 8 criteria (C1-C8) with weighted scoring
3. Compute confidence score (weighted average of all criteria)
4. Determine verdict: PASS / REVISE / REJECT
5. Assess export eligibility (PASS + export_ready_v1 + exportable family)
6. Write review output (YAML or JSON) and optional markdown summary

## Review Criteria

| # | Criterion | Weight | Key Checks |
|---|-----------|--------|------------|
| C1 | Edge Plausibility | 20 | Thesis quality, domain terms, mechanism keywords (continuous 50-95) |
| C2 | Overfitting Risk | 20 | 5-tier filter count scoring (90/80/60/40/10), precise threshold penalty |
| C3 | Sample Adequacy | 15 | Continuous scoring from estimated annual opportunities (10-95) |
| C4 | Regime Dependency | 10 | Cross-regime validation |
| C5 | Exit Calibration | 10 | Stop-loss, reward-to-risk |
| C6 | Risk Concentration | 10 | Position sizing limits |
| C7 | Execution Realism | 10 | Volume filter, export consistency |
| C8 | Invalidation Quality | 5 | Signal count and specificity |

## Verdict Logic

- C1 or C2 severity=fail → immediate REJECT
- confidence >= 70, no fail findings → PASS
- confidence < 35 → REJECT
- Otherwise → REVISE (with revision instructions)

## Running the Script

```bash
# Review all drafts in a directory
python3 skills/edge-strategy-reviewer/scripts/review_strategy_drafts.py \
  --drafts-dir reports/edge_strategy_drafts/ \
  --output-dir reports/

# Single draft review
python3 skills/edge-strategy-reviewer/scripts/review_strategy_drafts.py \
  --draft reports/edge_strategy_drafts/draft_xxx.yaml \
  --output-dir reports/

# JSON output with markdown summary
python3 skills/edge-strategy-reviewer/scripts/review_strategy_drafts.py \
  --drafts-dir reports/edge_strategy_drafts/ \
  --output-dir reports/ \
  --format json \
  --markdown-summary

# Strict export mode: export-eligible drafts with any warn → REVISE
python3 skills/edge-strategy-reviewer/scripts/review_strategy_drafts.py \
  --drafts-dir reports/edge_strategy_drafts/ \
  --output-dir reports/ \
  --strict-export

# Bias checklist (issue #297): mandatory strategy-research bias gate.
# Uses the bundled checklist unless a custom YAML path is supplied.
# A draft leaving any required item unaddressed is downgraded PASS → REVISE
# and loses export eligibility.
python3 skills/edge-strategy-reviewer/scripts/review_strategy_drafts.py \
  --drafts-dir reports/edge_strategy_drafts/ \
  --output-dir reports/ \
  --bias-checklist
```

## Output Format

Primary output: `review.yaml` (or `review.json`)

```yaml
generated_at_utc: "2026-02-28T12:00:00+00:00"
source:
  drafts_dir: "/path/to/strategy_drafts"
  draft_count: 4
summary:
  total: 4
  PASS: 1
  REVISE: 2
  REJECT: 1
  export_eligible: 1
reviews:
  - draft_id: "draft_xxx_core"
    verdict: "PASS"
    confidence_score: 80
    export_eligible: true
    findings: [...]
    revision_instructions: []
```

## Resources

- `references/review_criteria.md` — Detailed scoring rubric for C1-C8
- `references/overfitting_checklist.md` — Overfitting detection heuristics

## Measured opportunity and edge

PASS and export eligibility describe design quality only. C3 estimates opportunity
from filter structure. A 1% and a 50% decline can receive identical estimates.
Without evidence, empirical readiness is unknown and the legacy output is unchanged.

For a single draft, add `--evidence events.json --markdown-summary` to the
`--draft` command above. Replace the placeholder with the lowercase digest from
`shasum -a 256 draft.yaml` on the exact file used to collect the observations.

```json
{
  "draft_sha256": "<digest>",
  "expected_events": 1,
  "observations": [
    {"security_id": "FIC1", "date": "2020-01-02", "gross_excess_bps": 12,
     "factor_adjusted_bps": 7, "cost_bps": 3}
  ]
}
```

Supply all signals for one fixed horizon, control and factor model. Count eligible
security-days before dropping missing outcomes in `expected_events`. Use stable
ASCII IDs (letters, digits, dot, colon, underscore or hyphen) and past or current
session dates. A date later than today's US/Eastern date counts as future (fixed UTC-4 when
no timezone database is installed). Include
a current-session event only after its outcome is final. IDs are trimmed and case-insensitive. Identical repeats count once.
Use only the fields shown above. The file digest applies to every row.
Unknown fields, conflicting repeats, future dates and hash mismatches fail the
command. Consume reports only after exit code zero. The caller must verify the
universe, dates, outcome availability and factor model upstream.

Report gross excess over the control and the residual after factor adjustment,
both before costs. Supply nonnegative round-trip costs in the same basis points.
Use JSON numbers up to nine decimal places and magnitude 1 billion, or null
for unknown measurements.

Read `reviews[0].empirical_review` separately from the design verdict. Coverage
is complete unique events divided by expected events (undefined for zero).
These provisional screening thresholds require full coverage, at least 30
events on at least 10 dates and at most 25% of events per date or security.
The first failed check explains the decision. Event-weighted mean gross excess,
adjusted excess and adjusted excess less costs must each be positive. The
median per-event net excess must also be positive (`outlier_driven`
otherwise). This stops a few large events from lifting a panel whose typical
event loses; it does not prove the mean is free of outliers. The report shows the first date, last date and
date span for judging temporal clustering. Only a
final design PASS can then reach `ready_for_backtest`. This qualifies a draft
for further research and makes no claim of statistical significance or live viability.
