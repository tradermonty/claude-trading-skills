"""Offline replay of long-only order intents with one account per scenario."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from execution_inputs import require

ZERO = Decimal(0)
UNRESOLVED = frozenset(
    {
        "missing_capacity",
        "missing_quote",
        "inconsistent_ideal_sale",
        "noncausal_sizing",
        "missing_sizing_price",
        "execution_too_early",
        "interest_over_limit",
    }
)


def _events(plan, ideal, base_only, skipped):
    """Resolve observation times only. Price, liquidity and funding enter at event time."""
    sessions = {s["open"][:10]: s for s in plan["sessions"]}
    days = {day: i for i, day in enumerate(sessions)}
    prices = {(q["symbol"], q["at"]) for q in plan["quotes"]}
    tape = defaultdict(list)
    for symbol, at in sorted(prices):
        tape[symbol, at[:10]].append(at)
    for item in sessions.values():
        prices.update((symbol, item["close"]) for symbol in item["marks"])
    priority = {name: i for i, name in enumerate(plan["priority"])}
    events = defaultdict(list)
    for order in plan["orders"]:
        if base_only and order["strategy"] not in plan["base_strategies"]:
            continue
        submit = order["submitted_at"]
        day = submit[:10]
        session = sessions[day]
        key = (priority[order["strategy"]], order["id"])
        if ideal:
            events[day].append((max(submit, session["open"]), 1, key, order, "ideal"))
            continue

        sized, source = order["sized_at"], order["sizing_price_at"]
        reason = None
        if not order["signal_at"] <= sized <= submit or (source and source > sized):
            reason = "noncausal_sizing"
        elif source and (order["symbol"], source) not in prices:
            reason = "missing_sizing_price"
        elif days[day] - days[sized[:10]] < plan["minimum_lag_sessions"]:
            reason = "execution_too_early"
        if not reason and order["id"] in skipped:
            reason = "missed_submission"
        events[day].append((submit, 0, key, order, reason))
        if reason:
            continue
        ready = datetime.fromisoformat(submit[:-1]) + timedelta(seconds=plan["delay_seconds"])
        series = tape[order["symbol"], day]
        index = bisect_left(series, ready.isoformat() + "Z")
        # A decision made from a quote cannot trade that same observation.
        if index < len(series) and series[index] <= sized:
            index += 1
        if index < len(series):
            at, action = series[index], "match"
        else:
            at = session["close"]
            action = "delay_past_close" if ready.isoformat() + "Z" > at else "missing_quote"
        events[day].append((at, 1, (submit, *key), order, action))
    return events


class Account:
    """Cash purchases debit immediately. Only settled sales release spending power."""

    def __init__(self, plan, ideal):
        self.plan = plan
        self.ideal = ideal
        self.fee_rate = Decimal(plan["costs"]["commission_bps"]) / 10000
        self.slippage = Decimal(plan["costs"]["slippage_bps"]) / 10000
        self.limit = Decimal(plan["account"]["credit_limit"])
        self.initial_cash = self.cash = Decimal(plan["account"]["settled_cash"])
        self.positions = Counter(plan["account"]["positions"])
        self.pending = defaultdict(Decimal)
        self.reserved = ZERO
        self.locked = Counter()
        self.live = set()
        self.quotes = {(q["symbol"], q["at"]): q for q in plan["quotes"]}
        self.consumed = Counter()
        self.fees = self.interest = self.traded = self.net_traded = ZERO
        self.internal_fees = ZERO
        self.history = []
        self.fills = []
        self.series = []
        self.issues = []
        self.peak = self.drawdown = ZERO
        self.max_debt = ZERO
        self.halted = None

    def record(self, at, event, order=None, problem=None, **details):
        due = sum(self.pending.values(), ZERO)
        # Cross-check capital against signed fill notionals, independent of settlement.
        require(
            self.cash + due
            == self.initial_cash + self.net_traded - self.interest - self.fees - self.internal_fees,
            "cash reconciliation failed",
        )
        require(
            self.reserved >= 0 and all(self.positions[s] >= q >= 0 for s, q in self.locked.items()),
            "reservation reconciliation failed",
        )
        debt = max(ZERO, -self.cash)
        self.max_debt = max(self.max_debt, debt)
        row = dict(
            at=at,
            event=event,
            order_id=order["id"] if order else None,
            settled_cash=self.cash,
            unsettled=due,
            reserved=self.reserved,
            debt=debt,
            positions=dict(self.positions),
            reserved_shares=dict(self.locked),
            fees=self.fees,
            interest=self.interest,
            **details,
        )
        if problem:
            row["reason"] = problem
            self.issues.append(row)
        self.history.append(row)

    def start_day(self, day):
        at = day + "T00:00:00Z"
        if self.cash < 0:
            rate = Decimal(self.plan["account"]["annual_interest"])
            charge = (-self.cash * rate / 365).quantize(Decimal("0.01"))
            self.cash -= charge
            self.interest += charge
            violation = (
                "interest_over_limit" if not self.ideal and -self.cash > self.limit else None
            )
            self.record(at, "interest", problem=violation, charge=charge)
        if day in self.pending:
            amount = self.pending.pop(day)
            self.cash += amount
            self.record(at, "settlement", amount=amount)

    def _shortfall(self, amount):
        return max(ZERO, amount - (self.cash + self.limit - self.reserved))

    def reserve(self, at, order, problem):
        if problem:
            event = "unsubmitted" if problem == "missed_submission" else "rejected"
            self.record(at, event, order, problem)
            return
        symbol, qty = order["symbol"], order["quantity"]
        if order["side"] == "buy":
            budget = order["reserve_price"] * qty * (1 + self.fee_rate)
            gap = self._shortfall(budget)
            if gap:
                self.record(at, "rejected", order, "cash_at_submission", shortfall=gap)
                return
            self.reserved += budget
        else:
            if self.positions[symbol] - self.locked[symbol] < qty:
                self.record(at, "rejected", order, "shares_at_submission")
                return
            self.locked[symbol] += qty
        self.live.add(order["id"])
        self.record(at, "reserved", order)

    def match(self, at, order, action):
        symbol, qty = order["symbol"], order["quantity"]
        if self.ideal:
            if order["side"] == "sell" and self.positions[symbol] < qty:
                self.record(at, "rejected", order, "inconsistent_ideal_sale")
                return
            self.fill(at, order, qty, Decimal(order["ideal_price"]))
            return
        if order["id"] not in self.live:
            return
        self.live.remove(order["id"])
        buy = order["side"] == "buy"
        if buy:
            self.reserved -= qty * order["reserve_price"] * (1 + self.fee_rate)
        else:
            self.locked[symbol] -= qty
        if action != "match":
            self.record(at, "unfilled", order, action)
            return
        quote = self.quotes[symbol, at]
        side = "ask" if buy else "bid"
        level = (symbol, at, side)
        price = quote[side] * (1 + self.slippage if buy else 1 - self.slippage)
        limit = order["limit"]
        if limit is not None and (price > limit if buy else price < limit):
            self.record(at, "unfilled", order, "outside_limit", price=price)
            return
        size = quote[side + "_size"]
        if size is None:
            self.record(at, "unfilled", order, "missing_capacity")
            return
        quantity = min(qty, size - self.consumed[level])
        if not quantity:
            self.record(at, "unfilled", order, "no_remaining_size")
            return
        self.consumed[level] += self.fill(at, order, quantity, price)

    def fill(self, at, order, qty, price):
        symbol = order["symbol"]
        buy = order["side"] == "buy"
        amount = price * qty
        fee = amount * self.fee_rate
        gap = self._shortfall(amount + fee) if buy else ZERO
        if gap and not self.ideal:
            self.record(at, "rejected", order, "cash_at_fill", shortfall=gap, price=price)
            return 0
        settlement = self.settlement_day(at[:10])
        if buy:
            self.cash -= amount + fee
            self.positions[symbol] += qty
        else:
            self.positions[symbol] -= qty
            if settlement == at[:10]:
                self.cash += amount - fee
            else:
                self.pending[settlement] += amount - fee
        self.net_traded += -amount if buy else amount
        self.fees += fee
        self.traded += amount
        self.fills.append((at[:10], symbol, order["side"], qty, price, fee, order["sized_at"][:10]))
        partial = qty < order["quantity"]
        reason = "ideal_funding_gap" if gap else "partial_capacity" if partial else None
        self.record(
            at,
            "partial" if partial else "filled",
            order,
            reason,
            observed_at=None if self.ideal else at,
            quantity=qty,
            price=price,
            fee=fee,
            settlement_day=settlement,
            shortfall=gap,
        )
        return qty

    def settlement_day(self, trade_day):
        lag = self.plan["settlement_lag"]
        days = self.plan["settlement_days"]
        index = bisect_right(days, trade_day) + lag - 1 if lag else bisect_left(days, trade_day)
        require(index < len(days), f"settlement calendar ends too early for {trade_day}")
        return days[index]

    def close(self, session, charge=None):
        require(
            not self.live and self.reserved == 0 and not any(self.locked.values()),
            "unreleased reservations at close",
        )
        nav = self.cash + sum(self.pending.values(), ZERO)
        for symbol, qty in self.positions.items():
            if qty:
                require(symbol in session["marks"], f"missing closing mark at {session['close']}")
                nav += qty * session["marks"][symbol]
        if nav <= 0:
            self.halted = "nonpositive_nav"
            self.record(session["close"], "halt", problem=self.halted, nav=nav)
        elif charge:
            # Closing deduction follows all fills. It changes future reservations and interest.
            charge_id, amount = charge
            debit = min(nav, amount)
            gap = self._shortfall(debit)
            if gap and not self.ideal:
                # Do not create a fictitious loan to pay an unfunded bill.
                self.halted = "fixed_fee_over_limit"
                debit = ZERO
            self.cash -= debit
            self.internal_fees += debit
            nav -= debit
            self.record(
                session["close"],
                "fixed_fee",
                problem=self.halted,
                charge_id=charge_id,
                charge=debit,
                shortfall=gap,
            )
        turnover = self.traded / self.series[-1][1] if self.series else ZERO
        self.traded = ZERO
        self.series.append((session["close"][:10], nav, turnover))
        self.peak = max(self.peak, nav)
        if self.peak:
            self.drawdown = max(self.drawdown, 1 - nav / self.peak)
        self.record(session["close"], "close", nav=nav)

    def summary(self):
        gaps = [row["shortfall"] for row in self.issues if row.get("shortfall")]
        counts = Counter(row["event"] for row in self.history)
        return {
            "net_return": self.series[-1][1] / self.series[0][1] - 1 if self.series[0][1] else None,
            "max_drawdown": self.drawdown,
            "turnover": sum(row[2] for row in self.series),
            "fees": self.fees,
            "interest": self.interest,
            "peak_debt": self.max_debt,
            "event_counts": dict(counts),
            "first_violation": self.issues[0] if self.issues else None,
            "reasons": dict(Counter(row["reason"] for row in self.issues)),
            "funding_shortfalls": len(gaps),
            "max_shortfall": max(gaps, default=ZERO),
            "sum_shortfalls": sum(gaps, ZERO),
        }


def replay(plan, *, ideal, base_only, skipped=(), internal_charges=None, comparison=False):
    account = Account(plan, ideal)
    events = _events(plan, ideal, base_only, set(skipped))
    charges = internal_charges or {}
    last = None
    for session in plan["sessions"]:
        day = session["open"][:10]
        current = date.fromisoformat(day)
        if last is not None:
            # Also accrue and settle on non-trading days.
            require((current - last).days <= 366, "gap in session calendar exceeds one year")
            while last < current:
                last += timedelta(days=1)
                account.start_day(last.isoformat())
        for at, stage, _, order, action in sorted(events[day]):
            if stage == 0:
                account.reserve(at, order, action)
            else:
                account.match(at, order, action)
        account.close(session, charges.get(day))
        if account.halted == "nonpositive_nav":
            require(comparison, "non-positive NAV cannot be exported")
        elif account.series[-1][1] == 0:
            account.halted = "depleted"
        if account.halted:
            break
        last = current
    return account
