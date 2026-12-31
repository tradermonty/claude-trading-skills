"""Trade-date accounting and independent close-by-close reconciliation."""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from itertools import islice

from ledger_inputs import MONEY, OPTIONAL, UNITS, require

ZERO = Decimal(0)
CENT = Decimal("0.01")
UNIT = Decimal("0.00000001")


def money(n):
    return n.quantize(CENT, rounding=ROUND_HALF_EVEN)


def finding(day, code, field, ids, expected=None, recorded=None):
    diff = recorded - expected if recorded is not None and expected is not None else None
    return {
        "date": day,
        "code": code,
        "field": field,
        "expected": expected,
        "recorded": recorded,
        "difference": diff,
        "event_ids": sorted(set(ids)),
    }


class Halt(Exception):
    """No defensible continuation of the recorded path."""


class Account:
    def __init__(self, opening):
        self.cash = opening["settled_cash"]
        self.units = {k: v for k, v in opening["positions"].items() if v}
        self.proceeds = self.obligations = self.receivable = ZERO
        self.pending = defaultdict(list)
        self.claims = {}
        self.active = defaultdict(dict)
        self.due = defaultdict(list)
        self.fractions = {}
        self.fraction_ratios = {}
        self.last_position = {}
        self.fraction_sources = {}
        self.last_cash = []
        self.last_nav = None

    @property
    def available(self):
        return self.cash - self.obligations

    def begin(self, day):
        self.day = day
        self.ids = []
        self.fees = self.flow = ZERO
        for eid, side, amount in self.pending.pop(day, []):
            self.ids.append(eid)
            del self.active[side][eid]
            if side == "sell":
                self.proceeds -= amount
                self.cash += amount
            else:
                self.obligations -= amount
                self.cash -= amount
            self.last_cash = [eid]

    def stop(self, code, field, expected=None, recorded=None, related=()):
        raise Halt(
            finding(self.day, code, field, self.ids[-1:] + list(related), expected, recorded)
        )

    def fund(self, cost):
        if cost > self.available:
            self.stop(
                "insufficient_settled_cash", "spendable_cash", cost, self.available, self.last_cash
            )

    def fill(self, e):
        symbol, qty, side = e["instrument"], e["quantity"], e["side"]
        held = self.units.get(symbol, ZERO)
        gross, fee = qty * e["price"], e["fees"]
        if not money(gross):
            self.stop("subcent_notional", "price")
        immediate = e["settlement_date"] == self.day
        if side == "buy":
            amount = money(gross + fee)
            self.fund(amount)
            self.units[symbol] = held + qty
            if immediate:
                self.cash -= amount
            else:
                self.obligations += amount
        else:
            if qty > held:
                self.stop("insufficient_units", "positions." + symbol, qty, held)
            if fee > gross:
                self.stop("fees_exceed_proceeds", "fees", gross, fee)
            amount = money(gross - fee)
            if held == qty:
                del self.units[symbol]
            else:
                self.units[symbol] = held - qty
            if immediate:
                self.cash += amount
            else:
                self.proceeds += amount
        if not immediate:
            self.pending[e["settlement_date"]].append((e["id"], side, amount))
            self.active[side][e["id"]] = None
        self.fees += money(fee)
        self.last_position[symbol] = e["id"]
        self.last_cash = [e["id"]]

    def accrue(self, e):
        symbol, eid = e["instrument"], e["id"]
        held = self.units.get(symbol, ZERO)
        if symbol in self.fractions:
            self.stop("unsupported_overlapping_action", "fractions." + symbol)
        if not held:
            self.stop("no_eligible_units", "positions." + symbol)
        if e["type"] == "dividend":
            amount = money(held * e["per_share"])
            if amount == 0:
                self.stop("zero_entitlement", "dividend_receivable")
            self.receivable += amount
            self.claims[eid] = ("dividend_payment", symbol, amount, e["payment_date"])
            self.active["income"][eid] = None
        else:
            scaled = held * e["numerator"]
            whole = scaled // e["denominator"]
            remainder = scaled % e["denominator"]
            self.last_position[symbol] = eid
            if whole:
                self.units[symbol] = whole
            else:
                del self.units[symbol]
            if not remainder:
                return
            if "payment_date" not in e:
                self.stop("missing_event_field", "payment_date")
            fraction = (remainder / e["denominator"]).quantize(UNIT, rounding=ROUND_HALF_EVEN)
            if not ZERO < fraction < 1:
                self.stop("unrepresentable_fraction", "fractions." + symbol)
            self.fractions[symbol] = fraction
            self.fraction_sources[symbol] = eid
            self.fraction_ratios[symbol] = (remainder, e["denominator"])
            self.claims[eid] = ("cash_in_lieu", symbol, fraction, e["payment_date"])
        self.due[e["payment_date"]].append(eid)

    def pay(self, e):
        source = e["source_id"]
        if source not in self.claims:
            self.stop("unknown_or_paid_claim", "source_id", related=[source])
        kind, symbol, amount, due = self.claims[source]
        if kind != e["type"] or self.day != due:
            self.stop("invalid_payment", "source_id", related=[source])
        if kind == "dividend_payment":
            if e["amount"] != amount:
                self.stop("payment_mismatch", "amount", amount, e["amount"], [source])
            self.receivable -= amount
            del self.active["income"][source]
        else:
            del self.fractions[symbol]
            del self.fraction_sources[symbol]
            del self.fraction_ratios[symbol]
            self.last_position[symbol] = e["id"]
        del self.claims[source]
        self.cash += e["amount"]
        self.ids.append(source)
        self.last_cash = [e["id"], source]

    def apply(self, e):
        kind = e["type"]
        self.ids.append(e["id"])
        if kind == "fill":
            self.fill(e)
        elif kind in ("split", "dividend"):
            self.accrue(e)
        elif kind in ("cash_in_lieu", "dividend_payment"):
            self.pay(e)
        elif kind == "fee":
            self.fund(e["amount"])
            self.fees += e["amount"]
            self.cash -= e["amount"]
            self.last_cash = [e["id"]]
        elif kind == "flow":
            self.fund(-e["amount"])
            self.cash += e["amount"]
            self.flow += e["amount"]
            self.last_cash = [e["id"]]
        else:
            self.stop("unsupported_event", "type")

    def evidence(self, symbol=None, field=None):
        sources = {
            "pending_proceeds": "sell",
            "pending_obligations": "buy",
            "dividend_receivable": "income",
        }
        if field in sources:
            related = self.active[sources[field]]
            if related:
                return list(islice(related, 12))
        if symbol in self.last_position:
            ids = [self.last_position[symbol]]
            if symbol in self.fraction_sources:
                ids.append(self.fraction_sources[symbol])
            return ids
        # An omitted event has no ID. Do not implicate a previous close's cash event.
        ids = self.ids[-12:]
        if field in ("nav", "spendable_cash"):
            for group in self.active.values():
                ids.extend(islice(group, 4))
        return ids

    def close(self, marks, findings):
        for eid in self.due.pop(self.day, ()):
            if eid in self.claims:
                self.stop("missing_payment", self.claims[eid][0], related=[eid])
        values = {}
        for symbol in sorted(self.units.keys() | self.fractions.keys()):
            qty = self.units.get(symbol, ZERO)
            require(qty <= 10**18, "quantity exceeds supported range")
            if marks.get(symbol) is None:
                findings.append(
                    finding(self.day, "missing_mark", "marks." + symbol, self.evidence(symbol))
                )
                values[symbol] = None
            else:
                # Keep the split ratio until valuation, before rounding to cents.
                rem, denominator = self.fraction_ratios.get(symbol, (ZERO, 1))
                values[symbol] = money((qty * denominator + rem) * marks[symbol] / denominator)
        total = nav = pnl = None
        if None not in values.values():
            total = sum(values.values(), ZERO)
            nav = self.available + self.proceeds + self.receivable + total
            if self.last_nav is not None:
                pnl = nav - self.last_nav - self.flow
        self.last_nav = nav
        return {
            "date": self.day,
            "settled_cash": self.cash,
            "pending_proceeds": self.proceeds,
            "pending_obligations": self.obligations,
            "spendable_cash": self.available,
            "dividend_receivable": self.receivable,
            "positions": dict(self.units),
            "fractions": dict(self.fractions),
            "market_values": values,
            "market_value": total,
            "nav": nav,
            "investment_pnl": pnl,
            "external_flow": self.flow,
            "fees": self.fees,
            "event_ids": list(dict.fromkeys(self.ids)),
        }


def compare(account, row, snapshot):
    if snapshot is None:
        return [finding(account.day, "missing_snapshot", "snapshot", account.evidence())]
    issues = []
    for field in UNITS + MONEY + tuple(k for k in OPTIONAL if k in snapshot):
        expected, actual = row[field], snapshot.get(field)
        if actual is None:
            issues.append(
                finding(account.day, "missing_snapshot_field", field, account.evidence(field=field))
            )
        elif field in UNITS or field == "market_values":
            for symbol in sorted(expected.keys() | actual.keys()):
                a, b = expected.get(symbol, ZERO), actual.get(symbol, ZERO)
                if a is not None and a != b:
                    issues.append(
                        finding(
                            account.day,
                            "difference",
                            field + "." + symbol,
                            account.evidence(symbol),
                            a,
                            b,
                        )
                    )
        elif expected is not None and expected != actual:
            issues.append(
                finding(
                    account.day,
                    "difference",
                    field,
                    account.evidence(field=field),
                    expected,
                    actual,
                )
            )
    return issues


def _replay(plan):
    account = Account(plan["opening"])
    ledger, issues = [], []
    cells = 0
    for day in plan["days"]:
        stamp = day["date"]
        if plan["blockers"].get(stamp):
            for code, field, ids in sorted(plan["blockers"][stamp]):
                issues.append(finding(stamp, code, field, ids))
            break
        account.begin(stamp)
        start = len(issues)
        try:
            for event in plan["batches"].get(stamp, ()):
                account.apply(event)
            cells += len(account.units) + len(account.fractions)
            require(cells <= 500000, "too many daily instrument balances")
            row = account.close(day["marks"], issues)
        except Halt as error:
            issues.append(error.args[0])
            break
        issues.extend(compare(account, row, day.get("snapshot")))
        require(len(issues) <= 50000, "too many findings")
        row["status"] = _status(issues[start:])
        ledger.append(row)
    return ledger, issues


def _status(issues):
    if not issues:
        return "MATCH"
    if any(i["code"] != "difference" for i in issues):
        return "UNVERIFIED"
    return "MISMATCH"


def reconcile(plan):
    with localcontext() as ctx:
        ctx.prec = 96
        ledger, issues = _replay(plan)
    first = next((f for f in issues if f["code"] == "difference"), None)
    info = {
        "currency": plan["currency"],
        "manifest_sha256": plan["manifest_sha256"],
        "research_only": True,
        "status": _status(issues),
    }
    report = {
        "schema": "ledger_report/1.0",
        **info,
        "scheduled_days": len(plan["days"]),
        "reconstructed_days": len(ledger),
        "first_finding": issues[0] if issues else None,
        "first_divergence": first,
        "findings": issues,
    }
    return {"schema": "daily_ledger/1.0", **info, "days": ledger}, report
