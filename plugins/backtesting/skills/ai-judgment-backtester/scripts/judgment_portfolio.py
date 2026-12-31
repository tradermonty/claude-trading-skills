"""Causal long-only replay. A policy owns its cash, outstanding requests and positions."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, localcontext

ZERO = Decimal(0)
MICROSECOND = timedelta(microseconds=1)


def _number(value, low=0, high=10**12):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError("invalid portfolio amount")
    return Decimal(str(value))


def _positive(value):
    return _number(value, 1e-12)


def _count(value, lowest=1, highest=10**12):
    if type(value) is not int or not lowest <= value <= highest:
        raise ValueError("invalid portfolio count or duration")
    return value


def _label(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("portfolio identifier required")
    return value


def _instant(value):
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?Z", value
    ):
        raise ValueError("expected a UTC timestamp")
    return datetime.fromisoformat(value[:-1])


def _stamp(at):
    return at.isoformat() + "Z"


@dataclass
class _Tick:
    quotes: dict = field(default_factory=dict)
    submit: list = field(default_factory=list)
    expire: list = field(default_factory=list)


@dataclass
class _Day:
    start: datetime
    close: datetime
    ticks: dict = field(default_factory=lambda: defaultdict(_Tick))
    unresolved: dict = field(default_factory=lambda: defaultdict(list))


def _sessions(plan, observations):
    minute = plan["resolution"] == "minute"
    if plan["resolution"] not in ("quote", "minute") or not plan["sessions"]:
        raise ValueError("expected sessions and a quote or minute clock")
    days = {}
    previous = None
    for item in plan["sessions"]:
        day = item["session_id"]
        start, end = (_instant(item[k]) for k in ("open", "close"))
        if (
            not start < end
            or start.date().isoformat() != day
            or end.date() != start.date()
            or (previous and previous >= day)
        ):
            raise ValueError("sessions must be ordered and intraday")
        days[day] = _Day(start, end)
        previous = day
    for obs in observations:
        t, symbol = _instant(obs["at"]), _label(obs["symbol"])
        day = days[t.date().isoformat()]
        bid, ask = _positive(obs["bid"]), _positive(obs["ask"])
        if (
            not day.start <= t <= day.close
            or bid > ask
            or symbol in day.ticks[t].quotes
            or (minute and (t.second or t.microsecond))
        ):
            raise ValueError("duplicate, crossed or out-of-clock quote")
        day.ticks[t].quotes[symbol] = (bid, ask)
    return days


def _intents(days, orders):
    attempts = {}
    for order in orders:
        symbol, key = _label(order["symbol"]), _label(order["id"])
        day = days[order["session_id"]]
        t = _instant(order["decision_at"])
        if key in attempts or not day.start <= t <= day.close:
            raise ValueError("duplicate or out-of-session intent")
        stop = min(day.close, _instant(order["expires_at"]))
        cap = order.get("max_entry")
        if cap is not None:
            cap = _positive(cap)
        attempts[key] = dict(
            id=key,
            session_id=order["session_id"],
            symbol=symbol,
            decision_at=_stamp(t),
            entry_at=None,
            exit_at=None,
            entry_price=None,
            exit_price=None,
            entry_fee=None,
            exit_fee=None,
            shares=0,
            mae_pct=None,
            mfe_pct=None,
            net=None,
            status="missing",
            reason="unresolved_prior_session",
        )
        day.ticks[t].submit.append((_count(order["rank"]), key, stop, cap))
        if stop > t:
            day.ticks[stop].expire.append((symbol, key))
    return attempts


def _decline(row, reason):
    row.update(status="unfilled", reason=reason, net=0.0)


class _Book:
    def __init__(self, plan, attempts):
        self.cash = self.peak = _positive(plan["initial_capital"])
        self.slots = _count(plan["slots"])
        self.limit = _positive(plan["allocation_usd"])
        self.slip = _number(plan["slippage_bps"], 0, 9999) / 10000
        self.fee = _number(plan["fee_bps"], 0, 9999) / 10000
        self.delay = timedelta(milliseconds=_count(plan["delay_ms"], 0, 86400000))
        self.hold = timedelta(seconds=_count(plan["hold_seconds"], 1, 86400))
        self.minute = plan["resolution"] == "minute"
        self.rows = attempts
        self.holdings = {}
        self.pending = {}
        self.cost = self.reserved = self.marked = ZERO
        self.drawdown = self.dollar_time = self.equity_time = ZERO

    def _submit(self, t, day, key, expiry, cap):
        row = self.rows[key]
        symbol = row["symbol"]
        amount = min(self.limit, self.cash - self.reserved)
        # Use the first possible clock tick only to rule out impossible windows.
        # The fill itself still needs an observed price strictly after readiness.
        if expiry - t <= self.delay:
            return _decline(row, "delay_past_deadline")
        ready = t + self.delay
        step = (
            timedelta(minutes=1, seconds=-ready.second, microseconds=-ready.microsecond)
            if self.minute
            else MICROSECOND
        )
        if expiry - ready <= step:
            _decline(row, "no_executable_tick")
        elif day.close - ready < step + self.hold:
            _decline(row, "insufficient_time")
        elif symbol in self.pending or symbol in self.holdings:
            _decline(row, "occupied_symbol")
        elif len(self.pending) + len(self.holdings) >= self.slots:
            _decline(row, "slots_full")
        elif not amount:
            _decline(row, "insufficient_cash")
        else:
            self.pending[symbol] = (key, ready, cap, amount)
            self.reserved += amount

    def _expire(self, day, symbol, key):
        # A later print can establish coverage only. It never changes cash or priority.
        if symbol in self.pending and self.pending[symbol][0] == key:
            _, _, _, amount = self.pending.pop(symbol)
            self.reserved -= amount
            self.rows[key]["reason"] = "missing_entry"
            day.unresolved[symbol].append(key)

    def _enter(self, t, day, symbol, ask):
        key, ready, cap, budget = self.pending[symbol]
        if t <= ready:
            return
        del self.pending[symbol]
        self.reserved -= budget
        row = self.rows[key]
        entry = ask * (1 + self.slip)
        unit = entry * (1 + self.fee)
        shares = int(budget // unit)
        if day.close - t < self.hold:
            _decline(row, "insufficient_time")
        elif cap is not None and entry > cap:
            _decline(row, "entry_cap")
        elif not shares:
            _decline(row, "insufficient_cash")
        else:
            cost = unit * shares
            self.cash -= cost
            self.cost += cost
            row.update(
                entry_at=_stamp(t),
                entry_price=float(entry),
                shares=shares,
                entry_fee=float(shares * entry * self.fee),
                reason="missing_exit",
            )
            self.holdings[symbol] = (row, t + self.hold, cost, ZERO, ZERO, ZERO)

    def _mark(self, t, symbol, bid):
        row, due, cost, old, low, high = self.holdings[symbol]
        exit_price = bid * (1 - self.slip)
        proceeds = exit_price * row["shares"] * (1 - self.fee)
        self.marked += proceeds - old
        change = (proceeds / cost - 1) * 100
        low, high = min(low, change), max(high, change)
        if t < due:
            self.holdings[symbol] = (row, due, cost, proceeds, low, high)
        else:
            del self.holdings[symbol]
            self.marked -= proceeds
            self.cash += proceeds
            self.cost -= cost
            row.update(
                status="filled",
                reason="held_to_exit",
                exit_at=_stamp(t),
                exit_price=float(exit_price),
                exit_fee=float(row["shares"] * exit_price * self.fee),
                net=float(proceeds - cost),
                mae_pct=float(low),
                mfe_pct=float(high),
            )

    def _mark_equity(self):
        if not ZERO <= self.reserved <= self.cash:
            raise ValueError("unfunded reservation")
        nav = self.cash + self.marked
        self.peak = max(self.peak, nav)
        self.drawdown = max(self.drawdown, 1 - nav / self.peak)

    def _tick(self, t, tick, day):
        for symbol, key in tick.expire:
            self._expire(day, symbol, key)
        for symbol, (bid, _) in tick.quotes.items():
            for key in day.unresolved.pop(symbol, ()):
                _decline(self.rows[key], "expired")
            if symbol in self.holdings:
                self._mark(t, symbol, bid)
        self._mark_equity()
        for symbol, (bid, ask) in tick.quotes.items():
            if symbol in self.pending:
                self._enter(t, day, symbol, ask)
                if symbol in self.holdings:
                    self._mark(t, symbol, bid)
        self._mark_equity()
        for _, key, stop, cap in sorted(tick.submit):
            self._submit(t, day, key, stop, cap)

    def run_day(self, day):
        initial = self.cash
        previous = day.start
        invested = ZERO
        denominator = initial * ((day.close - day.start) // MICROSECOND)
        for t, tick in sorted(day.ticks.items()):
            invested += self.cost * ((t - previous) // MICROSECOND)
            previous = t
            self._tick(t, tick, day)
        self.equity_time += denominator
        self.dollar_time += invested
        if self.holdings or day.unresolved:
            return None
        return dict(
            net=float(self.cash - initial),
            end_equity=float(self.cash),
            exposure_pct=float(invested * 100 / denominator),
            complete=True,
        )


def _simulate(plan, orders, observations):
    days = _sessions(plan, observations)
    results = _intents(days, orders)
    account = _Book(plan, results)
    daily = []
    complete = True
    for session, day in days.items():
        row = dict(
            session_id=session,
            start_equity=float(account.cash) if complete else None,
            end_equity=None,
            net=None,
            exposure_pct=None,
            complete=False,
        )
        if complete:
            outcome = account.run_day(day)
            complete = outcome is not None
            if complete:
                row.update(outcome)
        daily.append(row)
    return dict(
        attempts=list(results.values()),
        daily=daily,
        complete=complete,
        ending_equity=float(account.cash) if complete else None,
        exposure_pct=float(100 * account.dollar_time / account.equity_time) if complete else None,
        drawdown_pct=float(100 * account.drawdown) if complete else None,
    )


def simulate(plan, orders, observations):
    """Reserve whole-share budgets in rank/ID order and mark holdings at net liquidation.

    Quotes at the arrival instant cannot fill. Expiry is exclusive. A missing entry or
    exit makes that close and subsequent capital unknown. No entry uses an interpolated
    price, a later cap retest, or another policy's cash. Fees are assessed on slipped prices.
    """
    try:
        with localcontext() as context:
            context.prec = 64
            return _simulate(plan, orders, observations)
    except (TypeError, KeyError, OverflowError, AttributeError) as exc:
        raise ValueError("invalid funded replay input") from exc
