"""Date-balanced event summaries with overlapping holding periods."""

from collections import Counter, defaultdict
from math import sqrt
from statistics import fmean


def interval(series, horizon):
    dates = sorted(series)
    n = len(dates)
    if n < 10 or dates[-1] - dates[0] < 2 * horizon:
        return None
    mean = fmean(series.values())
    residual = {d: x - mean for d, x in series.items()}
    variance = sum(x * x for x in residual.values())
    for day, x in residual.items():
        for lag in range(1, horizon):
            variance += 2 * (1 - lag / horizon) * x * residual.get(day - lag, 0)
    if variance <= 0:
        return None
    margin = 1.96 * sqrt(variance / (n * (n - 1)))
    return [mean - margin, mean + margin]


def groups(row):
    yield "all"
    reaction = row["direction"] + "/" + row["reaction"]
    yield reaction
    yield row["release_timing"]
    yield reaction + "/" + row["release_timing"]
    if row["busy"] is not None:
        density = "busy" if row["busy"] else "ordinary"
        yield density
        yield "/".join((row["direction"], row["reaction"], density))
    if row["E01"]:
        yield "E01"
        yield "E01/" + row["reaction"]
        yield "E01/busy" if row["busy"] else "E01/ordinary"
        if row["revenue_beat"] is not None:
            yield "E01/revenue_known"
    for label in ("E02", "E03"):
        if row[label]:
            yield label


def summarize(rows):
    cells = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for label in groups(row):
            for delay, results in row["outcomes"].items():
                for h, r in results.items():
                    cells[label, delay, h][row["index"]].append(r)
    output = []
    for (label, delay, h), by_date in sorted(cells.items()):
        reasons = Counter()
        usable = {}
        for day, items in by_date.items():
            chosen = []
            for item in items:
                if "reason" in item:
                    reasons[item["reason"]] += 1
                elif item["overlap"]:
                    reasons["overlap"] += 1
                else:
                    chosen.append(item)
            if chosen:
                usable[day] = chosen
        cell = {
            "group": label,
            "delay": int(delay),
            "horizon": int(h),
            "excluded": dict(reasons),
            "n_dates": len(usable),
            "n_events": sum(map(len, usable.values())),
            "net": {},
        }
        if usable:
            for cost in next(iter(usable.values()))[0]["net_excess"]:
                series = {d: fmean(r["net_excess"][cost] for r in rs) for d, rs in usable.items()}
                cell["net"][cost] = {
                    "mean": fmean(series.values()),
                    "interval95": interval(series, int(h)),
                }
        output.append(cell)
    return output
