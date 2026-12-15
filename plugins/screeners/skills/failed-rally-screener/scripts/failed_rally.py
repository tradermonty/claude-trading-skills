"""Post-parabolic failed-rally detector. Input is one validated EOD series."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from types import SimpleNamespace

import numpy as np
import pandas as pd

# Tolerance so a price exactly at a threshold is not rejected by float error.
EPS = 1e-9


@dataclass(frozen=True)
class Rules:
    gain: float = 30
    ext: float = 20
    drop: float = 10
    recovery: float = 50
    deep: float = 75
    window: int = 6
    life: int = 26

    def __post_init__(self):
        if not all(isfinite(v) for v in (self.gain, self.ext, self.drop, self.recovery, self.deep)):
            raise ValueError("Thresholds must be finite")
        if not 0 <= self.drop <= 100 or not 0 <= self.recovery <= 100 or not 0 <= self.deep <= 100:
            raise ValueError("drop, recovery and deep are percentage points (0 to 100)")
        if not all(isinstance(k, int) and k > 0 for k in (self.life, self.window)):
            raise ValueError("life and window must be positive whole weeks")


@dataclass
class Setup:
    index: int
    floor: int
    top: float
    day: str | None = None
    week: str | None = None


def crosses_below(price, sma, i):
    prior_tol, tol = EPS * abs(sma[i - 1]), EPS * abs(sma[i])
    return i >= 20 and price[i - 1] >= sma[i - 1] - prior_tol and price[i] < sma[i] - tol


STATUS = (
    "symbol kind asof heat stage peak_date H gain26 ext20 correction trough setup "
    "retraced day_fired week_fired close trough_date top expiry day_ma week_ma"
).split()
EVENTS = (
    "symbol kind rule heat peak_date H L retraced setup signal signal_close gain26 "
    "ext20 trough_date release"
).split()


def _alert(b, rule, i, j, peak, setup, anchor):
    heat, gain, ext = anchor
    low = b.wl[setup.floor]
    return dict(
        symbol=b.symbol,
        kind=b.kind,
        rule=rule,
        heat=heat,
        peak_date=b.wday[peak],
        H=b.wh[peak],
        L=low,
        retraced=(setup.top - low) / (b.wh[peak] - low),
        setup=b.wday[setup.index],
        signal=b.day[i],
        signal_close=b.close[i],
        gain26=gain,
        ext20=ext,
        trough_date=b.wday[setup.floor],
        release=b.day[i] if rule == "day" else b.labels[j].date().isoformat(),
    )


def _snapshot(b, i, j, peak, floor, setup, correction, anchor):
    heat, gain, ext = anchor
    row = dict(
        symbol=b.symbol,
        kind=b.kind,
        asof=b.day[i],
        stage="no_anchor",
        heat=False,
        close=b.close[i],
        day_ma=b.dm[i],
        week_ma=b.wm[j] if j >= 0 else None,
    )
    if peak is None:
        return row
    wh, wl, rules = b.wh, b.wl, b.rules
    expiry = b.labels[peak] + pd.Timedelta(weeks=rules.life)
    active_floor = setup.floor if setup else floor
    stage = "correction" if correction else "peak_watch"
    if setup:
        depth = (setup.top - wl[active_floor]) / (wh[peak] - wl[active_floor])
        stage = "deep_retest" if depth >= rules.deep / 100 - EPS else "rebound"
        if setup.day or setup.week:
            stage = (
                "both_fired"
                if setup.day and setup.week
                else ("day_fired" if setup.day else "week_fired")
            )
        expiry = min(expiry, b.labels[setup.index] + pd.Timedelta(weeks=rules.window))
        row.update(
            setup=b.wday[setup.index],
            day_fired=setup.day,
            week_fired=setup.week,
            top=setup.top,
            retraced=depth,
        )
    if active_floor is not None:
        row.update(trough=wl[active_floor], trough_date=b.wday[active_floor])
    row.update(
        stage=stage,
        peak_date=b.wday[peak],
        heat=heat,
        H=wh[peak],
        gain26=gain,
        ext20=ext,
        correction=correction,
        expiry=expiry.date().isoformat(),
    )
    return row


def scan(symbol, kind, series, cutoff, rules=Rules()):
    """Return current state, historical events and completed weekly states.

    Caller validates completeness. Last day may fall before the W-FRI cutoff.
    """
    x = series[series.index <= cutoff]
    if x.empty:
        raise ValueError("No session through cutoff")
    day = x.index.strftime("%Y-%m-%d").to_numpy()
    high = x.high.to_numpy()
    close = x.close.to_numpy()
    dm = x.close.rolling(20).mean().to_numpy()
    periods = x.index.to_period("W-FRI")
    w = x.groupby(periods).agg({"high": "max", "low": "min", "close": "last"})
    labels = w.index.end_time.normalize()
    wh, wl, wc = w.high.to_numpy(), w.low.to_numpy(), w.close.to_numpy()
    wm = w.close.rolling(20).mean().to_numpy()
    week = w.index.get_indexer(periods)
    last = np.r_[week[1:] != week[:-1], True]
    wday = day[last]
    completed = np.asarray(labels <= cutoff)
    last_complete = int(completed.sum()) - 1
    peak = floor = correction = setup = None
    heat, gain, ext = False, None, None
    top = 0.0
    history, alerts = [], []

    b = SimpleNamespace(
        symbol=symbol,
        kind=kind,
        rules=rules,
        day=day,
        close=close,
        dm=dm,
        wm=wm,
        labels=labels,
        wh=wh,
        wl=wl,
        wday=wday,
    )

    for i, j in enumerate(week):
        complete = last[i] and completed[j]
        # A retaken peak invalidates the old setup even on a breakdown bar.
        if peak is not None:
            if high[i] >= wh[peak] or j - peak > rules.life:
                peak = floor = correction = setup = None
                top = 0.0
            elif setup and j - setup.index > rules.window:
                setup = None

        if setup and j > setup.index:
            setup.top = max(setup.top, high[i])
            for rule, hit in (
                ("day", crosses_below(close, dm, i)),
                ("week", complete and crosses_below(wc, wm, j)),
            ):
                if hit and getattr(setup, rule) is None:
                    setattr(setup, rule, day[i])
                    alerts.append(_alert(b, rule, i, j, peak, setup, (heat, gain, ext)))
        if not complete:
            continue
        if j >= 26 and wh[j] >= wh[j - 26 : j].max():
            peak = j
            floor = correction = setup = None
            top = 0.0
            gain, ext = wh[j] / wc[j - 26] - 1, wh[j] / wm[j] - 1
            heat = bool(gain >= rules.gain / 100 - EPS and ext >= rules.ext / 100 - EPS)
        elif peak is not None:
            limit = (1 - rules.drop / 100 + EPS) * wh[peak]
            if floor is None or wl[j] < wl[floor]:
                floor, top = j, 0.0
            else:
                top = max(top, wh[j])
                low = wl[floor]
                level = (
                    (wh[peak] + low) / 2
                    if rules.recovery == 50
                    else low + (wh[peak] - low) * rules.recovery / 100
                )
                # A qualifying recross starts a new setup; freeze that setup's low.
                if low <= limit and wl[j] > low and wc[j - 1] < level - EPS * wh[peak] <= wc[j]:
                    setup = Setup(j, floor, top)
            if correction is None and wl[floor] <= limit:
                correction = day[i]
        if peak is not None:
            history.append(_snapshot(b, i, j, peak, floor, setup, correction, (heat, gain, ext)))
    state = _snapshot(
        b, len(day) - 1, last_complete, peak, floor, setup, correction, (heat, gain, ext)
    )
    return state, alerts, history
