"""Bind Trade Radar v1 ranks or local rule decisions to one ordered market snapshot."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache

STRATEGIES = ("vcp", "rebound", "momentum", "pullback")
_DATA = {"ok", "stale", "missing", "invalid"}
_RESULTS = {
    "ok",
    "excluded",
    "abstained",
    "expired",
    "missing",
    "missing_record",
    "failed",
    "unavailable",
    "timeout",
    "late",
    "rate_limited",
    "partial",
    "malformed",
    "request_budget",
    "token_budget",
}
_ID = (
    "snapshot_id",
    "session_id",
    "run_id",
    "watchlist_revision",
    "as_of",
    "session_close",
    "source",
)


def digest(obj):
    """Match the builder's pre-ID JSON serialization."""
    wire = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(wire.encode()).hexdigest()


def instant(value):
    if not isinstance(value, str):
        raise ValueError("expected a UTC timestamp")
    return _utc(value)


@lru_cache(maxsize=4096)
def _utc(value):
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?Z", value
    ):
        raise ValueError("expected a UTC timestamp in seconds or microseconds")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def stamp(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("expected an aware datetime")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _label(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("expected a nonempty label")
    return value


def _codes(values):
    if not isinstance(values, list):
        raise ValueError("expected a list of codes")
    return [_label(v) for v in values]


def _positive(n):
    if type(n) is not int or not 0 < n <= 2**53 - 1:
        raise ValueError("expected a positive integer")
    return n


def _bounded(value, limit):
    if type(value) not in (float, int) or not 0 <= value <= limit:
        raise ValueError("number outside its allowed range")
    return value


def _header(snap, results):
    adapter = results["adapter"]
    rules = adapter == "rules"
    mode = snap["mode"]
    if results["schema_version"] != "1.0" or adapter not in ("rules", "recorded", "jev"):
        raise ValueError("expected rule decisions or Trade Radar v1 ranks")
    if (
        snap["schema_version"] != "1.0"
        and not (rules and snap["schema_version"] == "rules-1.0")
        or mode not in ("simulation", "observation", "replay")
        or results["scope"] not in ("watchlist", "shortlist")
    ):
        raise ValueError("unsupported market snapshot, mode or scope")
    header = {key: _label(snap[key]) for key in _ID}
    # A recorded observation is always a replay, regardless of its market source.
    effective = "replay" if adapter == "recorded" and mode == "observation" else mode
    header.update(schema_version="1.0", mode=effective, source_mode=mode)
    for k, v in header.items():
        if (k == "snapshot_id" or not rules or k in results) and results[k] != v:
            raise ValueError(f"mismatched {k}")
    for k in ("basis", "feed_coverage"):
        header[k] = _label(snap[k]) if k in snap or not rules else None
        if (k in results or not rules) and results[k] != header[k]:
            raise ValueError(f"mismatched {k}")
    if not rules:
        _check_rank_origin(snap, results)
    header.update(
        adapter=adapter,
        scope=results["scope"],
        published_at=results["published_at"],
        rubric_version=_label(results["rubric_version"]),
    )
    for k in ("model", "template_version", "feature_version", "rubric_id"):
        default = header["rubric_version"] if k == "rubric_id" else "rules"
        header[k] = _label(results.get(k, default) if rules else results[k])
    cutoff, close, published = (
        instant(header[k]) for k in ("as_of", "session_close", "published_at")
    )
    if (
        published < cutoff
        or not header["session_id"] == cutoff.date().isoformat() == close.date().isoformat()
    ):
        raise ValueError("inconsistent session or publication clock")
    return header


def _check_rank_origin(snap, results):
    if results["snapshot_version"] != snap["schema_version"]:
        raise ValueError("mismatched snapshot version")
    for k in ("max_bar_age_s", "max_quote_age_s"):
        if _positive(results[k]) != snap[k]:
            raise ValueError(f"mismatched {k}")
    if results["scope"] == "shortlist":
        _label(results["shortlist_id"])
    elif results["shortlist_id"] is not None:
        raise ValueError("unexpected shortlist identifier")
    if results["usage"]["simulated"] is not (results["adapter"] == "recorded"):
        raise ValueError("inconsistent adapter provenance")


def _flow_windows(snap, flow, cutoff):
    # Only fields projected into #1373 decisions constrain their lifetime.
    # Quote age is inclusive at extraction, trade age is strictly below its window.
    for field, window, names in (
        ("quote", "max_quote_age_s", ("spread_bps",)),
        ("trade", "flow_window_s", ("signed_volume", "unknown_volume", "trades_per_min")),
    ):
        raw = flow.get(field + "_at")
        if raw is None:
            continue
        ts, seen = instant(raw), instant(flow[field + "_received_at"])
        if not instant(snap["session_open"]) <= ts <= seen <= cutoff:
            raise ValueError("inconsistent flow clock")
        age = (cutoff - ts).total_seconds()
        if field == "quote":
            active = flow["quote_status"] == "ok" and age <= snap[window]
        else:
            active = age < snap[window]
        if active and any(flow[name] is not None for name in names):
            yield seen, ts + timedelta(seconds=min(snap[window], 86400))


def _market_window(snap, row, cutoff, close):
    """Reconstruct the ranker's completion and optional flow limits, never adding freshness."""
    if row["status"] in ("missing", "invalid"):
        return None, close
    bars = row["bars"]
    minute = bars["last_1m"]
    start = instant(snap["session_open"])
    last = instant(minute["timestamp"])
    if row["bar_age_s"] != (cutoff - last).total_seconds():
        raise ValueError("inconsistent age of completed bar")
    receipts = []
    for step in (1, 5):
        bar = bars[f"last_{step}m"]
        if step == 5 and bar is None:
            continue
        ts, seen = instant(bar["timestamp"]), instant(bar["received_at"])
        if (
            bar["complete"] is not True
            or not start < ts <= seen <= cutoff
            or (ts - start) % timedelta(minutes=step)
            or not ts <= last < ts + timedelta(minutes=step)
        ):
            raise ValueError("inconsistent completed-bar clock")
        receipts.append(seen)
    expires = min(close, last + timedelta(seconds=min(snap["max_bar_age_s"], 86400)))
    for seen, deadline in _flow_windows(snap, row["flow"] or {}, cutoff):
        receipts.append(seen)
        expires = min(expires, deadline)
    return max(receipts), expires


def _market(snap):
    cutoff, close = instant(snap["as_of"]), instant(snap["session_close"])
    full = snap["schema_version"] == "1.0"
    if full:
        if digest({k: v for k, v in snap.items() if k != "snapshot_id"}) != snap["snapshot_id"]:
            raise ValueError("snapshot digest mismatch")
        start = instant(snap["session_open"])
        if start > cutoff or start >= close or start.date() != close.date():
            raise ValueError("inconsistent session open")
        for field in ("max_bar_age_s", "flow_window_s", "max_quote_age_s"):
            _positive(snap[field])
    if not isinstance(snap["rows"], list) or not snap["rows"]:
        raise ValueError("expected nonempty watchlist")
    market = {}
    for order, row in enumerate(snap["rows"], 1):
        symbol, status = _label(row["symbol"]), row["status"]
        if symbol in market or status not in _DATA:
            raise ValueError("duplicate symbol or invalid data status")
        if full:
            seen, expires = _market_window(snap, row, cutoff, close)
        else:
            seen = instant(row["received_at"]) if row["received_at"] is not None else None
            if (status == "ok" and (seen is None or seen.date() != cutoff.date())) or (
                seen is not None and seen > cutoff
            ):
                raise ValueError("missing or future receipt")
            expires = min(instant(row["expires_at"]), close)
        market[symbol] = (order, status, seen, expires)
    return market


def _cell(raw, info, header, ttl):
    order, data_status, seen, expires = info
    status = raw["status"]
    eligible = raw.get("eligible", status == "ok")
    selected = raw.get("selected", False)
    if (
        status not in _RESULTS
        or type(eligible) is not bool
        or type(selected) is not bool
        or raw.get("data_status", data_status) != data_status
    ):
        raise ValueError("invalid decision status or flags")
    cutoff, published = instant(header["as_of"]), instant(header["published_at"])
    decision = instant(raw.get("decision_at", header["published_at"]))
    if not cutoff <= decision <= published:
        raise ValueError("decision outside publication interval")
    if (
        "received_at" in raw
        and (instant(raw["received_at"]) if raw["received_at"] is not None else None) != seen
    ):
        raise ValueError("decision refers to a different market receipt")
    if "expires_at" in raw:
        expires = min(expires, instant(raw["expires_at"]))
    expires = min(expires, cutoff + timedelta(seconds=ttl))
    evidence = raw.get("evidence", {})
    if not isinstance(evidence, dict):
        raise ValueError("expected evidence by observation code")
    cell = dict(
        symbol=raw["symbol"],
        strategy=raw["strategy"],
        status=status,
        data_status=data_status,
        eligible=eligible,
        selected=selected,
        rank=raw.get("rank"),
        fit=raw.get("fit"),
        confidence=raw.get("confidence"),
        timing=raw.get("timing"),
        candidate_id=_label(raw.get("candidate_id", raw["symbol"])),
        source_rank=_positive(raw.get("source_rank", order)),
        reasons=_codes(raw.get("reasons", [])),
        missing_inputs=_codes(raw.get("missing_inputs", [])),
        evidence={_label(k): _codes(v) for k, v in evidence.items()},
        received_at=stamp(seen) if seen else None,
        decision_at=stamp(decision),
        expires_at=stamp(expires),
    )
    _check_outcome(cell)
    if status == "ok" and (data_status != "ok" or published >= expires):
        failed = "excluded" if data_status in ("missing", "invalid") else "expired"
        cell.update(
            status=failed,
            eligible=False,
            selected=False,
            rank=None,
            fit=None,
            timing=None,
            confidence=None,
        )
        cell["reasons"].append(data_status if data_status != "ok" else "expired_at_publication")
    return cell


def _check_outcome(cell):
    if cell["status"] != "ok":
        if (
            cell["selected"]
            or any(cell[k] is not None for k in ("rank", "fit", "confidence"))
            or cell["timing"] not in (None, "abstain")
        ):
            raise ValueError("unavailable assessment cannot be ranked")
        return
    _bounded(cell["fit"], 100)
    if cell["confidence"] is not None:
        _bounded(cell["confidence"], 1)
    if (
        not cell["eligible"]
        or cell["timing"] not in ("now", "wait", "reject")
        or cell["missing_inputs"]
    ):
        raise ValueError("invalid usable decision")
    if cell["rank"] is not None:
        _positive(cell["rank"])
    if cell["selected"] and (cell["rank"] is None or cell["timing"] != "now"):
        raise ValueError("selection must be ranked and ready")


def _check_rankings(results, cells):
    """Validate #1373 ranks within a strategy, including stable source ties and the top-K gate."""
    limit = _positive(results["top_k"])
    for strategy in STRATEGIES:
        summary = results["rankings"][strategy]
        threshold = _bounded(summary["minimum_fit"], 100)
        members = [c for c in cells if c["strategy"] == strategy]
        qualified = [
            c
            for c in members
            if c["status"] == "ok" and c["timing"] == "now" and c["fit"] >= threshold
        ]
        qualified.sort(key=lambda c: (-c["fit"], c["source_rank"]))
        ranks = {c["symbol"]: i for i, c in enumerate(qualified, 1)}
        if summary["top_k"] != list(ranks)[:limit] or summary["qualified"] != len(ranks):
            raise ValueError("inconsistent ranked summary")
        for c in members:
            rank = ranks.get(c["symbol"])
            if c["rank"] != rank or c["selected"] != (rank is not None and rank <= limit):
                raise ValueError("selection disagrees with ranking")
    coverage = results["coverage"]
    counts = Counter(c["status"] for c in cells)
    if (
        coverage["cells"] != len(cells)
        or coverage["status_counts"] != counts
        or coverage["assessed"] != counts["ok"]
    ):
        raise ValueError("inconsistent coverage")


def _rank_cell(raw, order, scope):
    required = (
        "eligible",
        "data_status",
        "candidate_id",
        "source_rank",
        "selected",
        "received_at",
        "decision_at",
        "expires_at",
        "missing_inputs",
        "reasons",
    )
    if not all(k in raw for k in required):
        raise ValueError("incomplete ranker cell")
    if scope == "watchlist" and (
        raw["candidate_id"] != raw["symbol"] or raw["source_rank"] != order
    ):
        raise ValueError("ranker watchlist identity mismatch")
    if raw["status"] == "ok" and raw.get("confidence") is None:
        raise ValueError("expected ranker confidence")


def _matrix(results, header, market):
    rules = header["adapter"] == "rules"
    ttl = 86400 if rules else min(86400, _positive(results["ttl_s"]))
    if not isinstance(results["matrix"], list):
        raise ValueError("expected a decision matrix")
    pairs, ids, sources = {}, {}, {}
    for raw in results["matrix"]:
        symbol, strategy = key = raw["symbol"], raw["strategy"]
        if symbol not in market or strategy not in STRATEGIES or key in pairs:
            raise ValueError("unknown or duplicate symbol/strategy")
        if not rules:
            _rank_cell(raw, market[symbol][0], results["scope"])
        cell = _cell(raw, market[symbol], header, ttl)
        candidate = cell["candidate_id"]
        identity = candidate, cell["source_rank"]
        if (
            ids.setdefault(candidate, symbol) != symbol
            or sources.setdefault(symbol, identity) != identity
        ):
            raise ValueError("inconsistent candidate identity")
        pairs[key] = cell
    cohort = market if results["scope"] == "watchlist" else sources
    if len(pairs) != len(cohort) * len(STRATEGIES):
        raise ValueError("incomplete matrix for requested scope")
    cells = [pairs[s, st] for s in market if s in cohort for st in STRATEGIES]
    if not rules:
        _check_rankings(results, cells)
    return cells


def normalize(snapshot, decisions):
    """Check the complete cycle before callers modify watched state. No raw rows are retained."""
    try:
        header = _header(snapshot, decisions)
        market = _market(snapshot)
        matrix = _matrix(decisions, header, market)
        # A shortlist can omit a symbol whose feed has independently gone stale.
        clocks = {
            symbol: {
                "status": status,
                "received_at": stamp(seen) if seen else None,
                "expires_at": stamp(deadline),
            }
            for symbol, (_, status, seen, deadline) in market.items()
        }
        return dict(header, symbols=list(market), market=clocks, matrix=matrix)
    except (KeyError, TypeError, OverflowError, AttributeError) as exc:
        raise ValueError("malformed monitor input") from exc
