#!/usr/bin/env python3
"""
Exit Manager — evaluates open positions against exit rules.

Usage:
    python3 exit_manager.py --positions positions.json --profile moderate
    python3 exit_manager.py --positions positions.json --profile aggressive --breadth 32.8

Input: JSON file with list of positions (generic format) or stdin.
Output: JSON with sell/hold decisions per position.
"""

import json
import sys
import os
import argparse
from datetime import datetime, date

PROFILES = {
    "conservative": {"stop_pct": 0.02, "target_pct": 0.04, "trail_pct": 0.015, "timeout_days": 10, "timeout_min_profit": 0.02, "regime_exit": 20, "drawdown_exit": -0.05},
    "moderate":     {"stop_pct": 0.03, "target_pct": 0.06, "trail_pct": 0.02, "timeout_days": 15, "timeout_min_profit": 0.02, "regime_exit": 20, "drawdown_exit": -0.07},
    "growth":       {"stop_pct": 0.04, "target_pct": 0.08, "trail_pct": 0.025, "timeout_days": 18, "timeout_min_profit": 0.025, "regime_exit": 18, "drawdown_exit": -0.08},
    "aggressive":   {"stop_pct": 0.05, "target_pct": 0.10, "trail_pct": 0.03, "timeout_days": 20, "timeout_min_profit": 0.03, "regime_exit": 15, "drawdown_exit": -0.10},
}

def evaluate_position(pos, rules, breadth_score=None, cooldown_days=0):
    symbol = pos["symbol"]
    entry = float(pos["avg_entry_price"])
    current = float(pos["current_price"])
    plpc = float(pos.get("unrealized_plpc", 0))
    days_held = pos.get("days_held", 0)
    highest = pos.get("highest_price", entry)
    days_since_stop = pos.get("days_since_stop", 999)
    days_since_stop = pos.get("days_since_stop", 999)

    stop_price = round(entry * (1 - rules["stop_pct"]), 2)
    target_price = round(entry * (1 + rules["target_pct"]), 2)
    trailing_stop = round(highest * (1 - rules["trail_pct"]), 2)

    decision = "HOLD"
    reason = "none"

    # 0. Cooldown violation (highest priority after regime)
    if cooldown_days > 0 and days_since_stop < cooldown_days:
        decision = "SELL"
        reason = "cooldown_violation"

    # 1. Regime exit
    elif breadth_score is not None and breadth_score < rules["regime_exit"]:
        decision = "SELL"
        reason = "regime_exit"

    # 2. Stop loss
    elif current <= stop_price:
        decision = "SELL"
        reason = "stop_loss"

    # 3. Position drawdown
    elif plpc <= rules["drawdown_exit"]:
        decision = "SELL"
        reason = "drawdown_exit"

    # 4. Trailing stop
    elif current <= trailing_stop and highest > entry:
        decision = "SELL"
        reason = "trailing_stop"

    # 5. Take profit
    elif current >= target_price:
        decision = "SELL"
        reason = "take_profit"

    # 6. Timeout
    elif days_held >= rules["timeout_days"] and plpc < rules["timeout_min_profit"]:
        decision = "SELL"
        reason = "timeout"

    # Update trailing stop if price moved up
    new_trailing = trailing_stop
    if current > highest:
        new_trailing = round(current * (1 - rules["trail_pct"]), 2)

    return {
        "symbol": symbol,
        "qty": pos.get("qty", "0"),
        "decision": decision,
        "reason": reason,
        "entry_price": entry,
        "current_price": current,
        "stop_price": stop_price,
        "target_price": target_price,
        "trailing_stop": new_trailing,
        "highest_price": max(highest, current),
        "unrealized_pl": float(pos.get("unrealized_pl", 0)),
        "unrealized_plpc": plpc,
        "days_held": days_held,
    }


def main():
    parser = argparse.ArgumentParser(description="Exit Manager")
    parser.add_argument("--positions", help="JSON file with positions (generic format: symbol, qty, avg_entry_price, current_price, unrealized_plpc, days_held)")
    parser.add_argument("--profile", default="moderate", choices=list(PROFILES.keys()))
    parser.add_argument("--breadth", type=float, default=None, help="Current breadth score")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--cooldown-days", type=int, default=0, help="Days to wait after a stop loss before re-entering (0 = disabled)")
    parser.add_argument("--cooldown-days", type=int, default=0, help="Days to wait after a stop loss before re-entering (0 = disabled)")
    args = parser.parse_args()

    rules = PROFILES[args.profile]

    # Load positions
    if args.positions:
        with open(args.positions) as f:
            data = json.load(f)
    else:
        data = json.load(sys.stdin)

    # Handle generic format (list of positions or {"result": [...]} or {"positions": [...]})
    if isinstance(data, dict):
        positions = data.get("result", data.get("positions", []))
    else:
        positions = data

    # Evaluate
    results = []
    for pos in positions:
        results.append(evaluate_position(pos, rules, args.breadth, args.cooldown_days))

    # Summary
    sells = [r for r in results if r["decision"] == "SELL"]
    holds = [r for r in results if r["decision"] == "HOLD"]

    output = {
        "profile": args.profile,
        "rules": rules,
        "breadth_score": args.breadth,
        "cooldown_days": args.cooldown_days,
        "cooldown_days": args.cooldown_days,
        "total_positions": len(results),
        "sells": len(sells),
        "holds": len(holds),
        "decisions": results,
    }

    # Print summary
    print(f"Exit Manager Report ({args.profile})")
    print(f"Positions evaluated: {len(results)}")
    print(f"Sells: {len(sells)} | Holds: {len(holds)}")
    for r in results:
        print(f"  {r['symbol']}: {r['decision']} ({r['reason']}) — entry ${r['entry_price']:.2f}, current ${r['current_price']:.2f}, P&L {r['unrealized_plpc']*100:+.2f}%")

    # Save JSON
    if args.output_dir:
        os.makedirs(args.output_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(args.output_dir, f"exit_manager_{ts}.json")
        with open(path, "w") as f:
            json.dump(output, f, indent=2)
        print(f"JSON saved to: {path}")

    # Print JSON to stdout
    print(json.dumps(output))


if __name__ == "__main__":
    main()
