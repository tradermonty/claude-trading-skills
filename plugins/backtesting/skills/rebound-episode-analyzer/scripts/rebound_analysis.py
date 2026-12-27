"""Post-decision measurement. No forward price feeds the episode state machine."""

from rebound_controls import match_controls
from rebound_episodes import day, decisions, group, net, summarize
from rebound_inference import describe, estimate

HORIZONS = (1, 3, 5, 10, 20)


def _window(study, start, length):
    bars = study["bars"]
    available = max(0, min(length, len(bars) - 1 - start))
    window = {
        "available_sessions": available,
        "end_date": day(study, start + length),
        "overlap": False,
        "cross_episode_overlap": False,
        "net_return": None,
        "win": None,
        "mfe": None,
        "mae": None,
    }
    if available == length:
        entry = bars[start]["close"]
        path = [row["close"] / entry - 1 for row in bars[start : start + length + 1]]
        gain = net(study, start, start + length)
        window.update(net_return=gain, win=int(gain > 0), mfe=max(path), mae=min(path))
    return window


def _mark_overlaps(rows, starts):
    """Mark both windows when they share an observed one-session return."""
    for i, row in enumerate(rows):
        for length in HORIZONS:
            a = row["forward"][str(length)]
            stop = starts[i] + a["available_sessions"]
            for j in range(i + 1, len(rows)):
                if starts[j] >= stop:
                    break
                b = rows[j]["forward"][str(length)]
                a["overlap"] = b["overlap"] = True
                if row["episode_id"] != rows[j]["episode_id"]:
                    a["cross_episode_overlap"] = b["cross_episode_overlap"] = True


def _forward_summary(study, rows, length):
    windows = [(r["episode_id"], r["forward"][str(length)]) for r in rows]
    complete = [(key, w) for key, w in windows if w["net_return"] is not None]
    return {
        "signals": len(rows),
        "incomplete": len(rows) - len(complete),
        "overlapping": sum(w["overlap"] for _, w in complete),
        "cross_episode_overlap": sum(w["cross_episode_overlap"] for _, w in complete),
        **{
            field: estimate(
                [(key, w[field]) for key, w in complete], study["seed"], study["resamples"]
            )
            for field in ("net_return", "win", "mfe", "mae")
        },
    }


def _path_summary(study, episodes):
    summary = describe(episodes, study["seed"], study["resamples"])
    for regime, section in [(None, summary["overall"]), *summary["by_regime"].items()]:
        rows = [e for e in episodes if regime is None or e["regime"] == regime]
        for field in ("timing_delta", "same_spend_upfront_net"):
            pairs = [(r["episode_id"], r[field]) for r in rows if r[field] is not None]
            section[field] = estimate(pairs, study["seed"], study["resamples"])
    return summary


def analyze(study):
    groups, flags = group(study)
    matches = match_controls(study, flags, [e["start"] for e in groups])
    episodes, signals, starts = [], [], []
    for ep in groups:
        control = matches[ep["start"]]
        episode = summarize(study, ep, control)
        episode["match"] = control
        episodes.append(episode)
        for (i, _), row in zip(ep["decisions"], decisions(study, ep)):
            start = i + study["execution_lag"]
            starts.append(start)
            row["forward"] = {str(h): _window(study, start, h) for h in HORIZONS}
            signals.append(row)
    _mark_overlaps(signals, starts)
    cohorts = {
        "first": [s for s in signals if s["signal_type"] == "first"],
        "repeat": [s for s in signals if s["signal_type"] == "repeat"],
        "add_on": [s for s in signals if s["status"] == "add_on"],
        "skipped": [s for s in signals if s["status"] == "skipped"],
    }
    counts = {
        "episodes": len(episodes),
        "signal_days": len(signals),
        "repeats": len(cohorts["repeat"]),
        **{
            k: sum(e[k] for e in episodes)
            for k in (
                "entries",
                "add_ons",
                "skipped",
                "pending",
                "unrecovered",
                "exit_censored",
                "auditor_eligible",
            )
        },
        "unmatched": sum(e["control_date"] is None for e in episodes),
        "incomplete_20": sum(r["forward"]["20"]["net_return"] is None for r in signals),
    }
    return {
        "schema": "rebound_report/1.0",
        "trade_authorization": "NOT_AUTHORIZED",
        "design": {k: v for k, v in study.items() if k != "bars"},
        "sample": {
            "start": day(study, 0),
            "end": study["bars"][-1]["date"],
            "sessions": len(study["bars"]),
        },
        "counts": counts,
        "episodes": episodes,
        "signals": signals,
        "paths": _path_summary(study, episodes),
        "forward": {
            name: {str(h): _forward_summary(study, rows, h) for h in HORIZONS}
            for name, rows in cohorts.items()
        },
        "notes": [
            "Net returns include both transaction charges. MFE and MAE use gross closes including entry.",
            "Hypothetical windows start at the lagged close even for skipped signals. Repeats include add-ons and skips.",
            "Episode means have equal weight. Pointwise 95% bootstrap intervals assume independent episodes. Windows can overlap across episodes.",
            "Recovery durations exclude unrecovered observations. The auditor receives eligible fill-to-recovery dates only.",
            "Same-spend timing uses realized entries retrospectively. Historical matches may share returns and do not establish causality.",
        ],
    }
