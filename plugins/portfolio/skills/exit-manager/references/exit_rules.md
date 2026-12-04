# Exit Rules

Detailed exit rule methodology and examples for the `exit-manager` skill.

## Order of evaluation (first trigger wins)
0. **Cooldown Violation** (only if `cooldown_days > 0` and `days_since_stop < cooldown_days`): SELL
1. **Regime Exit**: if `breadth < regime_exit`: SELL ALL
2. **Stop Loss**: `current_price <= avg_entry_price * (1 - stop_pct)`: SELL
3. **Position Drawdown**: `unrealized_plpc <= drawdown_exit`: SELL
4. **Trailing Stop**: `current_price <= highest_price * (1 - trail_pct)` AND `highest_price > avg_entry_price`: SELL
5. **Take Profit**: `current_price >= avg_entry_price * (1 + target_pct)`: SELL
6. **Timeout**: `days_held >= timeout_days` AND `unrealized_plpc < timeout_min_profit`: SELL
7. **HOLD** otherwise

## Notes
- Long positions only: reject zero/negative quantities, non-positive prices, non-finite numeric values, and invalid day counts. Any invalid position fails the entire batch with exit code 2 before a decision report is emitted.
- P&L fractions are derived from entry/current prices when absent; missing monetary P&L is derived from quantity and prices. Supplied values must be finite.
- **Stop loss first**: check stop before take profit.
- **Trailing requires `highest_price`.** The script returns `highest_price`; it must be persisted and re-supplied on the next run (or read from `positions_state.json`), otherwise it resets to `avg_entry_price` and trailing cannot trigger. Example: entry `$100`, prices `$105` then `$102`. Without `highest_price`, the second run returns HOLD; with `highest_price=105`, `trail_pct`, it returns SELL.
- **`days_held`** and **`days_since_stop`** are NOT provided by every broker; caller must supply or track them.
- **`cooldown_days`** defaults to `0` (disabled). Only active if `cooldown_days > 0`.
- **No financial advice / no broker execution.** Outputs sell/hold recommendations only.
