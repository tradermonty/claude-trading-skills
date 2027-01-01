"""Trade Radar change tracking, one caller-controlled clock per watchlist."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy

from monitor_inputs import STRATEGIES, digest, instant, normalize, stamp

VERSION = "1.0"
MAX_MARKET_LIMITS = 100
# Changes to the comparison basis require a new monitor. Run IDs may change by session.
BASIS = (
    "mode",
    "source_mode",
    "adapter",
    "source",
    "basis",
    "feed_coverage",
    "model",
    "template_version",
    "feature_version",
    "rubric_version",
    "rubric_id",
)
SESSION = ("session_id", "session_close", "run_id")
ORIGIN = ("run_id", "watchlist_revision", "snapshot_id", "as_of", "published_at", "scope")
MARKS = ("state", "status", "data_status", "fit", "rank", "timing", "reasons", "missing_inputs")
LAST = (
    "fit",
    "rank",
    "timing",
    "confidence",
    "snapshot_id",
    "as_of",
    "received_at",
    "decision_at",
    "expires_at",
    "candidate_id",
    "run_id",
    "watchlist_revision",
    "scope",
)


def _subset(obj, keys):
    return {k: obj.get(k) for k in keys}


def _health(cell, clock):
    if cell["data_status"] == "stale" or cell["status"] == "expired":
        return "STALE"
    if cell["data_status"] != "ok" or cell["status"] not in ("excluded", "ok"):
        return "UNAVAILABLE"
    if instant(cell["expires_at"]) <= clock:
        return "STALE"
    if cell["status"] == "excluded" and (
        cell["missing_inputs"] or "invalid_observation" in cell["reasons"]
    ):
        return "UNAVAILABLE"
    return "FRESH"


def _setup(cell):
    if cell["status"] == "excluded" or cell["timing"] == "reject":
        return "INVALIDATED"
    if cell["timing"] == "wait":
        return "APPROACHING"
    if cell["selected"] and cell["eligible"] and cell["timing"] == "now":
        return "QUALIFIED"
    return "WATCH"


def _hide(cell, health, reason):
    cell.update(
        state=health,
        health=health,
        streak=0,
        fit=None,
        rank=None,
        selected=False,
        timing=None,
        confidence=None,
        eligible=False,
    )
    cell["reasons"] = list(dict.fromkeys([*cell["reasons"], reason]))


def _evaluate(old, reading, source, clock, confirmations):
    now = stamp(clock)
    cell = {
        **reading,
        **source,
        "first_seen_at": old.get("first_seen_at", now),
        "entered_at": old.get("entered_at"),
        "entry_event_id": old.get("entry_event_id"),
        "last_known": old.get("last_known"),
        "state_since": now,
        "alert_eligible": False,
        "setup": None,
    }
    health = _health(cell, clock)
    if health != "FRESH":
        _hide(cell, health, "expired" if health == "STALE" else cell["status"])
    else:
        setup = _setup(cell)
        streak = min(confirmations, old.get("streak", 0) + 1) if setup == "QUALIFIED" else 0
        state = setup
        if setup == "QUALIFIED":
            state = "CANDIDATE" if streak == confirmations else "APPROACHING"
            if streak < confirmations:
                cell["reasons"] = [*cell["reasons"], "awaiting_confirmation"]
        cell.update(health=health, setup=setup, streak=streak, state=state)
        if cell["fit"] is not None:
            cell["last_known"] = _subset(cell, LAST)
    if old.get("state") == cell["state"]:
        cell["state_since"] = old["state_since"]
    elif cell["state"] == "CANDIDATE":
        cell["entered_at"] = now
    return cell


def _kind(old, new):
    if new["state"] == "REMOVED":
        return "removed"
    if old.get("state") == new["state"]:
        return "updated" if any(old[k] != new[k] for k in MARKS) else None
    if new["state"] == "CANDIDATE":
        return "candidate_entered"
    if new["state"] == "STALE" and old.get("health") == "FRESH":
        return "expired"
    return "state_changed"


def _event(metadata, old, cell, now, kind):
    event = {
        **metadata,
        **_subset(
            cell,
            ORIGIN
            + (
                "symbol",
                "trigger",
                "candidate_id",
                "strategy",
                "health",
                "status",
                "data_status",
                "received_at",
                "decision_at",
                "expires_at",
                "fit",
                "rank",
                "first_seen_at",
                "entered_at",
                "timing",
                "reasons",
                "missing_inputs",
                "alert_eligible",
            ),
        ),
        "at": now,
        "kind": kind,
        "old_state": old.get("state"),
        "new_state": cell["state"],
    }
    for key in ("fit", "rank"):
        before, after = old.get(key), cell[key]
        event["old_" + key] = before
        event[key + "_change"] = (
            after - before if before is not None and after is not None else None
        )
    event["event_id"] = "sha256:" + digest(event)
    return event


def _unreviewed(row, frame):
    """A shortlist may introduce new symbols or signal a feed loss for an omitted one."""
    for strategy in STRATEGIES:
        yield dict(
            symbol=row["symbol"],
            strategy=strategy,
            candidate_id=None,
            data_status=row["status"],
            status="missing",
            reasons=["not_reviewed"],
            missing_inputs=["decision"],
            received_at=row.get("received_at"),
            decision_at=None,
            expires_at=row["expires_at"],
        )


def _coverage(cells):
    counts = Counter(cell["state"] for cell in cells)
    complete = not (counts["UNAVAILABLE"] or counts["STALE"])
    status = "candidates" if counts["CANDIDATE"] else "no_candidates"
    return dict(
        cells=sum(counts.values()),
        unavailable=counts["UNAVAILABLE"],
        stale=counts["STALE"],
        candidates=counts["CANDIDATE"],
        complete=complete,
        status=status if complete else "incomplete",
        state_counts=dict(counts),
    )


def _order(cell):
    # Within a rubric, local shortlist ranks from two different cutoffs are not comparable.
    return (-cell["fit"], cell["rank"])


class Monitor:
    """Own a single watchlist. Inputs and returned views may be discarded by callers."""

    def __init__(self, watchlist_id, confirmations=2):
        if not isinstance(watchlist_id, str) or not watchlist_id.strip():
            raise ValueError("watchlist_id is required")
        if type(confirmations) is not int or not 1 <= confirmations <= 100:
            raise ValueError("confirmations must be an integer from 1 to 100")
        self.watchlist_id = watchlist_id
        self.confirmations = confirmations
        self.now = None
        self.context = {}
        self.rows = {}
        self.recent = []
        self.retired = []
        self.latest = None
        self.market_limits = {}
        self.revision_at = None

    def _record(self, cell, events):
        symbol, key = cell["symbol"], cell["strategy"]
        old = self.rows[symbol].get(key, {})
        kind = _kind(old, cell)
        self.rows[symbol][key] = cell
        if not kind:
            return
        event = _event(self.context, old, cell, self.now, kind)
        events.append(event)
        if kind == "candidate_entered":
            cell["entry_event_id"] = event["event_id"]
            self.recent.insert(
                0,
                _subset(
                    event,
                    (
                        "event_id",
                        "symbol",
                        "strategy",
                        "entered_at",
                        "first_seen_at",
                        "snapshot_id",
                        "fit",
                        "rank",
                        "watchlist_revision",
                    ),
                ),
            )
            del self.recent[100:]

    def expire(self, now):
        """Advance the clock even if a producer is silent. Expiry boundaries are exclusive."""
        clock = instant(now)
        if self.now and clock <= instant(self.now):
            return []
        self.now = stamp(clock)
        events = []
        for entries in self.rows.values():
            for cell in entries.values():
                if cell["health"] == "FRESH" and instant(cell["expires_at"]) <= clock:
                    stale = dict(cell, state_since=self.now, setup=None)
                    _hide(stale, "STALE", "expired")
                    self._record(stale, events)
        return deepcopy(events)

    def _action(self, frame):
        if not self.context:
            return "start"
        if frame["session_id"] < self.context["session_id"]:
            return "ignore"
        if any(frame.get(k) != self.context[k] for k in BASIS):
            raise ValueError("comparison basis changed, use a separate monitor")
        if frame["session_id"] != self.context["session_id"]:
            return "start"
        if frame["session_close"] != self.context["session_close"]:
            raise ValueError("session close changed")
        revision = frame["watchlist_revision"]
        if revision in self.retired or instant(frame["as_of"]) < instant(self.revision_at):
            return "ignore"
        if revision != self.context["watchlist_revision"]:
            if instant(frame["as_of"]) <= instant(self.latest):
                return "ignore"
            if frame["scope"] != "watchlist":
                raise ValueError("apply a broad update before switching revision")
            return "revise"
        if frame["run_id"] != self.context["run_id"]:
            raise ValueError("run changed without a new revision")
        if list(self.rows) != frame["symbols"]:
            raise ValueError("registration order changed without a new revision")
        return "refresh"

    def _start(self, frame):
        self.rows = {s: {} for s in frame["symbols"]}
        self.retired = []
        self.recent = []
        self.context = {
            "schema_version": VERSION,
            "watchlist_id": self.watchlist_id,
            **_subset(frame, BASIS + SESSION + ("watchlist_revision",)),
        }
        self.revision_at = self.latest = frame["as_of"]

    def _revise(self, frame, events):
        retained = set(frame["symbols"])
        for s in self.rows:
            if s in retained:
                continue
            for arrival in self.recent:
                if arrival["symbol"] == s:
                    arrival["removed"] = True
            for old in self.rows[s].values():
                removed = dict(
                    old,
                    state="REMOVED",
                    reasons=["watchlist_removed"],
                    fit=None,
                    rank=None,
                    trigger=_subset(frame, ORIGIN),
                )
                self._record(removed, events)
        self.rows = {s: self.rows.get(s, {}) for s in frame["symbols"]}
        self.retired.append(self.context["watchlist_revision"])
        self.context["run_id"] = frame["run_id"]
        self.context["watchlist_revision"] = frame["watchlist_revision"]
        self.revision_at = frame["as_of"]

    def _apply(self, reading, source, clock, events):
        old = self.rows[reading["symbol"]].get(reading["strategy"], {})
        if old:
            # An initial shortlist can be followed by a broad result at the same cutoff.
            fill_gap = (
                old["candidate_id"] is None
                and old["data_status"] == "ok"
                and old["snapshot_id"] == source["snapshot_id"]
                and old["as_of"] == source["as_of"]
                and reading["candidate_id"] is not None
            )
            if not fill_gap and (
                instant(source["as_of"]) <= instant(old["as_of"])
                or source["snapshot_id"] == old["snapshot_id"]
            ):
                return
        cell = _evaluate(old, reading, source, clock, self.confirmations)
        self._record(cell, events)

    def _cap_deadline(self, symbol, market, source, clock, events):
        """An omitted symbol can lose freshness, never gain it without a new decision."""
        deadline = instant(market["expires_at"])
        for old in self.rows[symbol].values():
            previous = old.get("trigger") or old
            if (
                old["health"] != "FRESH"
                or instant(source["as_of"]) <= instant(previous["as_of"])
                or deadline >= instant(old["expires_at"])
            ):
                continue
            cell = dict(old, expires_at=market["expires_at"], trigger=source)
            if deadline <= clock:
                cell.update(state_since=self.now, setup=None)
                _hide(cell, "STALE", "expired")
            self._record(cell, events)

    def _remember_limit(self, symbol, market, source):
        """Keep only deadlines that can bind a delayed assessment."""
        history = self.market_limits.setdefault(symbol, {"limits": []})
        limits = history["limits"]
        deadline = instant(market["expires_at"])
        # A newer, equally strict limit supersedes all looser ones before it.
        while limits and instant(limits[-1]["expires_at"]) >= deadline:
            limits.pop()
        limits.append(dict(expires_at=market["expires_at"], source=source))
        if len(limits) > MAX_MARKET_LIMITS:
            history["floor"] = limits.pop(0)["source"]["as_of"]

    def _review_window(self, symbol, cutoff, clock):
        """Return whether to process a decision and its earliest subsequent market cap."""
        history = self.market_limits.get(symbol)
        if not history:
            return True, None
        if "floor" in history and cutoff < instant(history["floor"]):
            # An older limit was evicted. Never infer freshness across that gap.
            return False, None
        limits = history["limits"]
        while limits and instant(limits[0]["source"]["as_of"]) <= cutoff:
            limits.pop(0)
        if not limits:
            del self.market_limits[symbol]
            return True, None
        return clock < instant(limits[0]["expires_at"]), limits[0]

    def update(self, snapshot, decisions, now):
        """Accept a matching pair at the caller's receipt time. No timers or inference."""
        frame = normalize(snapshot, decisions)
        clock = instant(now)
        if instant(frame["published_at"]) > clock:
            raise ValueError("cannot see a future publication")
        if self.now and clock < instant(self.now):
            return []
        action = self._action(frame)
        events = self.expire(now)
        if action == "ignore":
            return events
        if action == "start":
            self._start(frame)
        elif action == "revise":
            self._revise(frame, events)
        source = _subset(frame, ORIGIN)
        cutoff = instant(frame["as_of"])
        delayed = cutoff < instant(self.latest)
        if delayed and self.market_limits is None:
            # Legacy checkpoint without the market evidence needed to fill a gap.
            return events
        if action in ("start", "revise") or self.market_limits is None:
            self.market_limits = {}
        if not delayed:
            self.latest = frame["as_of"]
        included = {reading["symbol"] for reading in frame["matrix"]}
        windows = {symbol: self._review_window(symbol, cutoff, clock) for symbol in included}
        for reading in frame["matrix"]:
            allowed, _ = windows[reading["symbol"]]
            if allowed:
                self._apply(reading, source, clock, events)
        for symbol, market in frame["market"].items():
            if symbol in included:
                # Preserve the original decision deadline in the entry event, then
                # apply the later market limit to the live view and expiry event.
                _, limit = windows[symbol]
                if limit is not None:
                    self._cap_deadline(symbol, limit, limit["source"], clock, events)
                continue
            if not self.rows[symbol] or market["status"] != "ok":
                for missing in _unreviewed(dict(market, symbol=symbol), frame):
                    self._apply(missing, source, clock, events)
            elif not delayed:
                self._remember_limit(symbol, market, source)
                self._cap_deadline(symbol, market, source, clock, events)
        return deepcopy(events)

    def inspect(self, symbol):
        """Return a detached row without re-running either producer."""
        return {"symbol": symbol, "strategies": deepcopy(self.rows[symbol])}

    def _arrivals(self):
        for record in self.recent:
            current = self.rows.get(record["symbol"], {}).get(record["strategy"])
            state = "REMOVED"
            if current and not record.get("removed"):
                state = current["state"]
            yield {
                **record,
                "state": state,
                "active": state == "CANDIDATE" and current["entry_event_id"] == record["event_id"],
                "alert_eligible": False,
            }

    def view(self):
        """Registration order never changes in response to a score change."""
        if not self.rows:
            raise ValueError("submit a snapshot first")
        rankings = {}
        for key in STRATEGIES:
            live = [row[key] for row in self.rows.values() if row[key]["state"] == "CANDIDATE"]
            rankings[key] = [c["symbol"] for c in sorted(live, key=_order)]
        return {
            **self.context,
            "now": self.now,
            "latest_as_of": self.latest,
            "market_limits": deepcopy(self.market_limits),
            "alert_eligible": False,
            "confirmations": self.confirmations,
            "revision_at": self.revision_at,
            "retired_revisions": list(self.retired),
            "watchlist": [self.inspect(s) for s in self.rows],
            "rankings": rankings,
            "recent": list(self._arrivals()),
            "coverage": _coverage(c for row in self.rows.values() for c in row.values()),
        }

    @classmethod
    def restore(cls, view):
        """Resume from the last published view. The file store verifies its checksum."""
        if view["schema_version"] != VERSION:
            raise ValueError("unsupported monitor checkpoint")
        monitor = cls(view["watchlist_id"], view["confirmations"])
        monitor.now = view["now"]
        monitor.latest = view["latest_as_of"]
        monitor.market_limits = deepcopy(view.get("market_limits"))
        monitor.revision_at = view["revision_at"]
        monitor.retired = list(view["retired_revisions"])
        monitor.context = _subset(
            view, BASIS + SESSION + ("schema_version", "watchlist_id", "watchlist_revision")
        )
        monitor.rows = {
            row["symbol"]: {k: deepcopy(row["strategies"][k]) for k in STRATEGIES}
            for row in view["watchlist"]
        }
        monitor.recent = [
            {k: v for k, v in item.items() if k not in ("active", "state", "alert_eligible")}
            for item in view["recent"]
        ]
        return monitor
