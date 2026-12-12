# Research plan contract

Use `assets/research-plan-template.json` for a requested structured handoff. This
is the local `quant-research-plan/v1` design format. It is not an existing Claude Trading Skills (CTS)
engine contract, has no bundled validator and is not evidence of compatibility.

## Meaning of statuses

- `readiness`: `provisional`, `ready_for_implementation`, or `blocked`. Use
  `blocked` when a critical dependency prevents the requested claim; use
  `provisional` when only routine or labelled assumptions remain.
- `evidence_status`: `design_only`, `exploratory`, `development_oos`,
  `untouched_oos`, `paper_forward`, or `live`.
- Dependency: `available`, `requires_acquisition`, `unavailable`, `proxy`, `unknown`.
- Target compatibility: `compatible`, `adapter_required`, `unsupported`, `not_checked`.
- Recommendation: `advance`, `simplify`, `collect_data`, `park`, `reject_claim`,
  `inconclusive`.

A ready design can still be completely untested. Unknown critical information,
unavailable labels or undeclared evaluation criteria prevent a ready handoff.
Do not change status merely to silence a missing field. Keep results null until
execution produces traceable observations.

## Required content for implementation readiness

| Area | Required meaning |
| --- | --- |
| Question | A specific decision, task type, target population, hypothesis, comparator and allowed changes |
| Data | Observation unit, date ranges, fields, as-of availability, units, provenance, membership, missingness, dependency status |
| Target | Exact formula/event definition, label interval, outcome availability, horizon, benchmark and censoring |
| Clock | Feature cutoff, decision, order/fill eligibility, retraining and rebalance cadence |
| Methods | A baseline, justified selected methods, assumptions, output roles, rejected alternative and escalation condition |
| Validation | Concrete chronological schedule or executable schedule rule; inner tuning; outer evaluation; grouping, interval exclusions, holdout provenance, full transform pipeline |
| Uncertainty | Estimand, resampling/covariance method, dependence unit, lag/block-length choice and sensitivity, limits |
| Search | Known prior trials, an explicit future trial budget and what counts as a trial; handling of incomplete history |
| Evaluation | Primary statistical and economic metrics, cost/fill/cash/risk assumptions, meaningful improvement threshold and advance/stop/inconclusive rules |
| Handoff | Target's current contract, mapping and compatibility, exact remaining implementation or acquisition steps |

Selection dates, window sizes, model hyperparameters and thresholds must be fixed
or governed by a documented training-only rule. Do not leave "use walk-forward"
or "include costs" as the complete implementation specification. If a missing
value is routine, propose it and label the assumption; otherwise mark the gap.

Do not require every possible technique. For an event study there may be no ML
model or tuning stage; mark that explicitly as not applicable. A predeclared
single-hypothesis comparison does not need an invented broad-search correction.

## Human summary

Explain the first experiment and why it answers the user's question. Highlight
only the decisions and blockers needed to review the plan, rather than repeating
every JSON field. Preserve original hypothesis/card IDs when upstream provides
them. Cite primary references for technical claims and code/data provenance for
measurements.
