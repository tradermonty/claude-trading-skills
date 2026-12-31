# Daily rule grammar and search v1

Both arms see the same frozen list of rules. A rule requires every named comparison to be true at the scheduled decision. Its only other choice is the number of sessions to hold. All feature parameters and thresholds come from the pinned signal catalog. Changing a lookback or threshold requires a separately compiled comparison.

## Finite rule count

For `C` permitted conditions, `H` distinct holding periods and a condition limit `K` from one to three, the nominal count is

```text
H × sum(combinations(C, k) for k = 1 … K)
```

A nominal count above 50,000 stops planning. The plan records the **actual** size after pruning. For three independent predicates A, B and C and horizons of one and two sessions, the fourteen rules are the singles, three pairs and one triple, each with both horizons.

Each configured signal name must point to the exact `rule_id` from strategy-signal-library. Duplicate or equivalent names for a comparison are errors. For a fixed horizon, order the comparisons by their pinned IDs and hash a canonical JSON object containing `and` (that ordered ID list) and `holding_sessions`. This identifies the rule independently of local labels, search arm, seed and prices. The saved condition names are sorted for lookup.

The planner checks the order relations among feature parameter IDs and literal thresholds. It tracks strict and inclusive inequalities, equality and exclusions, including transitive constraints. Crossings impose a second set of constraints on the previous decision. At both decisions, known RSI values must fall in [0, 100], volatility and volume ratios must be nonnegative, and a simple return cannot be below −1. Prices, simple price averages and channel levels are positive. A Donchian prior low cannot exceed a prior high when the windows share at least one session. Disjoint windows carry no such ordering. For example, crossing above 3 and below 4 simultaneously would require yesterday's value to have been both at most 3 and at least 4. Such a conjunction is excluded. A stricter condition like `x > 4` already implies `x > 3`. For equivalent constraint sets the shortest representation wins, with ties broken by the ordered pinned IDs. This check cannot infer every economic or mathematical relationship between distinct indicators. Observing the same returns on a particular panel never merges two rules.

## From proposals to evaluations

The generation number starts at 1. Each arm creates a local Python `Random` generator seeded with the hexadecimal digest of the canonical array `[arm, arm_seed, generation]`. Keep the Python version and search runner fixed for replay. Rejected suggestions and failed evaluations have separate budgets.

1. Shuffle the remaining valid rules. The random arm and the initial genetic population take a sample without replacement. The genetic arm also seeds this way when no eligible parents survive.
2. Retain up to `elite` top historical genetic trials as parents. Fill the rest of the parent pool from eligible genetic trials of the preceding generation in rank order, removing repeated IDs. The pool holds at most `population` trials. Retention incurs no rerun.
3. Sample up to `tournament` parents without replacement and take the best. If at least two parents are available, apply `crossover_probability` to decide whether to select a second parent by tournament excluding the first. For crossover, choose the child size uniformly from one through the smaller of the union size and `max_conditions`. Sample that many distinct predicates from the union and take a holding period from one randomly selected parent.
4. Independently apply `mutation_probability`. Choose add, remove, replace or step with equal probability. Adds and replacements draw from unused conditions. A step moves to an adjacent value in the sorted permitted horizons. An infeasible operation, invalid size or excluded conjunction is recorded as `rejected` with its attempted genes. A previously accepted rule from that arm is a `duplicate`.
5. Each proposal consumes one proposal slot. Each accepted rule consumes one distinct-rule slot and its requested fold runs, including failed attempts. The same rule in both arms is evaluated and charged separately. No evaluation or score from the random arm can become a genetic parent.

Each generation targets the smaller of the population size and outstanding distinct-rule slots, capped by the remaining grammar. Keep one proposal available per unfilled slot. Allow at most twice this generation's target in rejected or duplicate suggestions, further limited by the available surplus proposals. Once that allowance is spent, fill the remaining slots from the shuffled unseen rules and log `fallback`. Setting the proposal cap equal to the number of distinct slots can force all later genetic choices to use this fallback. Inspect the operation counts before interpreting any advantage. Exhausting the grammar ends the search.

## Ranking and comparison

Only eligible development trials can be parents or finalists. Prefer higher median fold net Sharpe, then smaller worst fold drawdown depth, then fewer predicates, then ascending rule ID. Validation results never enter this ordering. A failed or unscorable trial remains part of the search history. Both shortlists can be empty.

Compare the two arms on the same number of charged slots. Report shared rule IDs and differences in eligible coverage. If both arms exhaust the same tiny grammar with successful evaluations, their ranked rules agree. A higher best score from either arm describes this particular search. The trial count alone cannot establish statistical significance or the number of independent alternatives.
