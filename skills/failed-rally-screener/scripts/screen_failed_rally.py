#!/usr/bin/env python3
"""Screen a CSV or refresh from FMP. Research only. No order interface."""

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    import numpy as np
    import pandas as pd
except ImportError as exc:
    if __name__ != "__main__":
        raise
    print(f"Error: {exc}. Install dependencies from requirements.txt", file=sys.stderr)
    sys.exit(2)


from failed_rally import EVENTS, STATUS, Rules, scan
from fmp_data import fetch

ASSETS = Path(__file__).resolve().parents[1] / "assets"
ET = ZoneInfo("America/New_York")
OHLC = ["open", "high", "low", "close"]
MIN_SESSIONS = 140
STAGES = (
    "deep_retest",
    "rebound",
    "day_fired",
    "week_fired",
    "both_fired",
    "correction",
    "peak_watch",
)


def load_calendar(path):
    df = pd.read_csv(path, dtype=str)
    dates = pd.DatetimeIndex(pd.to_datetime(df.date, format="%Y-%m-%d"))
    if (
        not len(dates)
        or not dates.is_unique
        or not dates.is_monotonic_increasing
        or (dates.day_of_week > 4).any()
        or not df.close_et.fillna("").str.fullmatch(r"[0-2][0-9]:[0-5][0-9]").all()
    ):
        raise ValueError("Expected ascending, unique weekday sessions with HH:MM close_et")
    return dict(zip(dates.date, map(time.fromisoformat, df.close_et)))


def resolve_cutoff(calendar, requested=None, now=None):
    now = (now if now is not None else datetime.now(ET)).astimezone(ET)
    today = now.date()
    # A holiday Friday can release a shortened week. On a trading Friday,
    # never use Thursday as the closing bar while the Friday session is open.
    allowed = today
    if today in calendar and now.time() < calendar[today]:
        allowed -= timedelta(days=1)
    cutoff = requested or allowed
    if cutoff > allowed:
        raise ValueError(f"Unfinished US date. Latest permissible cutoff: {allowed}")
    last_weekday = cutoff - timedelta(days=max(0, cutoff.weekday() - 4))
    if cutoff < min(calendar) or last_weekday > max(calendar):
        raise ValueError("Outside session calendar coverage. Update --sessions.")
    last = max(d for d in calendar if d <= cutoff)
    return cutoff, last


def load_universe(path):
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if not {"symbol", "kind"}.issubset(df.columns) or df.empty:
        raise ValueError("Expected nonempty universe with symbol,kind")
    df["symbol"] = df.symbol.str.strip().str.upper()
    if (
        not df.symbol.str.fullmatch(r"[A-Z][A-Z0-9.\-]{0,19}").all()
        or df.symbol.duplicated().any()
        or not df.kind.isin(["Stock", "ETF"]).all()
    ):
        raise ValueError("Expected one row per US ticker and kind Stock or ETF")
    return dict(zip(df.symbol, df.kind))


def normalize(prices, universe, last):
    if not {"symbol", "date", *OHLC}.issubset(prices.columns):
        raise ValueError("Expected columns symbol,date,open,high,low,close[,volume]")
    q = prices.copy()
    q["symbol"] = q.symbol.astype(str).str.strip().str.upper()
    q = q[q.symbol.isin(universe)].copy()
    q["date"] = pd.to_datetime(q.date, format="%Y-%m-%d", errors="raise")
    if q.date.isna().any():
        raise ValueError("Missing session dates")
    q = q[q.date <= pd.Timestamp(last)].copy()
    if q.empty or q.date.max() != pd.Timestamp(last):
        raise ValueError(f"Missing the required US close {last}. Check data or set --as-of.")
    for field in OHLC:
        q[field] = pd.to_numeric(q[field], errors="coerce")
    # Volume is informational; invalid or overflowing values become missing.
    volume = q["volume"].astype(str) if "volume" in q else pd.Series(np.nan, index=q.index)
    q["volume"] = pd.to_numeric(volume, errors="coerce").replace([np.inf, -np.inf], np.nan)
    return q[["symbol", "date", *OHLC, "volume"]].sort_values(["symbol", "date"])


def quality_issue(g, expected):
    if g.empty:
        return "no data"
    if g.index.duplicated().any():
        return "duplicate session"
    if g.index[-1] != expected[-1]:
        return f"last session {g.index[-1].date()}, expected {expected[-1].date()}"
    if len(g) < MIN_SESSIONS:
        return f"only {len(g)} sessions (minimum {MIN_SESSIONS})"
    required = expected[expected >= g.index[0]]
    if not g.index.equals(required):
        return f"{len(required.difference(g.index))} missing, {len(g.index.difference(required))} unexpected session(s)"
    a = g[OHLC].to_numpy(dtype=float)
    if not np.isfinite(a).all() or (a <= 0).any():
        return "missing, nonfinite or nonpositive OHLC"
    if (
        (g.low > g[["open", "close"]].min(axis=1)) | (g.high < g[["open", "close"]].max(axis=1))
    ).any():
        return "OHLC out of range"
    return None


def drop_partial_first_week(g, sessions):
    # A history that starts mid-week would count a truncated week in the
    # 26-week lookback, so begin at the first full calendar week.
    first = g.index[0].to_period("W-FRI")
    if (sessions[sessions.to_period("W-FRI") == first] < g.index[0]).any():
        g = g[g.index.to_period("W-FRI") > first]
    return g


def screen(q, universe, calendar, cutoff, rules):
    sessions = pd.DatetimeIndex([d for d in calendar if d <= cutoff])
    valid, rejected, history, events = [], [], [], []
    groups = {s: df.set_index("date") for s, df in q.groupby("symbol")}
    for s, kind in universe.items():
        g = groups.get(s, pd.DataFrame())
        issue = quality_issue(g, sessions)
        if issue:
            if s == "SPY":
                raise ValueError("SPY data error: " + issue)
            rejected.append({"symbol": s, "reason": issue})
            continue
        # Earlier bars feed the indicators, but a name only becomes screenable on its
        # MIN_SESSIONS-th session; keep replayed events and states to that date onward.
        eligible = g.index[MIN_SESSIONS - 1].strftime("%Y-%m-%d")
        g = drop_partial_first_week(g, sessions)
        state, alerts, weeks = scan(s, kind, g, pd.Timestamp(cutoff), rules)
        valid.append(state)
        events.extend(a for a in alerts if a["release"] >= eligible)
        history.extend(w for w in weeks if w["asof"] >= eligible)
    if not valid:
        raise ValueError("No eligible symbols: " + str(rejected[:5]))
    return (
        pd.DataFrame(valid, columns=STATUS),
        pd.DataFrame(events, columns=EVENTS),
        pd.DataFrame(history, columns=STATUS),
        pd.DataFrame(rejected, columns=["symbol", "reason"]),
    )


def hash_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(args):
    calendar = load_calendar(args.sessions)
    cutoff, last = resolve_cutoff(calendar, args.as_of)
    universe = load_universe(args.universe)
    rules = Rules(**{name: getattr(args, name) for name in asdict(Rules())})
    dest = args.out
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError("Choose a new or empty --out directory to preserve previous runs")
    if args.fmp:
        first = args.start_year or max(last.year - 3, min(calendar).year)
        if not min(calendar).year <= first <= last.year:
            raise ValueError("Invalid --start-year")
        source = fetch(universe, first, last)
    else:
        if args.start_year is not None:
            raise ValueError("--start-year only applies with --fmp")
        source = pd.read_csv(args.prices, keep_default_na=False)
    q = normalize(source, universe, last)
    states, alerts, weeks, rejected = screen(q, universe, calendar, cutoff, rules)
    # Qualify only deep watches released on an earlier Friday, before any
    # break for this setup. Never infer prior visibility from event-day highs.
    visible = {}
    for w in weeks[weeks.heat.eq(True) & weeks.stage.eq("deep_retest")].itertuples():
        d = date.fromisoformat(w.asof)
        friday = (d + timedelta(days=4 - d.weekday())).isoformat()
        visible.setdefault((w.symbol, w.setup), friday)

    def first_visible(frame, field):
        return [
            v if (v := visible.get((r.symbol, r.setup))) and v < getattr(r, field) else None
            for r in frame.itertuples()
        ]

    alerts["prior_deep_week"] = first_visible(alerts, "release")
    states["prior_deep_week"] = first_visible(states, "asof")
    dest.mkdir(parents=True, exist_ok=True)
    if args.fmp:
        # The browser can load this file directly. Keep unusable names out.
        clean = q[q.symbol.isin(states.symbol)].copy()
        clean["kind"] = clean.symbol.map(universe)
        clean.to_csv(dest / "prices.csv", index=False)
    watch = states[states.heat].copy()
    watch["priority"] = watch.stage.map({s: i for i, s in enumerate(STAGES)})
    watch = watch.sort_values(
        ["priority", "retraced", "symbol"], ascending=[True, False, True]
    ).drop(columns="priority")
    watch["recovery_level"] = watch.trough + (watch.H - watch.trough) * rules.recovery / 100
    watch["deep_level"] = watch.trough + (watch.H - watch.trough) * rules.deep / 100
    active = watch[watch.setup.notna()]
    candidates = alerts[alerts.heat.eq(True)].sort_values(
        ["release", "symbol"], ascending=[False, True]
    )
    for name, frame in (
        ("watchlist", watch),
        ("status", states),
        ("weekly_history", weeks),
        ("alerts", alerts),
        ("signals", candidates),
        ("excluded", rejected),
    ):
        frame.to_csv(dest / f"{name}.csv", index=False)
    info = dict(
        version="1.0.0",
        source="FMP" if args.fmp else "CSV",
        rules=asdict(rules),
        cutoff=str(cutoff),
        last_session=str(last),
        week_cutoff=str(cutoff - timedelta(days=(cutoff.weekday() - 4) % 7)),
        requested=len(universe),
        valid=len(states),
        excluded=len(rejected),
        heat=len(watch),
        active=len(active),
        counts={s: int((watch.stage == s).sum()) for s in STAGES},
        input_sha256=hash_file(dest / "prices.csv" if args.fmp else args.prices),
        sessions_sha256=hash_file(args.sessions),
        universe_sha256=hash_file(args.universe),
    )
    (dest / "summary.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(
        f"US close {last} | W-FRI through {info['week_cutoff']} | "
        f"{len(states)}/{len(universe)} valid | {len(watch)} heat | {len(active)} active"
    )
    if len(active):
        shown = active[
            ["symbol", "stage", "retraced", "setup", "day_fired", "week_fired", "expiry"]
        ]
        print(shown.to_string(index=False, na_rep="—", formatters={"retraced": "{:.1%}".format}))
    if len(rejected):
        print(f"WARNING: {len(rejected)} excluded; see excluded.csv")
    print(f"Saved {dest} | Research signals only")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--prices", type=Path, help="Adjusted US daily OHLC CSV")
    src.add_argument("--fmp", action="store_true", help="Use FMP_API_KEY from environment")
    p.add_argument("--universe", type=Path, default=ASSETS / "universe.csv")
    p.add_argument("--sessions", type=Path, default=ASSETS / "sessions.csv")
    p.add_argument(
        "--start-year", type=int, help="FMP only, default three calendar years before cutoff year"
    )
    p.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="ET cutoff YYYY-MM-DD (default latest completed day)",
    )
    p.add_argument("--out", required=True, type=Path, help="New or empty output directory")
    for name, setting in asdict(Rules()).items():
        unit = "weeks" if name in ("life", "window") else "percentage points"
        p.add_argument(
            "--" + name,
            type=int if unit == "weeks" else float,
            default=setting,
            help=f"{unit} (default {setting})",
        )
    try:
        run(p.parse_args())
    except (ValueError, RuntimeError, OSError) as e:
        key = os.environ.get("FMP_API_KEY")
        message = str(e).replace(key, "***") if key else str(e)
        print(f"Error: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
