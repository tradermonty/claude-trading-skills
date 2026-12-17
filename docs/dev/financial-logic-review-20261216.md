# Financial logic review for #1082

Reviewed by Codex on 2026-12-16 Pacific, against main
`b5dbbf2074e21e0017eb219020f1185bd8d400e8`. All examples use synthetic
inputs. Expected values below come from integer cents, tick counts and
elapsed hours. No exchange terms, broker fills or predictive returns were
validated. All three financial_logic_review entries remain `not_verified`.

## Evidence

Run from the repository root with the development dependencies (Python 3.12).
New examples live in the respective skill's scripts/tests directory under
names beginning with test_review_. Exit status was zero for each normal run.

```sh
python -m pytest -q skills/position-sizer/scripts/tests
python -m pytest -q skills/futures-position-sizer/scripts/tests
python -m pytest -q skills/drawdown-circuit-breaker/scripts/tests
python scripts/validate_skills_index.py --strict-workflows --strict-metadata
python -m pytest -q scripts/tests/test_production_verification_baseline.py
```

The original review recorded four expected failures. The fixes for #1088 and
#1089 remove those markers. Run the following command to check the same
boundaries. The two full suites now pass with 186 sizing tests and 130
loss-control tests, including checks for fractional cents and share floors.

```sh
python -m pytest -q --runxfail skills/position-sizer/scripts/tests skills/drawdown-circuit-breaker/scripts/tests -k test_review
```

## Stock sizing

Reviewed `skills/position-sizer/scripts/position_sizer.py` and
`tests/test_position_sizer.py` relative to that scripts directory.
Originally 164 passed, one expected failure. At 1% of $10,000, 10,000 cents divided by
300 cents of risk permits 33 shares or 3,333 hundredths. Reported risk
matches $99 and $99.99. Existing cases exercise ATR cent rounding, exposure
caps, missing inputs, negative values, NaN, infinity and size extremes.

[Regression #1089](https://github.com/tradermonty/claude-trading-skills/issues/1089).
At even payoff odds the half Kelly fraction is win probability minus 0.5.
For 0.50006 and $100,000 this permits $6. The original calculation reused
0.01% from the display and risked $10 at a $1 stop distance. The regression
now checks the full 0.006% budget and six whole shares at $1 risk each.
Fractional shares are floored at the requested precision before applying caps.
The CLI retains input digits beyond float precision. At a win rate of
`0.50000999999999999`, the budget is just below $1. It permits zero whole
shares or 0.9999 shares at four decimal places. The numeric budget display
rounds to cents. The original precision-sensitive inputs are recorded in
`exact_input_decimals` for replay.

## Futures sizing

Reviewed `skills/futures-position-sizer/scripts/futures_sizing.py`,
`futures_position_sizer.py` and their two test modules. 221 passed including five CL report cases.
Four synthetic ticks of $12.50 give $50 per contract. At 1% the budgets
$49.99, $50, $99.99 and $100 allow 0, 1, 1 and 2 contracts.
The first returns NO_TRADE. Existing tests cover FX requirements, wrong
stop direction, missing and non-finite inputs, overflow and very small
positive numbers. Stop geometry and the budget cap are distinct checks.

[Regression #1090](https://github.com/tradermonty/claude-trading-skills/issues/1090).
Run in the skill's scripts directory with the following inputs.

```python
import futures_sizing as fs
result = fs.size_futures_position(
    symbol="CL", direction="LONG", entry=70.01, stop=70.00,
    stop_source="operator", spec=fs.CONTRACT_SPECS["CL"], account_size=10000,
    risk_pct=1, max_contracts=None, fx_rate=1, as_of="2026-07-17",
)
print(result["floor_details"])
```

The report now explains that the $100 budget is divided by
$10.000000000005116 per contract before rounding. This leaves 9 contracts
and $90 displayed risk. The original sizing calculation is unchanged.
The CLI cases also cover a cap of 3, a $99.99 budget just short of
ten contracts, and two below-one-contract budgets. Only the $9.9999
budget rounds up to a displayed $10 and needs clarification.

## Account loss controls

Reviewed `skills/drawdown-circuit-breaker/scripts/check_circuit_breaker.py`
and `tests/test_check_circuit_breaker.py`. Originally 112 passed, three expected failures.
Two $1 losses ending at noon New York time on July 1 start the default
24-hour cooldown. One second before expiry the cooldown applies. At noon
July 2 and one second later trading is allowed. Existing tests also cover
DST, missing P&L, invalid configuration, non-finite inputs and overflow.

[Regression #1088](https://github.com/tradermonty/claude-trading-skills/issues/1088).
Use one July 1, 2026 noon ET close, isolated from shorter windows by date.
For whole-dollar accounts the percentage number times the account equals
the threshold in cents.

| Period | As of ET | Account USD | Limit | Exact loss USD |
|---|---|---:|---:|---:|
| Day | July 1 | 10007 | 2% | 200.14 |
| Week | July 2 | 10003 | 5% | 500.15 |
| Month | July 9 | 10007 | 8% | 800.56 |

One cent less correctly allows and one cent more correctly halts in each
case. At equality the original binary products put the limits just above
the cent amounts. All three now return HALTED. Comparisons use the exact
decimal representations of parsed inputs, retaining sub-cent ledger entries
and thresholds without cent rounding. For a $10,000 account, two realized
losses of $150.00000000000001 and $49.99999999999999 total exactly $200.
The YAML loader preserves both amounts and the daily rule halts new risk.
