# Daily rule evaluation and exchange 1.0

## Information and execution

Use one historical instrument at a time. The upstream signal library evaluates each predicate at the declared decision time after the completed bar. Confirm the decision precedes the next scheduled open. Use a price basis consistent across the whole study. Supply opening prices that represent executable observations under those conventions. The evaluator cannot verify a data provider, actual liquidity or fill quality.

Start each fold flat at its anchor close. Indicator warm-up may precede that date. Score every subsequent scheduled session through the end of the fold, including idle days. Keep positions, cash and open orders separate across folds.

1. At each close before the final session, combine the one to three conditions by logical AND. Any false operand makes the conjunction false. Otherwise an unknown operand makes it unknown and increments `unknown`, even during an existing position. Only all true qualifies.
2. If flat, enter once at the next scheduled open. Hold for exactly `holding_sessions` open-to-open intervals. Ignore additional entries while long. If the exit would cross the boundary, increment `purged` and stay flat. Never shorten the holding period or count a purged entry as a missed fill.
3. Liquidate at the scheduled exit open, including the final open if due. A new decision can use that day's close. A missing price bar anywhere in the fold, including an idle date, fails the whole evaluation with `missing_price`. No price or return is imputed.

## Net ledger

Let `c = (fee_bps + slippage_bps) / 10000` be the proportional cost on each side. Allow fractional shares, full cash use on entry, no borrowing and zero cash yield. Daily values are multiples of previous closing equity. Net return is the equity multiple minus one. Daily cost as a fraction of previous equity equals turnover times `c` and is already in the return.

| Day | Equity multiple | Turnover | Closing exposure |
|---|---|---|---|
| Idle | 1 | 0 | 0 |
| Entry | (close / open) / (1 + c) | 1 / (1 + c) | 1 |
| Held | close / previous close | 0 | 1 |
| Exit | (open / previous close) × (1 − c) | open / previous close | 0 |

For a fictional one-session hold with 25 bp fees and 75 bp slippage per side, begin with 101 units of cash. The first two opens after the decision are 100 and 103.

| Step | Calculation | Equity |
|---|---|---:|
| Decision at anchor close | All predicates true | 101.00 |
| First open | Pay 100 for one share and 1.00 in costs | 100.00 |
| First close | Mark that share at 101 | 101.00 |
| Second open | Receive 103 less 1.03 in costs | 101.97 |
| Second close | Cash is unchanged even if the close is 110 | 101.97 |

The two daily net returns are 0 and 0.97 / 101. Compounding gives a net gain of about 0.9604%. The ledger retains the decision time, both fill dates and opens, and each round trip's net return. The replay rejects a daily net return outside (−1, 10], turnover above one million, or an unrepresentable wealth path.

## Fold statistics

Use all dated net returns, zero risk-free return, and the declared sessions per year. Compute annualized Sharpe as `sqrt(annualization) × mean / sample_stdev`, with the sample variance divisor equal to the return count minus one. A standard deviation at most `max(1e-15, 1e-12 × abs(mean))` is numerical zero. Sharpe is undefined in that case. Drawdown depth is the maximum of `1 − equity / running_peak` from unit wealth, including the anchor in the running peak.

Require a complete result, finite Sharpe and at least the specified number of round trips in **each** fold. Among eligible rules, prefer the higher median Sharpe, lower worst drawdown depth, fewer conditions and finally the lexicographically smaller rule ID. The score is descriptive. It does not quantify statistical significance.

## Exchange with the robustness tester

The search emits `strategy_evaluation_request` 1.0. The `gs-hold-v1` runner resolves the frozen conjunction through the rule ID in the search history. Each request binds the plan, trial, seed, rule, fold, calendar, bars, costs, versions and decision conventions. The cell and run IDs also bind the selected predicate states and decision times through the penultimate close, annualization and minimum round trips. The initial comparison and baseline digests both refer to zero-yield cash. The evaluation envelope records total return against cash for downstream sensitivity analysis. Search ranking uses the fold statistics above.

Return a `strategy_evaluation_result` 1.0 for each request. Use `make_result(request, payload)` from either evaluation implementation. A successful payload contains `round_trips`, `missed_fills` and `rows`. Every row has the form `[date, net_return, turnover, exposure, cost_fraction]`. Preserve the reference runner's exact JSON numbers and dates. For a failed run supply only an error code such as `{"error":"missing_price"}`. A failure consumes the run and makes the trial ineligible. The search regenerates the request and checks the result digest, then independently replays every successful payload. A changed row with a new checksum still fails.

The exported study freezes the measured net path as the robustness baseline. Its runner is `gs-hold-v1`. The robustness tester's moving-average demonstration cannot represent this grammar. Keep the corresponding search plan, rule, fold and result together. Treat the adjacent holding periods as a retrospective sensitivity grid. The sensitivity check can deliberately extend one session beyond the search family. At a base horizon of one, zero is infeasible.

For an offline check, use the two installed skills' scripts directories on the Python import path. The four arguments below are the verified plan, frozen rule dictionary, matching fold and successful evaluation result. Use a previously observed development period. Accessing validation for new research consumes that period.

```python
from gs_evaluate import handoff, sensitivity_payload
from srt_evaluate import evaluate
from srt_plan import make_result, prepare


def check_holding_neighbors(plan, rule, fold, result):
    frozen = handoff(plan, rule, fold, result)
    reruns = prepare(frozen["study"])
    replies = []
    for cell in reruns["cells"]:
        if cell["request"] is not None:
            payload = sensitivity_payload(plan, rule, fold, cell["variant"])
            replies.append(make_result(cell["request"], payload))
    return evaluate(reruns, replies)
```

Inspect baseline parity, completeness and deterioration. Preserve the original development search history when handing off to an auditor.

## Optional portfolio input

`handoff` also supplies a UTF-8 CSV string in `series_csv` with columns `date,net_return`. In the portfolio complement study, bind the file by SHA-256, declare decimal net returns with internal costs included, use the fold anchor for `start_date`, and match capital, currency and every trading date to the funded portfolio. Declare the return and adjustment basis accurately. Keep candidate weight at zero in the base. Do not splice disjoint folds, fill missing dates or include a sealed holdout.
