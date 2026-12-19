# Example: `monthly-performance-review`

Two deterministic teaching runs for
[`monthly-performance-review`](../../../workflows/monthly-performance-review.yaml)
using three closed fictional trades from May 2026.

> **Illustrative only — not investment advice.** `EXMPL`, `DEMOX`, and `FICTA`
> are invented symbols. Returns, notes, backtest samples, and review findings
> are hand-authored fixtures and make no claim about a real strategy.

| Variant | Optional review layers | Result |
|---|---|---|
| [`sample-run/`](sample-run/) | skipped | 3 trades, 2 wins, 1 loss, `$300` fictional realized P&L; two evidence-linked operating rules |
| [`sample-run-full-path/`](sample-run-full-path/) | coaching + backtest + skill review | Same aggregate plus an `INCONCLUSIVE` hypothesis check and one repo-side backlog item |

The required-only sample contains only artifacts marked `required: true`. The
full path contains all ten workflow artifacts, including the optional
`skill_improvement_backlog` emitted at the required final step.

Trade-side operating rules and repo-side skill improvements remain separate.
Every decision and backlog entry points to an upstream evidence ID so tests can
detect invented or dangling rationales.

## Coach decision handoff (offline replay)

The full replay passes all three step-3 coach artifacts to step 6. The final
human approval preserves the exact `coach_rule_decision` (source review ID,
action, accepted/modified text, and human notes) in the decision log and the
next-month rules artifact. The log records hashes of all three coach inputs.
`accept_rules` may select only original coach proposals; rewritten text uses
`modify_rules`. `defer` and `journal_only` carry no accepted rules. Duplicate
rule text, stale review IDs, and incomplete coach artifact groups fail validation.
When coaching is skipped, the coach decision and its source hashes are null.

The replay decision fixtures are fictional human inputs. Final `human_approved`
ratifies that recorded coach decision and the separate postmortem-driven
`trade_rule_changes`; these suggestions are not automatically active rules.
Both final artifacts report `rule_activation: not_performed`. Activation is an
explicit follow-up: `skills/pre-trade-discipline-gate/scripts/manage_approved_rules.py
activate` reads either artifact shape (the replay shape `06_rule_changes_for_next_month.yaml`
with `coach_rule_decision`, or the sample shape with `rules[]`) and writes a local
approved-rule ledger with effective and review dates, expiry, supersession, and an
append-only history. Pass `--effective-date` and `--confirm-activation`; the replay shape
also needs `--review-after`, the sample shape needs `--source-review-id`, and
`--include-trade-rule-changes` opts in to the postmortem-driven `trade_rule_changes`
(the only path when the coach step was skipped). `check_pre_trade_discipline.py
--approved-rules-ledger` then requires an acknowledgement for each applied rule. Adherence feedback is a manual input of step 6, not a replayed step: after a month ends,
`skills/pre-trade-discipline-gate/scripts/review_rule_adherence.py --month <month>` counts the
gate acknowledgements of each approved rule from the gate journal into a local report, and the
human reads it at step 6. The replay does not consume or validate that report, and it never
changes the ledger.
Neither a successful replay nor its final approval places trades or writes broker state.

## Optional experiment evidence at the next monthly review

In this fictional follow-up, the trader activated the
[May sample's written confirmation rule](sample-run-full-path/06_rule_changes_for_next_month.yaml)
for June. The [two-week experiment](../../../skills/pre-trade-discipline-gate/references/rule_experiment.md)
covered entry reviews without written confirmation. The trader passed on June 2
and entered on June 3. Each decision took place at the open.

On July 4 the trader ran `review_rule_experiment.py review` and brought the local
`summary.json` to step 6. The window had ended. The rule ID and review date
matched the approved ledger. With only two applicable decisions, the trader
kept the rule pending more observations and copied the following note into the
monthly decision log. The note illustrates a human entry outside the replay.

<!-- experiment-note -->
```yaml
prior_rule_experiment:
  rule_id: rule_e0c00af1796c
  rule_review_after: "2026-06-30"
  start_date: "2026-06-01"
  end_date: "2026-06-14"
  counts:
    recorded: 2
    applicable: 2
    followed: 1
    followed_passes: 1
    exceptions: 1
    not_applicable: 0
    unassessed: 0
  rate_suppressed_reason: small_sample
decision: keep
```
