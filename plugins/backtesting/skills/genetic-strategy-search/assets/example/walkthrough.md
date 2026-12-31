# Two methods, the same top rule

This grid of 83 fictional weekdays has no exchange holidays. The two delayed bars deliberately leave some comparisons unknown. Rebuild the pinned panel with the sibling strategy-signal-library, or let `plan` do so in memory using [study.json](study.json). Start from [search.json](search.json). Run the two commands in [the skill](../../SKILL.md). Compare the final summary with [expected.json](expected.json) allowing for floating-point display precision.

Both methods evaluate 100 of 315 possible rules on each of two development folds. The genetic arm proposes 249 times, including 122 duplicates and 27 rejected operations. It has 35 eligible trials. The random arm proposes 100 times and has 23 eligible trials. The arms have 28 rules in common. Each pays for all its own evaluations.

Both rank the conjunction of `quiet` and `recent_decline` first with a one-session holding period. On January 20 the comparison becomes observable at 16:05 local time. The next open is 108 and the following open is 109. With 2 basis points in fees and 3 in slippage on each side, the net return is `109 × 0.9995 / (108 × 1.0005) − 1`, about 0.8251%. The entry close can differ from the entry open, so the daily returns need compounding.

The best median annualized net Sharpe is about 3.3732 in both arms. Retaining two finalists per arm adds four validation evaluations. Read the second genetic finalist's development score of 3.0948 and validation score of 2.7382 as a deterioration of 0.3566. Do not reorder the finalists after viewing this slice. All 404 evaluations are synthetic. This one comparison cannot establish a general advantage or a trading edge.
