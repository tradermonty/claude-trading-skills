"""Trade Radar snapshots from a session-scoped, append-only observation history."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
from statistics import median

from radar_flow import flow_features
from radar_inputs import instant, iso, plan_at_open, validate, visible_events


def _bar(parts, complete):
    return {
        "timestamp": iso(parts[-1]["timestamp"]),
        "received_at": iso(max(x["received_at"] for x in parts)),
        "complete": complete,
        "open": parts[0]["open"],
        "high": max(x["high"] for x in parts),
        "low": min(x["low"] for x in parts),
        "close": parts[-1]["close"],
        "volume": sum(x["volume"] for x in parts),
    }


class _Series:
    """Reusable resolved observations for a single symbol at a forward cutoff."""

    def __init__(self):
        self.count = 0
        self.cutoff = None
        self.ids = set()
        self.closed = []
        self.history = {}
        self.partial = None
        self.seen = set()
        self.flow = []
        self.high = None
        self.low = None
        self.volume = 0
        self.weighted = 0

    def extend(self, events, start):
        for event in events:
            self.ids.add(event["id"])
            if event["type"] != "bar":
                self.flow.append(event)
                continue
            ts = event["timestamp"]
            if ts in self.seen:
                raise ValueError("multiple observations for a bar timestamp")
            self.seen.add(ts)
            if event["complete"] != (not (ts.second or ts.microsecond)):
                raise ValueError("invalid bar boundary")
            if ts < start:
                if event["complete"]:
                    self.history[ts] = event["volume"]
            elif event["complete"]:
                if ts != start + timedelta(minutes=len(self.closed) + 1):
                    raise ValueError("gap or duplicate in completed path")
                self.closed.append(event)
                self.high = event["high"] if self.high is None else max(self.high, event["high"])
                self.low = event["low"] if self.low is None else min(self.low, event["low"])
                self.volume += event["volume"]
                self.weighted += (event["high"] + event["low"] + event["close"]) * event["volume"]
            elif self.partial is None or ts > self.partial["timestamp"]:
                self.partial = event


def _windows(series, start, cutoff):
    """Only a current partial contributes to the unfinished windows."""
    closed, partial = series.closed, series.partial
    current = cutoff.replace(second=0, microsecond=0)
    if partial and partial["timestamp"].replace(second=0, microsecond=0) != current:
        partial = None
    if partial and current != start + timedelta(minutes=len(closed)):
        raise ValueError("gap before partial")
    n = len(closed) // 5 * 5
    tail = closed[n:] + ([partial] if partial else [])
    return {
        "last_1m": _bar(closed[-1:], True) if closed else None,
        "last_5m": _bar(closed[n - 5 : n], True) if n else None,
        "partial_1m": _bar([partial], False) if partial else None,
        "partial_5m": _bar(tail, False) if tail else None,
    }


def _features(series, prior_opens, start, plan):
    bars = series.closed
    p0 = bars[0]["open"]
    last = bars[-1]["close"]
    high, low = series.high, series.low
    offset = bars[-1]["timestamp"] - start
    refs = [series.history.get(t + offset) for t in prior_opens]
    normal = median(refs) if refs and None not in refs else None
    pivot = plan.get("pivot") if plan else None
    return {
        "last": last,
        "path": [b["close"] for b in bars[-5:]],
        "high": high,
        "low": low,
        "range_pct": (high - low) * 100 / p0,
        "return_pct": (last / p0 - 1) * 100,
        "pivot_distance_pct": (last / pivot - 1) * 100 if pivot else None,
        "vwap": series.weighted / (3 * series.volume) if series.volume else None,
        "rvol": bars[-1]["volume"] / normal if normal else None,
        "relative_return_pct": None,
    }


def _relative(row, benchmark):
    if (
        row["status"] == benchmark["status"] == "ok"
        and row["bars"]["last_1m"]["timestamp"] == benchmark["bars"]["last_1m"]["timestamp"]
    ):
        row["features"]["relative_return_pct"] = (
            row["features"]["return_pct"] - benchmark["features"]["return_pct"]
        )
    else:
        row["issues"].append("benchmark_unavailable")


class SnapshotBuilder:
    """One run/session. Ingest additional data, then request any in-session cutoff."""

    def __init__(self, config):
        self.cfg = deepcopy({k: v for k, v in config.items() if k != "events"})
        self.days = validate(self.cfg)
        self.start, self.end, _ = self.days[self.cfg["session_id"]]
        self.previous_close = max(
            (end for _, end, _ in self.days.values() if end < self.start), default=None
        )
        full = sorted(
            start for start, _, is_full in self.days.values() if is_full and start < self.start
        )
        n = self.cfg["rvol_sessions"]
        self.prior = full[-n:] if len(full) >= n else []
        self.symbols = set(self.cfg["watchlist"])
        if self.cfg.get("benchmark"):
            self.symbols.add(self.cfg["benchmark"])
        self.events = defaultdict(list)
        self._cache = {}

    def update(self, events):
        """Validate routing before committing a batch. Defer event values until visible."""
        batch = []
        for raw in events:
            if not isinstance(raw, dict) or raw.get("symbol") not in self.symbols:
                raise ValueError("event requires a watchlist or benchmark symbol")
            try:
                received = instant(raw.get("received_at"))
            except (ValueError, OverflowError, TypeError):
                received = None
            batch.append((raw["symbol"], received, deepcopy(raw)))
        for symbol, received, raw in batch:
            self.events[symbol].append((received, raw))

    def _resolve(self, symbol, cutoff):
        """Extend append-only series. Rebuild on rewind or any repeated event ID."""
        records = self.events[symbol]
        # Remove before mutating so an invalid append cannot poison the next snapshot.
        previous = self._cache.pop(symbol, None)
        if previous and previous.cutoff > cutoff:
            previous = None
        pending = records[previous.count :] if previous else records
        # A repeated ID may repair a previously invalid revision. Resolve the
        # complete history together, even if the incoming revision is older.
        if previous and any(
            isinstance(raw.get("id"), str) and raw["id"] in previous.ids for _, raw in pending
        ):
            previous = None
            pending = records
        series = previous or _Series()
        series.extend(visible_events(pending, cutoff, self.cfg, self.days), self.start)
        if all(receipt <= cutoff for receipt, _ in pending):
            series.count = len(records)
            series.cutoff = cutoff
            self._cache[symbol] = series
        return series

    def _row(self, symbol, cutoff):
        cfg = self.cfg
        row = {
            "symbol": symbol,
            "status": "invalid",
            "issues": [],
            "plan": None,
            "bars": None,
            "features": None,
            "flow": None,
            "bar_age_s": None,
        }
        try:
            plan = (
                plan_at_open(cfg["plans"][symbol], self.start, self.previous_close)
                if symbol in cfg.get("plans", {})
                else None
            )
            series = self._resolve(symbol, cutoff)
            closed = series.closed
            windows = _windows(series, self.start, cutoff)
            flow = flow_features(
                series.flow, cutoff, cfg["max_quote_age_s"], cfg["flow_window_s"], self.start
            )
            row.update(plan=plan, bars=windows, flow=flow)
            if not closed:
                row.update(status="missing", issues=["no_completed_bar"])
                return row
            age = (cutoff - closed[-1]["timestamp"]).total_seconds()
            features = _features(series, self.prior, self.start, plan)
            if features["rvol"] is None:
                row["issues"].append("rvol_unavailable")
            if features["vwap"] is None:
                row["issues"].append("zero_volume")
            stale = age > cfg["max_bar_age_s"] or cutoff > self.end
            if stale:
                row["issues"].append("session_closed" if cutoff > self.end else "old_bar")
            row.update(status="stale" if stale else "ok", features=features, bar_age_s=age)
        except (ValueError, KeyError, TypeError, OverflowError):
            row["issues"].append("invalid_observation_or_plan")
        return row

    def snapshot(self, as_of):
        ts = instant(as_of)
        if ts < self.start or ts.date() != self.end.date():
            raise ValueError("cutoff must be on the selected session date at or after open")
        cfg = self.cfg
        rows = [self._row(s, ts) for s in cfg["watchlist"]]
        if cfg.get("benchmark"):
            benchmark = self._row(cfg["benchmark"], ts)
            for row in rows:
                if row["status"] == "ok":
                    _relative(row, benchmark)
        result = {
            k: cfg[k]
            for k in (
                "schema_version",
                "mode",
                "run_id",
                "watchlist_revision",
                "session_id",
                "basis",
                "source",
                "feed_coverage",
                "max_bar_age_s",
                "max_quote_age_s",
                "flow_window_s",
                "rvol_sessions",
            )
        }
        result.update(
            as_of=iso(ts),
            session_open=iso(self.start),
            session_close=iso(self.end),
            benchmark=cfg.get("benchmark"),
            rows=rows,
            coverage={
                key: sum(r["status"] == key for r in rows)
                for key in ("ok", "missing", "stale", "invalid")
            },
        )
        encoded = json.dumps(
            result, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
        result["snapshot_id"] = hashlib.sha256(encoded).hexdigest()
        return result


def build_snapshot(payload, as_of=None):
    builder = SnapshotBuilder(payload)
    if not isinstance(payload["events"], list):
        raise ValueError("events must be a JSON array")
    builder.update(payload["events"])
    return builder.snapshot(payload["as_of"] if as_of is None else as_of)
