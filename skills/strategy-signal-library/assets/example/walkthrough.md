# Why 13 beats 12 but 2 does not beat 2

The synthetic calendar has four sessions across a change in the New York UTC offset. The final observation was available at 16:01 local time on March 11. The decision came four minutes later.

| Comparison | Hand calculation | State |
|---|---|---|
| Close above the prior channel | 13 > max(10, 12, 11). The new high of 15 is excluded. | TRUE |
| Close below the prior channel | 13 < min(8, 9, 9) | FALSE |
| Relative volume above 2 | 240 / ((100 + 120 + 140) / 3) = 2 | FALSE |
| Relative volume at least 2 | 2 ≥ 2 | TRUE |
| Close crosses above the two-session mean | 10 ≤ 10.5 previously, then 13 > 11.5 | TRUE |
| Two-session return above zero | (13 − 11) / 11 = 2/11 | TRUE |
| Two-change Wilder RSI above 50 | Seed gains 1 and losses 0.5 update to 2 and 0.25. RSI is 800/9. | TRUE |
| Annualized two-return volatility above zero | Returns −1/11 and 3/10 give a sample deviation of (43/110)/√2. Multiply by √252. | TRUE |

The example produces 32 rows, including 20 warm-up rows. If the last publication moves to 16:05:01, the channel boundary of 12 remains knowable at 16:05, while both the breakout and the volume conditions become unknown. The closing prices and volumes are fictional.
