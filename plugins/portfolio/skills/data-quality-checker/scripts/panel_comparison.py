"""Index and reconcile dated research panels without selecting a reference provider."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any

import check_research_panel as gate
from research_panel_checks import Options, terminal_outcome_kind
from research_panel_io import (
    PRICE_ADJUSTMENTS,
    FindingSet,
    load_panel,
    parse_date,
    parse_number,
    parse_timestamp,
)


def _label(value: Any) -> str | None:
    if not isinstance(value, str) or value.strip().casefold() in {
        "",
        "unknown",
        "n/a",
        "none",
        "unspecified",
        "not disclosed",
    }:
        return None
    return value.strip()


def _number(value: str) -> Decimal | None:
    # Keep the panel's finite-number syntax, then use decimal arithmetic at the tolerance boundary.
    if parse_number(value)[1] or len(value) > 64:
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if -308 <= number.adjusted() <= 308 else None


def tolerance(value: Any) -> Decimal:
    number = _number(str(value))
    if number is None or number < 0:
        raise gate.PanelInputError("tolerances must be finite non-negative numbers")
    return number


class Snapshot:
    """Load once so the panel hashes describe exactly the rows being compared."""

    def __init__(self, path, index):
        manifest, raw = gate.load_manifest(path)
        findings = FindingSet()
        panel = load_panel(manifest, path, raw, findings)
        report = gate.check_loaded_panel(panel, findings, Options())
        if not panel.decl_ok:
            raise gate.PanelInputError(f"invalid research_panel declarations in snapshot {index}")
        self.index = index
        self.panel = panel
        self.sessions = {d for d in panel.calendar or [] if panel.period[0] <= d <= panel.period[1]}
        self.master_counts = Counter(r["security_id"] for r in panel.master_rows or [])
        self.bars = defaultdict(list)
        times = []
        for row in panel.observations or []:
            if row["date"] in self.sessions:
                self.bars[row["date"], row["security_id"]].append(row)
                stamp = parse_timestamp(row.get(panel.availability_column), panel.tz)
                if stamp:
                    times.append(stamp)
        self.members = Counter()
        for sid, intervals in (panel.roster or {}).items():
            for day in self.sessions:
                count = sum(iv.contains(day) for iv in intervals)
                if count:
                    self.members[day, sid] = count
        self.keys = self.members.keys() | self.bars.keys()
        source = manifest["source"]
        actions = manifest["corporate_actions"]
        self.adjustment = actions["price_adjustment"]
        self.adjusted_basis = (
            self.adjustment if self.adjustment != "raw" else actions.get("adjusted_close_basis")
        )
        if self.adjusted_basis not in PRICE_ADJUSTMENTS[1:]:
            self.adjusted_basis = None
        currency = _label(source.get("currency")) or ""
        self.currency = (
            currency
            if re.fullmatch("[A-Z]{3}", currency) and currency not in {"XXX", "UNK"}
            else None
        )
        self.upstream = _label(source.get("upstream"))
        self.info = {
            "index": index,
            "provider": source["provider"],
            "dataset": source["dataset"],
            "upstream": self.upstream,
            "retrieved_at": source["retrieved_at"],
            "period": manifest["period"],
            "universe": manifest["universe"]["name"],
            "as_of_clock": manifest["as_of_clock"],
            "availability": {
                "earliest": min(times).isoformat() if times else None,
                "latest": max(times).isoformat() if times else None,
                "timestamped_rows": len(times),
            },
            "calendar": _label(source.get("calendar")),
            "sessions": len(self.sessions),
            "observation_keys": len(self.bars),
            "membership_keys": len(self.members),
            "currency": self.currency,
            "corporate_actions": actions,
            **{
                k: report[k]
                for k in (
                    "inputs",
                    "status",
                    "gate_flags",
                    "blocking_reasons",
                    "check_hash",
                    "checker_version",
                )
            },
        }

    def master(self, sid):
        if self.master_counts[sid] != 1:
            return {}
        return self.panel.master[sid]

    def expects_bar(self, key):
        # The roster may use the next session as the effective removal date.
        last = self.master(key[1]).get("delisting_date")
        return self.members[key] > 0 and (last is None or key[0] <= last)

    def terminal_event(self, sid):
        master = self.master(sid)
        start, end = self.panel.period
        day = master.get("delisting_date")
        intervals = (self.panel.roster or {}).get(sid, ())
        if day and start <= day <= end:
            return day, "delisting", master["terminal_outcome"] or None
        if intervals and all(iv.end for iv in intervals):
            last = max(iv.end for iv in intervals)
            if start <= last < end:
                # A later delisting does not supersede an in-period membership exit.
                return last, "exit", master.get("terminal_outcome") or None
        return None, None, None

    def context(self, key):
        rows = self.bars.get(key, ())
        row = rows[0] if len(rows) == 1 else {}
        return {
            "symbol": row.get("symbol") or self.master(key[1]).get("symbol"),
            "available_at": row.get(self.panel.availability_column) or None,
        }

    def prices(self, row):
        prefix = "raw" if self.adjustment == "raw" else "adjusted"
        prices = {f"{prefix}_{field}": row[field] for field in ("open", "high", "low", "close")}
        other = "adjusted_close" if prefix == "raw" else "raw_close"
        prices[other] = row.get(other) or None
        return prices


def _provenance(left, right):
    if not left.upstream or not right.upstream:
        return "unknown"
    names = [" ".join(s.casefold().split()) for s in (left.upstream, right.upstream)]
    return "shared" if names[0] == names[1] else "distinct_declared"


class Pair:
    """Count each field once per eligible key, even when neither file supplies it."""

    def __init__(self, left: Snapshot, right: Snapshot, abs_tol: Decimal, rel_tol: Decimal):
        self.sides = left, right
        self.abs_tol = abs_tol
        self.rel_tol = rel_tol
        self.rows = []
        self.fields = defaultdict(Counter)
        self.key_issues = Counter()
        self.incompatible = set()
        self.aligned = 0
        self.same_currency = bool(left.currency and left.currency == right.currency)
        self.same_adjustment = bool(
            left.adjusted_basis and left.adjusted_basis == right.adjusted_basis
        )
        self.same_clock = all(
            left.info["as_of_clock"][k] == right.info["as_of_clock"][k]
            for k in ("timezone", "observation_time")
        )

    def record(self, key, field, kind, values, **details):
        if field in {"date", "security_id", "observation"}:
            self.key_issues[kind] += 1
        else:
            self.fields[field][kind] += 1
        if kind == "incompatible_basis":
            # A pair-wide declaration mismatch is not a dated price divergence.
            self.incompatible.add(field)
            return
        if kind in {"exact", "within_tolerance", "unavailable", "no_event"}:
            return
        self.rows.append(
            {
                "date": key[0].isoformat(),
                "security_id": key[1],
                "field": field,
                "kind": kind,
                "left": values[0],
                "right": values[1],
                "context": [s.context(key) for s in self.sides],
                **details,
            }
        )

    def numeric(self, key, field, values, *, compatible=True, positive=True):
        if not any(values):
            kind = "missing" if any(v is not None for v in values) else "unavailable"
            return self.record(key, field, kind, values)
        if not all(values):
            return self.record(key, field, "missing", values)
        if not compatible:
            return self.record(key, field, "incompatible_basis", values)
        numbers = [_number(v) for v in values]
        if any(n is None or (positive and n <= 0) for n in numbers):
            return self.record(key, field, "invalid", values)
        delta = abs(numbers[0] - numbers[1])
        scale = max(map(abs, numbers))
        if not delta:
            self.record(key, field, "exact", values)
        elif field not in {"terminal_outcome", "split_factor"} and delta <= max(
            self.abs_tol, self.rel_tol * scale
        ):
            self.record(key, field, "within_tolerance", values)
        else:
            self.record(
                key,
                field,
                "different",
                values,
                absolute_difference=str(delta),
                relative_difference=str(delta / scale),
            )

    def categorical(self, key, field, values):
        if not all(v is not None and v != "" for v in values):
            kind = "missing"
        else:
            kind = "exact" if values[0] == values[1] else "different"
        self.record(key, field, kind, values)

    def compare_bars(self, key, bars):
        self.aligned += 1
        symbols = [r.get("symbol") for r in bars]
        if any(symbols):
            self.categorical(key, "symbol", symbols)
        prices = [s.prices(r) for s, r in zip(self.sides, bars)]
        for field in sorted(prices[0].keys() | prices[1].keys()):
            compatible = (
                self.same_currency
                and self.same_clock
                and (field.startswith("raw_") or self.same_adjustment)
            )
            values = [p.get(field) for p in prices]
            # Only closes have a counterpart on both schemas. Do not report the
            # other basis's open/high/low as gaps in the provider's data.
            if (
                self.sides[0].adjustment != self.sides[1].adjustment
                and (not compatible or not field.endswith("_close"))
                and None in values
                and any(values)
            ):
                self.record(key, field, "incompatible_basis", values)
            else:
                self.numeric(key, field, values, compatible=compatible)
        self.compare_actions(key, bars)

    def compare_actions(self, key, bars):
        dividend = any(r.get("dividend_amount") or r.get("dividend_ex_date") for r in bars)
        for field in ("split_factor", "dividend_amount", "dividend_ex_date"):
            values = [r.get(field) for r in bars]
            if not any(values):
                kind = "no_event" if all(field in r for r in bars) else "unavailable"
                if field.startswith("dividend_") and dividend:
                    kind = "missing"
                self.record(key, field, kind, values)
            elif field == "dividend_ex_date":
                if any(v and not parse_date(v) for v in values):
                    self.record(key, field, "invalid", values)
                else:
                    self.categorical(key, field, values)
            else:
                self.numeric(
                    key, field, values, compatible=field == "split_factor" or self.same_currency
                )

    def align(self, key):
        day, sid = key
        sessions = [day in s.sessions for s in self.sides]
        masters = [s.master_counts[sid] for s in self.sides]
        members = [s.members[key] for s in self.sides]
        bars = [s.bars.get(key, ()) for s in self.sides]
        counts = [len(group) for group in bars]
        if not all(sessions):
            self.record(key, "date", "unmatched_session", sessions)
        if 0 in masters:
            self.record(key, "security_id", "unmatched_security", masters)
        if max(masters) > 1 or max(members) > 1:
            self.record(
                key, "security_id", "ambiguous_identity", masters, membership_counts=members
            )
        if max(counts) > 1:
            self.record(key, "observation", "duplicate_observation", counts)
        missing = [s.expects_bar(key) and not rows for s, rows in zip(self.sides, bars)]
        if any(missing):
            self.record(key, "observation", "missing_observation", counts, missing=missing)
        if not all(sessions) or masters != [1, 1] or max(members) > 1:
            return
        if all(s.panel.roster is not None for s in self.sides):
            self.categorical(key, "membership", [bool(v) for v in members])
        if counts == [1, 1]:
            self.compare_bars(key, [group[0] for group in bars])
        elif 0 in counts and max(counts) and not any(missing):
            self.record(key, "observation", "unmatched_observation", counts)

    def terminal(self, sid):
        # A terminal return belongs to one event, not to every session preceding it.
        if any(s.master_counts[sid] > 1 for s in self.sides):
            return
        events = [s.terminal_event(sid) for s in self.sides]
        dates = [day for day, _, _ in events if day]
        if not dates:
            return
        key = min(dates), sid
        if any(kind == "delisting" for _, kind, _ in events):
            self.categorical(
                key,
                "delisting_date",
                [day.isoformat() if kind == "delisting" else None for day, kind, _ in events],
            )
        outcomes = [value for _, _, value in events]
        if all(outcomes) and events[0][:2] != events[1][:2]:
            self.record(key, "terminal_outcome", "unmatched_event", outcomes)
            return
        kinds = [terminal_outcome_kind(v) for v in outcomes]
        if not all(outcomes):
            self.record(key, "terminal_outcome", "missing", outcomes)
        elif None in kinds:
            self.record(key, "terminal_outcome", "invalid", outcomes)
        elif kinds == ["numeric", "numeric"]:
            self.numeric(key, "terminal_outcome", outcomes, positive=False)
        else:
            self.categorical(key, "terminal_outcome", [v.lower() for v in outcomes])

    def reconcile(self):
        left, right = self.sides
        keys = left.keys | right.keys
        for key in sorted(keys):
            self.align(key)
        for sid in sorted({sid for _, sid in keys}):
            self.terminal(sid)
        self.rows.sort(key=lambda r: (r["date"], r["security_id"], r["field"], r["kind"]))
        largest = {}
        for row in self.rows:
            if "absolute_difference" in row:
                field = row["field"]
                if field not in largest or Decimal(row["absolute_difference"]) > Decimal(
                    largest[field]["absolute_difference"]
                ):
                    largest[field] = row
        return {
            "snapshots": [left.index, right.index],
            "upstream": _provenance(left, right),
            "independent_corroboration": False,
            "coverage": {
                "union_keys": len(keys),
                "aligned_observations": self.aligned,
                "union_sessions": len(left.sessions | right.sessions),
                "common_sessions": len(left.sessions & right.sessions),
            },
            "key_issues": dict(self.key_issues),
            "incompatible_fields": sorted(self.incompatible),
            "fields": {
                name: {"eligible": sum(counts.values()), **counts}
                for name, counts in self.fields.items()
            },
            "affected_sessions": sorted({r["date"] for r in self.rows}),
            "first_divergence": self.rows[0] if self.rows else None,
            "largest_differences": largest,
            "discrepancies": self.rows,
        }
