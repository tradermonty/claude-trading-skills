"""Read local Trade Radar v1 exports and retain the full pre-assessment universe."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

from judgment_plan import UNAVAILABLE, fingerprint, stamp, validate
from judgment_plan import instant as _utc
from judgment_plan import label as _label

STRATEGIES = ("vcp", "rebound", "momentum", "pullback")
VERSIONS = ("model", "rubric_id", "feature_version", "template_version")
IDENTITY = (
    "schema_version",
    "snapshot_id",
    "session_id",
    "session_close",
    "run_id",
    "watchlist_revision",
    "as_of",
    "source",
    "basis",
    "feed_coverage",
)
OUTCOMES = UNAVAILABLE | {"ok", "excluded", "abstained"}


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _finite(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def parse_json(text):
    """Reject duplicate keys and nonfinite numbers in all replay inputs."""
    return json.loads(text, object_pairs_hook=_unique, parse_float=_finite, parse_constant=_finite)


def _digest(obj):
    return fingerprint(obj).split(":", 1)[1]


def _local(root, name):
    path = Path(_label(name))
    if path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise ValueError("expected relative file path")
    target = (root / path).resolve()
    if root not in target.parents or not target.is_file():
        raise ValueError("expected a local file under manifest directory")
    return target


def _read(root, name):
    return parse_json(_local(root, name).read_text(encoding="utf-8"))


def _positive(n):
    if type(n) is not int or not 0 < n <= 2**53 - 1:
        raise ValueError("expected a positive integer")
    return n


def _number(n, low=0, high=math.inf):
    if type(n) not in (float, int) or not low <= n <= high:
        raise ValueError("number outside its allowed range")
    return n


def _origin(snap, ranks, plan):
    if _digest({k: v for k, v in snap.items() if k != "snapshot_id"}) != snap["snapshot_id"]:
        raise ValueError("snapshot digest mismatch")
    if snap["schema_version"] != "1.0" or ranks["snapshot_version"] != "1.0":
        raise ValueError("expected version 1.0")
    if any(_label(snap[k]) != ranks[k] for k in IDENTITY):
        raise ValueError("ranking and snapshot identity mismatch")
    for k in ("max_bar_age_s", "max_quote_age_s"):
        if _positive(ranks[k]) != _positive(snap[k]):
            raise ValueError(f"mismatched {k}")
    _positive(snap["flow_window_s"])
    source, adapter = snap["mode"], ranks["adapter"]
    if adapter not in ("recorded", "jev") or source not in ("simulation", "observation", "replay"):
        raise ValueError("unsupported adapter or data mode")
    offline = adapter == "recorded"
    effective = "replay" if offline and source == "observation" else source
    mode = {"simulation": "simulation", "replay": "retrospective", "observation": "recorded"}
    if (
        ranks["usage"]["simulated"] is not offline
        or ranks["mode"] != effective
        or source != ranks["source_mode"]
        or plan["mode"] != mode[effective]
    ):
        raise ValueError("cannot relabel simulation, replay or observed judgments")
    if plan["versions"]["features"] != "range-position-v1" or any(
        _label(ranks[k]) != plan["versions"][k] for k in VERSIONS
    ):
        raise ValueError("version mismatch")
    if ranks["rankings"][plan["strategy"]]["minimum_fit"] != plan["min_fit"]:
        raise ValueError("minimum fit mismatch")
    start, cutoff, end = (_utc(snap[k]) for k in ("session_open", "as_of", "session_close"))
    session = next((s for s in plan["sessions"] if s["session_id"] == snap["session_id"]), None)
    if (
        session is None
        or start != _utc(session["open"])
        or end != _utc(session["close"])
        or snap["session_id"] != cutoff.date().isoformat()
        or not start <= cutoff < end
        or cutoff > _utc(ranks["published_at"])
    ):
        raise ValueError("session or publication time mismatch")
    duration = ranks["dispatch_ms"]
    if type(duration) is not int or duration < 0:
        raise ValueError("invalid dispatch delay")
    ready = cutoff + timedelta(milliseconds=duration)
    published = _utc(ranks["published_at"])
    if published < ready or (effective != "observation" and published != ready):
        raise ValueError("publication clock disagrees with dispatch delay")
    symbols = [r["symbol"] for r in snap["rows"]]
    if symbols != plan["watchlist"] or not symbols or len(set(symbols)) != len(symbols):
        raise ValueError("expected full ordered watchlist")
    keys = (
        IDENTITY
        + VERSIONS
        + ("mode", "source_mode", "adapter", "rubric_version", "scope", "published_at")
    )
    return {k: _label(ranks[k]) for k in keys}


def _window(snap, row):
    """Reconstruct completion times and freshness of only the inputs #1373 projected."""
    start, cutoff, close = (_utc(snap[k]) for k in ("session_open", "as_of", "session_close"))
    if row["status"] in ("invalid", "missing"):
        return None, close
    if row["status"] not in ("ok", "stale"):
        raise ValueError("unknown market status")
    last = _utc(row["bars"]["last_1m"]["timestamp"])
    if row["bar_age_s"] != (cutoff - last).total_seconds():
        raise ValueError("inconsistent age of completed bar")
    receipts = []
    for step in (1, 5):
        bar = row["bars"][f"last_{step}m"]
        if step == 5 and bar is None:
            continue
        ts, seen = _utc(bar["timestamp"]), _utc(bar["received_at"])
        if (
            bar["complete"] is not True
            or not start < ts <= seen <= cutoff
            or (ts - start) % timedelta(minutes=step)
            or not ts <= last < ts + timedelta(minutes=step)
        ):
            raise ValueError("invalid completed-bar clock")
        receipts.append(seen)
    expires = min(close, last + timedelta(seconds=min(snap["max_bar_age_s"], 86400)))
    flow = row["flow"] or {}
    for kind, window, names in (
        ("quote", "max_quote_age_s", ("spread_bps",)),
        ("trade", "flow_window_s", ("signed_volume", "unknown_volume", "trades_per_min")),
    ):
        if flow.get(kind + "_at") is None:
            continue
        ts, seen = _utc(flow[kind + "_at"]), _utc(flow[kind + "_received_at"])
        if not start <= ts <= seen <= cutoff:
            raise ValueError("inconsistent flow clock")
        age = (cutoff - ts).total_seconds()
        active = (
            (flow["quote_status"] == "ok" and age <= snap[window])
            if kind == "quote"
            else age < snap[window]
        )
        if active and any(flow[name] is not None for name in names):
            receipts.append(seen)
            expires = min(expires, ts + timedelta(seconds=min(snap[window], 86400)))
    return max(receipts), expires


def _validate_cell(cell, row, window, ranks, source):
    """Check the raw decision and identify expiry due solely to a late start."""
    status = cell["status"]
    if (
        status not in OUTCOMES
        or cell["data_status"] != row["status"]
        or type(cell["eligible"]) is not bool
        or type(cell["selected"]) is not bool
        or not isinstance(cell["reasons"], list)
        or not isinstance(cell["missing_inputs"], list)
    ):
        raise ValueError("invalid decision or market status")
    for reason in cell["reasons"] + cell["missing_inputs"]:
        _label(reason)
    published, cutoff = _utc(ranks["published_at"]), _utc(ranks["as_of"])
    seen, deadline = window
    if (
        not cutoff <= _utc(cell["decision_at"]) <= published
        or (_utc(cell["received_at"]) if cell["received_at"] else None) != seen
    ):
        raise ValueError("inconsistent decision or receipt clock")
    deadline = min(deadline, cutoff + timedelta(seconds=_positive(ranks["ttl_s"])))
    expires = _utc(cell["expires_at"])
    _positive(cell["source_rank"])
    _label(cell["candidate_id"])
    blocked = []
    if source is not None:
        if any(source[k] != cell[k] for k in ("candidate_id", "source_rank")):
            raise ValueError("candidate identity mismatch")
        if "plan_expires_at" in source:
            deadline = min(deadline, _utc(source["plan_expires_at"]))
        blocked = source.get("exclusions", []) + source.get("strategy_exclusions", {}).get(
            cell["strategy"], []
        )
        if expires != deadline or (
            blocked and (status != "excluded" or not set(blocked) <= set(cell["reasons"]))
        ):
            raise ValueError("inconsistent plan expiry or exclusions")
    if expires > deadline:
        raise ValueError("decision outlives source")
    if status == "excluded":
        if cell["eligible"] or not cell["reasons"]:
            raise ValueError("invalid excluded cell")
    elif (
        row["status"] != "ok"
        or expires <= cutoff
        or cell["eligible"] != (published < expires)
        or (published >= expires and "expired_at_publication" not in cell["reasons"])
    ):
        raise ValueError("invalid pre-assessment eligibility or expiry")
    if status == "ok":
        _number(cell["fit"], 0, 100)
        _number(cell["confidence"], 0, 1)
        if (
            not cell["eligible"]
            or cell["timing"] not in ("now", "wait", "reject")
            or cell["missing_inputs"]
        ):
            raise ValueError("invalid assessment")
    elif (
        cell["selected"]
        or any(cell[k] is not None for k in ("rank", "fit", "confidence"))
        or cell["timing"] not in (None, "abstain")
    ):
        raise ValueError("unavailable assessment cannot be ranked")
    # At startup the ranker reports expiry as an exclusion. A supplied
    # screening rule with the same label must still exclude all arms.
    return (
        status == "excluded"
        and row["status"] == "ok"
        and cell["reasons"] == ["expired"]
        and not blocked
        and not cell["missing_inputs"]
        and cutoff < expires <= _utc(cell["decision_at"])
    )


def _rankings(ranks, matrix):
    limit = _positive(ranks["top_k"])
    for strategy in STRATEGIES:
        summary = ranks["rankings"][strategy]
        threshold = _number(summary["minimum_fit"], 0, 100)
        source = sorted(
            (c for c in matrix if c["strategy"] == strategy and c["eligible"]),
            key=lambda c: c["source_rank"],
        )
        qualified = sorted(
            (
                c
                for c in source
                if c["status"] == "ok" and c["timing"] == "now" and c["fit"] >= threshold
            ),
            key=lambda c: -c["fit"],
        )
        positions = {c["symbol"]: i for i, c in enumerate(qualified, 1)}
        if (
            summary["source_top_k"] != [c["symbol"] for c in source[:limit]]
            or summary["qualified"] != len(positions)
            or summary["top_k"] != list(positions)[:limit]
        ):
            raise ValueError("inconsistent ranked summary")
        for cell in source:
            rank = positions.get(cell["symbol"])
            if cell["rank"] != rank or cell["selected"] != (rank is not None and rank <= limit):
                raise ValueError("inconsistent selection")
    counts = Counter(c["status"] for c in matrix)
    coverage = ranks["coverage"]
    if (
        coverage["cells"] != len(matrix)
        or coverage["status_counts"] != counts
        or coverage["assessed"] != counts["ok"]
    ):
        raise ValueError("inconsistent matrix coverage")


def _matrix(snap, ranks, shortlist, study_strategy):
    rows = {row["symbol"]: row for row in snap["rows"]}
    if ranks["scope"] == "watchlist" and ranks["shortlist_id"] is None and shortlist is None:
        source = {s: dict(candidate_id=s, source_rank=i) for i, s in enumerate(rows, 1)}
    elif ranks["scope"] == "shortlist" and _label(ranks["shortlist_id"]):
        source = None
        if shortlist is not None:
            source = {c["symbol"]: c for c in shortlist["candidates"]}
            if (
                shortlist["snapshot_id"] != snap["snapshot_id"]
                or _digest(shortlist) != ranks["shortlist_id"]
                or len(source) != len(shortlist["candidates"])
            ):
                raise ValueError("shortlist mismatch")
    else:
        raise ValueError("invalid source scope")
    windows = {s: _window(snap, row) for s, row in rows.items()}
    pairs, ids, identities = {}, {}, {}
    late_starts = []
    for cell in ranks["matrix"]:
        symbol, strategy = key = cell["symbol"], cell["strategy"]
        if symbol not in rows or strategy not in STRATEGIES or key in pairs:
            raise ValueError("unknown or duplicate matrix cell")
        if _validate_cell(
            cell,
            rows[symbol],
            windows[symbol],
            ranks,
            source[symbol] if source is not None else None,
        ):
            late_starts.append(key)
        cid = cell["candidate_id"]
        identity = cid, cell["source_rank"]
        if (
            ids.setdefault(cid, symbol) != symbol
            or identities.setdefault(symbol, identity) != identity
        ):
            raise ValueError("inconsistent candidate identity")
        pairs[key] = cell
    cohort = identities if source is None else source
    if len(pairs) != len(cohort) * len(STRATEGIES):
        raise ValueError("incomplete matrix")
    _rankings(ranks, [pairs[s, st] for s in rows if s in cohort for st in STRATEGIES])
    # Normalize only after verifying the original ranking and coverage counts.
    for key in late_starts:
        if key[1] != study_strategy:
            continue
        if source is None:
            raise ValueError("supply the original shortlist to distinguish expiry from screening")
        pairs[key] = dict(pairs[key], status="expired")
    return pairs, windows


def _vcp_time(value):
    if value.endswith("+00:00"):
        value = value[:-6] + "Z"
    return _utc(value)


def _vcp(snap, row, signal, published):
    """Consume the signal-only contract. Never import a next-bar replay fill."""
    if signal is None:
        return {"status": "missing", "available_at": snap["as_of"], "reason": "no_signal_export"}
    plan = row["plan"]
    if (
        signal["schema_version"] != "1.0"
        or signal["mode"] != "signal"
        or signal["order_submitted"] is not False
        or signal["source"] != snap["source"]
        or signal["symbol"] != row["symbol"]
        or signal["session"] != snap["session_id"]
        or not plan
        or any(_number(signal[k]) != plan[k] for k in ("pivot", "stop", "max_entry"))
    ):
        raise ValueError("VCP signal must match the frozen plan, symbol and session")
    start, cutoff, close = (_utc(snap[k]) for k in ("session_open", "as_of", "session_close"))
    observed = _vcp_time(signal["as_of"])
    if (
        _utc(plan["frozen_at"]) >= start
        or observed.date() != cutoff.date()
        or observed > cutoff
        or _utc(published) < observed
    ):
        raise ValueError("invalid VCP plan or signal time")
    status = signal["status"]
    if status not in ("CONFIRMED", "WAIT", "DATA_INSUFFICIENT", "INVALIDATED", "EXPIRED", "SKIP"):
        raise ValueError("unrecognized signal-only status")
    result = {
        "available_at": published,
        "reason": _label(signal["reason"]),
        "status": "missing" if status == "DATA_INSUFFICIENT" else "wait",
        "source": _label(signal["source"]),
        "signal_id": fingerprint(signal),
        "signal_status": status,
        "signal_as_of": stamp(observed),
    }
    step = timedelta(minutes=5)
    # One export belongs to exactly one completed five-minute slot.
    slot = start + ((cutoff - start) // step) * step
    if observed < slot:
        result.update(status="missing", reason="stale_signal_export")
    elif status == "CONFIRMED":
        begin, end = (_vcp_time(signal[k]) for k in ("signal_start", "signal_close_at"))
        if (
            not start <= begin < end <= observed < close
            or end != begin + step
            or (begin - start) % step
            or signal["reference_sessions"] != 20
            or _number(signal["rvol"]) < 1.5
        ):
            raise ValueError("invalid five-minute confirmation evidence")
        bar = (row.get("bars") or {}).get("last_5m")
        if end != slot or not bar or end != _utc(bar["timestamp"]):
            result.update(status="missing", reason="unmatched_five_minute_close")
        elif observed >= end + step:
            result.update(reason="expired_confirmation")
        else:
            result.update(
                status="confirmed",
                expires_at=stamp(min(end + step, close)),
                signal_close_at=stamp(end),
            )
    return result


def _feature(row):
    f = row["features"]
    low, last, high = (_number(f[k]) for k in ("low", "last", "high"))
    if not 0 < low <= last <= high or last != row["bars"]["last_1m"]["close"]:
        raise ValueError("inconsistent completed price range")
    return 50 if high == low else (last - low) / (high - low) * 100


def _candidate(row, cell, order, header):
    symbol = row["symbol"]
    if cell is None:
        # A filtered-out symbol still belongs to the audit denominator.
        cell = dict(
            candidate_id=None,
            source_rank=order,
            reasons=["outside_shortlist"],
            status="excluded",
            decision_at=header["as_of"],
            expires_at=header["session_close"],
        )
    # Publication failures are part of the experiment. Only objective exclusions
    # at the screening stage remove a candidate from every arm.
    eligible = cell["status"] != "excluded"
    answer = {
        k: cell.get(k)
        for k in (
            "status",
            "timing",
            "fit",
            "decision_at",
            "confidence",
            "missing_inputs",
            "reasons",
            "rank",
            "selected",
            "evidence",
        )
    }
    answer.update(available_at=header["published_at"])
    return dict(
        symbol=symbol,
        candidate_id=cell["candidate_id"],
        source_rank=cell["source_rank"],
        eligible=eligible,
        data_status=row["status"],
        features_at=cell.get("received_at"),
        expires_at=cell["expires_at"],
        feature_score=_feature(row) if eligible else None,
        reasons=[] if eligible else cell["reasons"],
        judgment=answer,
        max_entry=None,
    )


def _event_index(root, filename):
    events = defaultdict(list)
    seen = set()
    stream_id = None
    previous = None
    if filename is not None:
        with _local(root, filename).open(encoding="utf-8") as stream:
            for line in stream:
                event = parse_json(line)
                uid = event["event_id"]
                if uid in seen or uid != fingerprint(
                    {k: v for k, v in event.items() if k != "event_id"}
                ):
                    raise ValueError("invalid or duplicate monitor event")
                stream_id = stream_id or _label(event["watchlist_id"])
                at = _utc(event["at"])
                if event["watchlist_id"] != stream_id or (previous and at < previous):
                    raise ValueError("expected one chronological monitor journal")
                previous = at
                seen.add(uid)
                events[event["snapshot_id"]].append(event)
    return events


def _audit(events, header, pairs, candidates, strategy):
    rows = {c["symbol"]: c for c in candidates}
    for event in events:
        if any(event[k] != v for k, v in header.items()) or _utc(event["at"]) < _utc(
            header["published_at"]
        ):
            raise ValueError("unrelated monitor cycle or premature event")
        symbol, method = event["symbol"], event["strategy"]
        cell = pairs.get((symbol, method))
        if (
            symbol not in rows
            or method not in STRATEGIES
            or event["candidate_id"] != rows[symbol]["candidate_id"]
            or (cell and event["decision_at"] != cell["decision_at"])
        ):
            raise ValueError("monitor candidate identity mismatch")
        kind = event["kind"]
        if kind not in ("candidate_entered", "expired", "removed", "updated", "state_changed"):
            raise ValueError("unsupported monitor event")
        if kind == "candidate_entered" and (
            not cell
            or not cell["selected"]
            or event["new_state"] != "CANDIDATE"
            or event["at"] != event["entered_at"]
            or _utc(event["at"]) >= _utc(cell["expires_at"])
            or any(event[k] != cell[k] for k in ("rank", "fit", "expires_at", "status", "timing"))
        ):
            raise ValueError("monitor entry disagrees with decision")
        if strategy == method:
            keys = (
                "event_id",
                "watchlist_id",
                "at",
                "kind",
                "new_state",
                "old_state",
                "entered_at",
            )
            rows[symbol].setdefault("monitor_events", []).append({k: event[k] for k in keys})


def _cycle(root, entry, plan, events):
    snap, ranks = (_read(root, entry[k]) for k in ("snapshot", "ranking"))
    header = _origin(snap, ranks, plan)
    shortlist = _read(root, entry["shortlist"]) if "shortlist" in entry else None
    strategy = plan["strategy"]
    pairs, windows = _matrix(snap, ranks, shortlist, strategy)
    signals = entry.get("vcp", {})
    published = entry.get("vcp_available_at", {})
    if (
        not isinstance(signals, dict)
        or not isinstance(published, dict)
        or set(published) - set(signals)
        or (plan["mode"] == "recorded" and set(published) != set(signals))
        or (signals and strategy != "vcp")
        or set(signals) - set(plan["watchlist"])
    ):
        raise ValueError("unexpected VCP signals or missing publication times")
    candidates = []
    for i, row in enumerate(snap["rows"], 1):
        symbol = row["symbol"]
        c = _candidate(row, pairs.get((symbol, strategy)), i, header)
        # The builder may report "ok" at equality. Apply the ranker's
        # exclusive market deadline, independent of plan expiry and screening.
        if c["data_status"] == "ok" and windows[symbol][1] <= _utc(header["as_of"]):
            c["data_status"] = "stale"
        if strategy == "vcp":
            c["max_entry"] = (row["plan"] or {}).get("max_entry")
            signal = _read(root, signals[symbol]) if symbol in signals else None
            c["vcp"] = _vcp(snap, row, signal, published.get(symbol, snap["as_of"]))
        candidates.append(c)
    _audit(events.pop(snap["snapshot_id"], []), header, pairs, candidates, strategy)
    cycle = dict(
        header,
        candidates=candidates,
        ranking_id=fingerprint(ranks),
        shortlist_id=ranks["shortlist_id"],
        shortlist_verified=shortlist is not None,
        ttl_s=ranks["ttl_s"],
        top_k=ranks["top_k"],
        max_bar_age_s=snap["max_bar_age_s"],
        max_quote_age_s=snap["max_quote_age_s"],
        flow_window_s=snap["flow_window_s"],
        rvol_sessions=snap["rvol_sessions"],
    )
    if "episode_id" in entry:
        cycle["episode_id"] = _label(entry["episode_id"])
    return cycle


def load_radar(path: Path):
    """Load a local manifest without importing or running any producer or network adapter."""
    try:
        path = Path(path).resolve()
        manifest = parse_json(path.read_text(encoding="utf-8"))
        plan = manifest["plan"]
        observations = manifest["observations"]
        if isinstance(observations, str):
            observations = _read(path.parent, observations)
        if (
            not isinstance(observations, list)
            or not isinstance(manifest["cycles"], list)
            or not manifest["cycles"]
        ):
            raise ValueError("expected observations and nonempty cycles lists")
        events = _event_index(path.parent, manifest.get("events"))
        cycles = [_cycle(path.parent, entry, plan, events) for entry in manifest["cycles"]]
        if events:
            raise ValueError("orphan monitor events")
        fixed = (
            "mode",
            "source_mode",
            "adapter",
            "source",
            "basis",
            "feed_coverage",
            "scope",
            "rubric_version",
            "max_bar_age_s",
            "max_quote_age_s",
            "flow_window_s",
            "rvol_sessions",
            "ttl_s",
            "top_k",
        )
        sessions = {}
        for cycle in cycles:
            if any(cycle[k] != cycles[0][k] for k in fixed):
                raise ValueError("mixed source or policy")
            identity = cycle["run_id"], cycle["watchlist_revision"]
            if sessions.setdefault(cycle["session_id"], identity) != identity:
                raise ValueError("changed run or watchlist revision in session")
        experiment = dict(plan=plan, observations=observations, cycles=cycles)
        validate(experiment)
        return experiment
    except (KeyError, TypeError, OverflowError, AttributeError, IndexError) as exc:
        raise ValueError("invalid Trade Radar bundle") from exc
