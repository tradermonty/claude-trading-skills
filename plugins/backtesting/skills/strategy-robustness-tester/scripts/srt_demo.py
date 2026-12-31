"""A fixed fictional long/flat rule for offline reruns on an explicit session grid."""

from __future__ import annotations

import random
from decimal import Decimal


def _lookback(value, sessions):
    if type(value) is not int or not 2 <= value <= sessions:
        raise ValueError("demo-ma lookback must be an integer from 2 to the return count")
    return value


def validate_demo(study):
    """Check runner-specific assumptions after the shared study and bar checks."""
    rule = study["rule"]
    params = rule["parameters"]
    if (
        study["runner_version"] != "demo-ma-v1"
        or study["decision_clock"] != "close"
        or study["fill_clock"] != "next_open"
        or set(rule) != {"id", "parameters"}
        or rule["id"] != "demo-ma"
        or set(params) != {"lookback"}
    ):
        raise ValueError("demo-ma-v1 requires demo-ma(lookback) and close to next_open timing")
    _lookback(params["lookback"], len(study["bars"]) - 1)


def _perturb(bars, bound, seed):
    """Scale all four prices in each session by the same positive factor."""
    if bound == 0:
        return bars
    rng = random.Random(seed)
    out = []
    for day, *prices in bars:
        multiplier = 1 + rng.uniform(-bound, bound)
        scaled = [price * multiplier for price in prices]
        if min(scaled) <= 0:
            raise ValueError("OHLC noise must leave all prices positive")
        out.append([day, *scaled])
    return out


def _shuffle(entries, start, size, seed):
    """Shuffle intent dates before simulating fills. The last partial block stays local."""
    rng = random.Random(seed)
    result = entries.copy()
    for left in range(start, len(entries), size):
        block = entries[left : left + size]
        rng.shuffle(block)
        result[left : left + size] = block
    return result


def _signals(bars, lookback):
    """Enter on the first strong close. Exit on a weak close after the entry fills."""
    closes = [Decimal(str(bar[4])) for bar in bars]
    window = Decimal(0)
    entries, exits = [], []
    strong = False
    for i, close in enumerate(closes):
        window += close
        if i >= lookback:
            window -= closes[i - lookback]
        ready = i >= lookback - 1
        above = ready and close * lookback > window
        entries.append(above and not strong)
        exits.append(ready and not above)
        strong = above
    return entries, exits


def _replay(bars, entries, exits, rate, entry_wait, exit_wait):
    """One pending order at a time. Mark open positions to the last close."""
    rows = []
    held = False
    due = None
    trips = 0
    for index in range(1, len(bars)):
        # Decide only at the preceding close. A queued order stays binding.
        if due is None:
            if not held and entries[index - 1]:
                due = index + entry_wait
            elif held and exits[index - 1]:
                due = index + exit_wait
        day, opening, _, _, close = bars[index]
        previous = bars[index - 1][4]
        # Value and turnover are fractions of prior close equity. Entry uses all
        # available cash including costs. Exit earns the gap to the open only.
        turnover = 0.0
        if index == due:
            turnover = opening / previous if held else 1 / (1 + rate)
            value = turnover * (1 - rate) if held else turnover * close / opening
            trips += int(held)
            held = not held
            due = None
        else:
            value = close / previous if held else 1.0
        rows.append([day, value - 1, turnover, int(held), turnover * rate])
    return {"rows": rows, "round_trips": trips, "missed_fills": int(due is not None)}


def simulate(study, request):
    """Run a validated request. No rule or runner field is interpreted as code."""
    validate_demo(study)
    bars = study["bars"]
    variant = request["variant"]
    kind = variant["kind"]
    lookback = study["rule"]["parameters"]["lookback"]
    waits = {"entry": 0, "exit": 0}
    if kind == "adjacent_parameter" and variant["parameter"] == "lookback":
        lookback = _lookback(variant["value"], len(bars) - 1)
    elif kind == "execution_delay" and variant["leg"] in waits:
        waits[variant["leg"]] = variant["sessions"]
    elif kind == "price_noise":
        bars = _perturb(bars, variant["bound"], request["seed"])
    elif kind not in ("baseline", "random_timing"):
        raise ValueError("unsupported demo-ma variant")
    entries, exits = _signals(bars, lookback)
    if kind == "random_timing":
        # Exclude the last close. It has no possible next open in the study.
        entries = _shuffle(entries[:-1], lookback - 1, variant["block_size"], request["seed"])
    costs = study["costs"]
    rate = (costs["fee_bps"] + costs["slippage_bps"]) / 10_000
    return _replay(bars, entries, exits, rate, waits["entry"], waits["exit"])
