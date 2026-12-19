# Rejection Taxonomy and Reopening

Every rejection separates why the idea failed. The journal does not rank or infer causes.

| Category | Meaning |
|---|---|
| `invalid_data` | the result is unusable; the trial leaves `valid_scored_trials` |
| `inconclusive` | the evidence is too weak or noisy |
| `no_benefit` | no improvement over the comparator |
| `costs` | the benefit disappears after costs, slippage or turnover |
| `risk` | drawdown, tail risk or exposure is unacceptable |
| `redundancy` | duplicates an existing exposure |
| `operational` | not executable, data unavailable, capacity |
| `legacy_unrecorded` | retrospective import only. Shown as "reason not recorded" and never inferred |

## Rules

- A contemporaneous rejection needs a category other than `legacy_unrecorded`, a non-empty `reason` and at least one `reopen_criteria` entry. The reopen criteria say what would justify revisiting the idea.
- A retrospective import may use `legacy_unrecorded` with `reason: null` and `reopen_criteria: null`. The missing reason stays visible in the views and in the `legacy_unrecorded` query list.
- The reason is exported text elsewhere, so a credential or a user path in it is refused at record time.
- Scope effects:
  - `variant` affects only its targets and never siblings;
  - `hypothesis` affects the hypothesis subtree and appears as a blocker;
  - `family` affects the family and appears as a blocker.
- `reopened` lifts the effect from its `recorded_at`. The rejection and its reason stay in history. A rejection can be reopened once.
- An optional `extra.subcause` label (up to 64 characters) can carry finer causes such as data gap, sparse signal, selection failure, exposure, cost or concentration.

## Sibling safety

A single discarded variant never suppresses its siblings. Only an explicit `family_blocked` event, or a hypothesis or family scope rejection, creates a blocker. `family_blocked` survives until `family_unblocked` names it.
