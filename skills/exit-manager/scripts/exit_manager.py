#!/usr/bin/env python3
"""
Exit Manager — evaluates open positions against exit rules.

Usage:
    python3 exit_manager.py --positions positions.json --profile moderate
    python3 exit_manager.py --positions positions.json --profile aggressive --breadth 32.8

Input: JSON file with list of positions (generic format) or stdin.
Output: JSON with sell/hold decisions per position.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime
from decimal import Decimal

PROFILES = {
    "conservative": {
        "stop_pct": 0.02,
        "target_pct": 0.04,
        "trail_pct": 0.015,
        "timeout_days": 10,
        "timeout_min_profit": 0.02,
        "regime_exit": 20,
        "drawdown_exit": -0.05,
    },
    "moderate": {
        "stop_pct": 0.03,
        "target_pct": 0.06,
        "trail_pct": 0.02,
        "timeout_days": 15,
        "timeout_min_profit": 0.02,
        "regime_exit": 20,
        "drawdown_exit": -0.07,
    },
    "growth": {
        "stop_pct": 0.04,
        "target_pct": 0.08,
        "trail_pct": 0.025,
        "timeout_days": 18,
        "timeout_min_profit": 0.025,
        "regime_exit": 18,
        "drawdown_exit": -0.08,
    },
    "aggressive": {
        "stop_pct": 0.05,
        "target_pct": 0.10,
        "trail_pct": 0.03,
        "timeout_days": 20,
        "timeout_min_profit": 0.03,
        "regime_exit": 15,
        "drawdown_exit": -0.10,
    },
}


def _number(value, field, *, positive=False):
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be a finite number") from exc
    if not math.isfinite(number) or (positive and number <= 0):
        raise ValueError(f"{field} must be finite" + (" and > 0" if positive else ""))
    return number


def _days(value, field):
    number = _number(value, field)
    if number < 0 or not number.is_integer():
        raise ValueError(f"{field} must be a non-negative integer")
    return int(number)


def _price_threshold(price, rate, *, increase=False):
    """Preserve decimal price boundaries before converting back to JSON numbers."""
    decimal_rate = Decimal(str(rate))
    multiplier = Decimal(1) + decimal_rate if increase else Decimal(1) - decimal_rate
    return float(Decimal(str(price)) * multiplier)


def evaluate_position(pos, rules, breadth_score=None, cooldown_days=0):
    if not isinstance(pos, dict):
        raise ValueError("position must be an object")
    symbol = pos.get("symbol")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")
    qty = _number(pos.get("qty"), "qty (long positions only)", positive=True)
    entry = _number(pos.get("avg_entry_price"), "avg_entry_price", positive=True)
    current = _number(pos.get("current_price"), "current_price", positive=True)
    plpc = _number(pos.get("unrealized_plpc", (current - entry) / entry), "unrealized_plpc")
    pl = _number(pos.get("unrealized_pl", qty * (current - entry)), "unrealized_pl")
    days_held = _days(pos.get("days_held", 0), "days_held")
    highest = _number(pos.get("highest_price", entry), "highest_price", positive=True)
    days_since_stop = _days(pos.get("days_since_stop", 999), "days_since_stop")
    cooldown_days = _days(cooldown_days, "cooldown_days")
    if breadth_score is not None:
        breadth_score = _number(breadth_score, "breadth")
        if not 0 <= breadth_score <= 100:
            raise ValueError("breadth must be between 0 and 100")

    # Compare the percentage thresholds before display rounding, including sub-dollar stocks.
    stop_price = _number(
        _price_threshold(entry, rules["stop_pct"]), "computed stop_price", positive=True
    )
    target_price = _number(
        _price_threshold(entry, rules["target_pct"], increase=True),
        "computed target_price",
        positive=True,
    )
    trailing_stop = _number(
        _price_threshold(highest, rules["trail_pct"]), "computed trailing_stop", positive=True
    )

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
        new_trailing = _number(
            _price_threshold(current, rules["trail_pct"]), "computed trailing_stop", positive=True
        )

    return {
        "symbol": symbol,
        "qty": qty,
        "decision": decision,
        "reason": reason,
        "entry_price": entry,
        "current_price": current,
        "stop_price": stop_price,
        "target_price": target_price,
        "trailing_stop": new_trailing,
        "highest_price": max(highest, current),
        "unrealized_pl": pl,
        "unrealized_plpc": plpc,
        "days_held": days_held,
    }


def main():
    parser = argparse.ArgumentParser(description="Exit Manager")
    parser.add_argument(
        "--positions",
        help="JSON file with positions (generic format: symbol, qty, avg_entry_price, current_price, unrealized_plpc, days_held)",
    )
    parser.add_argument("--profile", default="moderate", choices=list(PROFILES.keys()))
    parser.add_argument("--breadth", type=float, default=None, help="Current breadth score")
    parser.add_argument("--output-dir", default="reports")
    parser.add_argument(
        "--cooldown-days",
        type=int,
        default=0,
        help="Days to wait after a stop loss before re-entering (0 = disabled)",
    )
    args = parser.parse_args()

    rules = PROFILES[args.profile]

    try:
        if args.positions:
            with open(args.positions, encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = json.load(sys.stdin)
        positions = data.get("result", data.get("positions")) if isinstance(data, dict) else data
        if not isinstance(positions, list):
            raise ValueError(
                "input must be a position array or an object containing positions/result"
            )
        _days(args.cooldown_days, "cooldown_days")
        if args.breadth is not None:
            breadth = _number(args.breadth, "breadth")
            if not 0 <= breadth <= 100:
                raise ValueError("breadth must be between 0 and 100")
        results = []
        for index, pos in enumerate(positions):
            try:
                results.append(evaluate_position(pos, rules, args.breadth, args.cooldown_days))
            except ValueError as exc:
                symbol = pos.get("symbol", "?") if isinstance(pos, dict) else "?"
                raise ValueError(f"position {index} ({symbol}): {exc}") from exc
    except (OSError, ValueError) as exc:
        print(f"Exit Manager: {exc}", file=sys.stderr)
        return 2

    # Summary
    sells = [r for r in results if r["decision"] == "SELL"]
    holds = [r for r in results if r["decision"] == "HOLD"]

    output = {
        "profile": args.profile,
        "rules": rules,
        "breadth_score": args.breadth,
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
        print(
            f"  {r['symbol']}: {r['decision']} ({r['reason']}) — entry ${r['entry_price']:.2f}, current ${r['current_price']:.2f}, P&L {r['unrealized_plpc'] * 100:+.2f}%"
        )

    # Save JSON
    if args.output_dir:
        os.makedirs(args.output_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(args.output_dir, f"exit_manager_{ts}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, allow_nan=False)
        print(f"JSON saved to: {path}")

    # Print JSON to stdout
    print(json.dumps(output, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
