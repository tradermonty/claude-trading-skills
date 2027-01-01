"""Chronological, fully funded long-equity replay for one frozen sizing policy."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, localcontext

ZERO = Decimal(0)


def _d(value):
    return Decimal(str(value))


def _handoff_pct(nav, pct, entry, stop, risk_shares):
    """Encode the exact dollar floor for Position Sizer's float CLI.

    A recurring percentage may round one share low on a boundary. Only adjust
    the CLI encoding, never the internal budget or the executed share count.
    Withhold the handoff if no adjacent float reproduces the risk-only floor.
    """
    if pct <= 0:
        return None
    with localcontext() as context:
        # Mirror fixed-fractional CLI conversion and default Decimal precision.
        context.prec = 28
        account = _d(float(nav))
        distance = _d(float(entry)) - _d(float(stop))
        if distance <= 0:
            return None
        for candidate in (pct, math.nextafter(pct, 0.0), math.nextafter(pct, math.inf)):
            if candidate > 0 and int(account * _d(candidate) / 100 / distance) == risk_shares:
                return candidate
    return None


@dataclass(frozen=True)
class _Costs:
    order: Decimal
    share: Decimal
    slippage: Decimal

    @classmethod
    def from_config(cls, config, factor=1):
        scale = _d(factor)
        return cls(
            _d(config["fee_per_order"]) * scale,
            _d(config["fee_per_share"]) * scale,
            _d(config["slippage_bps"]) * scale / 10000,
        )

    def per_share(self, price):
        return self.share + self.slippage * price

    def charge(self, price, shares):
        return self.order + shares * self.per_share(price) if shares else ZERO


def net_r(signal, config):
    """Label the opportunity at reference size, independent of any account fills."""
    entry, stop, exit_price = map(_d, (signal["entry"], signal["stop"], signal["exit_price"]))
    shares = config["reference_shares"]
    risk = (entry - stop) * shares
    if risk <= 0:
        raise ValueError("reference trade must have positive initial risk")
    costs = _Costs.from_config(config)
    fees = costs.charge(entry, shares) + costs.charge(exit_price, shares)
    return float(((exit_price - entry) * shares - fees) / risk)


@dataclass
class _Position:
    symbol: str
    sector: str
    shares: int
    basis: Decimal
    initial_risk: Decimal
    entry_cost: Decimal
    row: dict


@dataclass
class _Account:
    cash: Decimal
    costs: _Costs
    limits: dict
    prices: dict = field(default_factory=dict)
    book: dict = field(default_factory=dict)
    traded: Decimal = ZERO
    paid: Decimal = ZERO
    heat: Decimal = ZERO

    def exposure(self, **filters):
        return sum(
            (
                position.shares * self.prices[position.symbol]
                for position in self.book.values()
                if all(getattr(position, key) == value for key, value in filters.items())
            ),
            ZERO,
        )

    def nav(self):
        value = self.cash + self.exposure()
        if value <= 0:
            raise ValueError("nonpositive account NAV")
        return value

    def exit(self, signal):
        position = self.book.pop(signal["signal_id"], None)
        if position is None:
            # A hypothetical exit is a label, not an observable mark on another lot.
            return
        price = _d(signal["exit_price"])
        self.prices[position.symbol] = price
        proceeds = price * position.shares
        fee = self.costs.charge(price, position.shares)
        if self.cash + proceeds < fee:
            raise ValueError("exit costs exceed available cash and proceeds")
        self.cash += proceeds - fee
        self.traded += proceeds
        self.paid += fee
        self.heat -= position.initial_risk
        position.row["costs"] = float(position.entry_cost + fee)
        position.row["realized_pnl"] = float(proceeds - fee - position.basis)

    def enter(self, signal, multiplier):
        key, symbol, sector = (
            signal["signal_id"],
            signal["symbol"].upper(),
            signal["sector"].upper(),
        )
        entry, stop = _d(signal["entry"]), _d(signal["stop"])
        self.prices[symbol] = entry
        nav = self.nav()
        distance = entry - stop
        if distance <= 0 or multiplier <= 0:
            raise ValueError("stop distance and risk multiplier must be positive")

        # Keep all caps in dollars until the final floor, even for the remaining
        # open-risk budget which may have a repeating percentage representation.
        capacities = {k: nav * v / 100 for k, v in self.limits.items()}
        requested = capacities["base_risk_pct"] * _d(multiplier)
        budgets = {
            "risk_budget": requested,
            "trade_cap": capacities["max_trade_risk_pct"],
            "open_risk": max(ZERO, capacities["max_open_risk_pct"] - self.heat),
        }
        if signal["blocked"]:
            budgets = {"blocked": ZERO}
        binding = min(budgets, key=budgets.get)
        budget = budgets[binding]
        risk_shares = int(budget // distance)
        position_room = capacities["max_position_pct"] - self.exposure(symbol=symbol)
        sector_room = capacities["max_sector_pct"] - self.exposure(sector=sector)
        cash_room = self.cash - self.costs.order
        share_cost = entry + self.costs.per_share(entry)
        limits = {
            binding: risk_shares,
            "position": int(max(ZERO, position_room) // entry),
            "sector": int(max(ZERO, sector_room) // entry),
            "cash": int(max(ZERO, cash_room) // share_cost),
        }
        binding = min(limits, key=limits.get)
        shares = limits[binding]
        # Hold the current book constant when checking whether the multiplier
        # changed a funded trade after rounding and all applicable caps.
        ceiling = min(
            int(min(budgets.get("open_risk", ZERO), capacities["max_trade_risk_pct"]) // distance),
            limits["cash"],
            limits["sector"],
            limits["position"],
        )
        base_shares = min(int(capacities["base_risk_pct"] // distance), ceiling)
        high_shares = min(int(capacities["base_risk_pct"] * Decimal("1.5") // distance), ceiling)
        initial_risk = shares * distance
        fee = self.costs.charge(entry, shares)
        amount = shares * entry
        if shares and (
            initial_risk > budget
            or amount > min(position_room, sector_room)
            or amount + fee > self.cash
        ):
            raise ValueError("sizing limit exceeded")
        self.cash -= amount + fee
        self.traded += amount
        self.paid += fee
        self.heat += initial_risk
        risk_pct = float(budget * 100 / nav)
        row = {
            "signal_id": key,
            "account_size": float(nav),
            "entry": float(entry),
            "stop": float(stop),
            "requested_risk_pct": float(requested * 100 / nav),
            "risk_pct": risk_pct,
            "handoff_risk_pct": _handoff_pct(nav, risk_pct, entry, stop, risk_shares),
            "risk_shares": risk_shares,
            "rounded_down": budget % distance != 0,
            "shares": shares,
            # Preserve the exact floor inputs for the fixed-multiplier diagnostic.
            "base_risk_dollars": str(capacities["base_risk_pct"]),
            "risk_per_share": str(distance),
            "capacity_shares": ceiling,
            "base_shares_same_book": base_shares,
            "high_shares_same_book": high_shares,
            "initial_risk": float(initial_risk),
            "effective_risk_pct": float(initial_risk * 100 / nav),
            "binding_constraint": binding,
            "cash_after_entry": float(self.cash),
            "costs": 0.0,
            "realized_pnl": 0.0,
        }
        if shares:
            self.book[key] = _Position(symbol, sector, shares, amount + fee, initial_risk, fee, row)
        return row

    def close(self, day, marks):
        for symbol in {position.symbol for position in self.book.values()}:
            mark = marks.get((day, symbol))
            if mark is None or mark <= 0:
                raise ValueError(f"missing or invalid mark for {symbol} on {day}")
            self.prices[symbol] = _d(mark)
        return self.nav()


def _events(signals, sessions):
    days = set(sessions)
    events = defaultdict(list)
    seen = set()
    for signal in signals:
        key, start, end = signal["signal_id"], signal["decision_at"], signal["exit_at"]
        if key in seen or end <= start or start[:10] not in days or end[:10] not in days:
            raise ValueError("duplicate ID or invalid replay dates")
        seen.add(key)
        # At the same instant release capital before entries, then use frozen priority.
        for timestamp, entering in [(start, True), (end, False)]:
            events[timestamp[:10]].append((timestamp, entering, signal["priority"], key, signal))
    return events


def replay(signals, sessions, marks, config, multipliers, cost_factor=1.0):
    """Replay validated signals and canonical (date, uppercase symbol) marks from load_study."""
    events = _events(signals, sessions)
    limits = {
        key: _d(config[key])
        for key in (
            "base_risk_pct",
            "max_trade_risk_pct",
            "max_open_risk_pct",
            "max_position_pct",
            "max_sector_pct",
        )
    }
    with localcontext() as context:
        context.prec = 80
        account = _Account(_d(config["capital"]), _Costs.from_config(config, cost_factor), limits)
        decisions, daily = [], []
        for day in sessions:
            opening = account.nav()
            account.traded = account.paid = ZERO
            peak, peak_pct = account.heat, account.heat * 100 / opening
            peak_exposure = account.exposure() * 100 / opening
            for _, entering, _, key, signal in sorted(events[day]):
                if entering:
                    decisions.append(account.enter(signal, multipliers[key]))
                else:
                    account.exit(signal)
                # Fees and realized losses can raise the ratio even as dollar risk falls.
                nav = account.nav()
                peak = max(peak, account.heat)
                peak_pct = max(peak_pct, account.heat * 100 / nav)
                peak_exposure = max(peak_exposure, account.exposure() * 100 / nav)
            closing = account.close(day, marks)
            daily.append(
                {
                    "date": day,
                    "nav": float(closing),
                    "cash": float(account.cash),
                    "net_return": float(closing / opening - 1),
                    "open_risk": float(peak),
                    "open_risk_pct": float(max(peak_pct, account.heat * 100 / closing)),
                    "exposure_pct": float(account.exposure() * 100 / closing),
                    "peak_exposure_pct": float(
                        max(peak_exposure, account.exposure() * 100 / closing)
                    ),
                    "turnover": float(account.traded / opening),
                    "costs": float(account.paid),
                }
            )
    if account.book or len(decisions) != len(signals):
        raise ValueError("incomplete replay")
    return decisions, daily
