# Integration boundaries

Repository snapshot checked: **2026-12-12**. This note summarizes the linked
`SKILL.md` files, not a code audit or a promise of current compatibility. Read the
installed target's current instructions and relevant input contract before invoking
it. Prefer the locally installed `skills/<name>/SKILL.md`; the links show the
snapshot source. If the user's target name is ambiguous, list each candidate
with its own status. Preserve the user's hypothesis, constraints, provenance and prior trial history.

## Roles and reuse

| Target | Existing responsibility | Handoff boundary |
| --- | --- | --- |
| [trade-hypothesis-ideator](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-hypothesis-ideator/SKILL.md) | Evidence-led hypothesis selection and goal-based strategy design; the checked Claude Trading Skills (CTS) version incorporates recipe and component catalogs. | Consume the chosen hypothesis or blueprint. Add an analysis plan without silently changing trading rules or repeating hypothesis selection. |
| [edge-strategy-designer](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/edge-strategy-designer/SKILL.md) | Converts concepts into trading-rule drafts and optional exportable tickets. | Attach method choices, controls and a validation plan. Strategy draft generation remains with the designer. |
| [edge-candidate-agent](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/edge-candidate-agent/SKILL.md) | Research-ticket generation, candidate export and interface checks. | Check the export restriction below. A statistical or ML plan is not automatically an exportable strategy. |
| [edge-pipeline-orchestrator](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/edge-pipeline-orchestrator/SKILL.md) | Coordinates hints, concepts, drafts, review, revision and export. | A proposed method-selection stage needs an explicit adapter. Its existing review verdicts and exported artifacts are not measured backtest results. |
| [backtest-expert](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/backtest-expert/SKILL.md) | Trading-rule specificity, execution friction, sensitivity, chronological validation and robustness review. | Supply the selected estimand, split design, comparison rules and measured evidence. Reuse its execution and robustness review; do not replace statistical uncertainty with a quality score. |
| [residual-edge-analyzer](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/residual-edge-analyzer/SKILL.md) | Returns-based baseline attribution using OLS, HAC inference, rolling stability and alternate baselines. | Reuse this specialist when asking whether realized strategy returns add value beyond declared exposures. Do not duplicate its analyzer or use it for feature-level attribution. |

The checked `backtest-expert` includes numerical gates and sample-size heuristics.
Treat these as that tool's operating rules, not statistical guarantees. Report a
conflict with the research design explicitly; do not alter declarations to bypass
a gate. Observation dependence, effect size and uncertainty still determine what
the evidence supports.

## Generic research handoff

Use `research_plan` and a validation contract as **descriptive handoff concepts**.
They are not an established CTS interoperability schema. A proposed JSON or YAML
representation must declare its own version and required fields; never claim that
an existing exporter accepts it without verification.

Carry the research question, estimand and label interval, observation unit, feature
availability times, data provenance, baselines, selected and rejected methods,
chronological split boundaries, overlap handling, fitting boundaries, tuning/trial
budget, cost assumptions, metrics, rejection criteria and unresolved dependencies.
Keep unmeasured results null and link measured results to data/code provenance.

Record one status **per target and per artifact**:

- `compatible`: the current input contract and required capabilities were checked
  and the actual artifact meets them; this does not certify scientific validity.
- `adapter_required`: a meaningful mapping exists, but an explicit conversion or
  integration step has not been implemented or verified.
- `unsupported`: the target cannot represent an essential part of the design.
- `not_checked`: current contracts or capabilities have not been inspected.

## Candidate export restriction

In the checked snapshot, `edge-candidate-agent` interface `edge-finder-candidate/v1` permits only
`pivot_breakout` with `vcp_detection`, or `gap_up_continuation` with
`gap_up_detection`. It requires `validation.method: full_sample` and an omitted or
null `validation.oos_ratio`. **Re-read the current contract before every new
integration decision:** these restrictions are a snapshot, not permanent rules.

Do not force ML ranking, meta-labels or unsupported event models into those families.
Keep an unsupported design research-only or identify a separate engine and adapter.
Retain the independent chronological validation plan: `full_sample` is not evidence
of out-of-sample validation. Exported, schema-valid and review-passed each describe
different checks; none means measured or profitable.

## Returns-based attribution handoff

For `residual-edge-analyzer`, provide actual aligned dated strategy and baseline
returns, with compatible frequency and gross/net basis, plus its current config.
Declare baseline selection, in-sample/OOS/live scope and universe provenance as its
contract requires. Summary CAGR, Sharpe or win rate cannot substitute for returns.
Choose the primary and sensitivity baselines before inspecting preferred outcomes.
Feature importance and model explanations require their own analysis; residual
return attribution does not establish feature causality or authorize trading.
