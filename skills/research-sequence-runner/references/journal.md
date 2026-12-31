# Journal contract and recovery

## Prepare one research lineage

Use the existing local `strategy-research-journal` directory for this family. Keep it on a disk that supports file locking. The fictional example creates a new journal for demonstration only. Never create a blank journal to recover from a blocked procedure.

Before planning, use the journal's own `init`, `append` and `import` commands as appropriate. Check these records against [the journal event schema](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-research-journal/references/event-schema.md).

| Record | Required agreement |
|---|---|
| Family and hypothesis | The declared IDs resolve to the same active family and active hypothesis. Keep aliases, parent links, pivots and earlier views. |
| History scope | Declare coverage honestly. Holdout access must be complete across the connected lineage. Incomplete trial counts stay lower bounds. |
| Holdout | Use role `holdout` and exactly the final start and end. The holdout belongs to this family and, if specified, this hypothesis. A declared data fingerprint must match `final_data_sha256`. |
| Revision | Record the hypothesis, mechanism and falsifier. Include `search.trial_definition`, `evaluation_protocol.holdout_id`, the comparator and the objective `total_return` with direction `higher_is_better`. |
| Budget | If the journal declares a family trial budget, reserve room for the sequence run cap on top of already observed scored trials. Several folds can represent a single aggregate journal trial, so the reservation is conservative. Reconcile any unrecorded attempts separately. |

Register binds a unique execution ID to the sequence plan and declarations. A new independent study needs a new execution ID, new evaluation IDs and an open revision. An interrupted study uses the original work directory. A changed plan cannot reuse the same execution ID.

## Which events are recorded?

- Explore and validate import the sibling skills' own records with `retrospective_import`. The adapter accepts only development and validation trials, their runs and diagnostic views in the declared periods. Identical parameter labels across different studies retain their rule, period, dataset or seed variation. A retrospective import can reduce effective trial-history completeness to partial. This remains visible to the auditor.
- The validation receipt binds the ranked survivors to their scored run IDs. Selection records the highest-ranked eligible candidate. A separate trial for the final period is registered before the revision is frozen. Neither an alternative candidate nor a changed winner can take its place.
- Release rechecks the journal's lineage-wide freshness, including earlier names, connected hypotheses and historical corrections. Only a fresh period can proceed. A correction or retraction to the selected validation trial or run, selection, final trial or freeze blocks release. The journal writer verifies that the checked prefix is still current under its exclusive lock. It appends and syncs a `holdout_viewed` event before the runner issues the final request.
- A completed final run, failed attempt or invalid result is bound to the reserved trial. An interrupted acknowledgement can replay its exact event ID and original occurrence time. Conflicting content stops the sequence. A view remains spent even after a retraction. When access is uncertain, reconcile the existing request and journal before taking any action. Never release the period again.

A journal can track only accesses the researcher records. Record any separate manual inspection or repeated external read through the journal immediately.

## A6 selection evidence

The ledger describes the evidence available at selection and release. If the sequence's final result is the only event after release, the exporter reads the exact verified log prefix ending at the view. A timestamp alone can conflate a view and a result written in the same second. The final trial appears as planned and unscored at that prefix. The full journal keeps the separate final score, and the auditor receives final series through the final result. This prevents the legitimate terminal score from counting as an earlier use of the same period.

With any intervening or later journal event, the exporter uses the full verified history and preserves the journal's conservative overlap findings. A second access remains visible. The audit receipt records the journal fingerprint immediately before export. Any later change, including one before a recovered audit checkpoint, sets `journal_advanced` and suppresses human review until reconciled. An ineligible export leaves A6 missing. No estimate of independent trials, synthetic Sharpe or positive disposition is supplied by the sequence.
