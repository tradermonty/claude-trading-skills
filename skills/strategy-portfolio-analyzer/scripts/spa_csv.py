"""CSV writers for scenario NAVs, weight audit trails and the correlation and overlap matrices.

Numbers are written with ``repr(float)``, so the files are byte-identical across platforms.
"""

from __future__ import annotations

NAV_HEADER = "date,nav,net_return,nav_before_incremental_costs,incremental_cost,turnover_one_way"
UNKNOWN = "unknown"


def _num(x):
    return "" if x is None else repr(float(x))


def nav_csv(dates, sim):
    """One row per date, anchor first. Net NAV after incremental costs; not auditor input."""
    lines = [NAV_HEADER]
    for t, d in enumerate(dates):
        net = sim["net_returns"][t - 1] if t > 0 else None
        lines.append(
            ",".join(
                [
                    d.isoformat(),
                    repr(float(sim["nav"][t])),
                    _num(net),
                    repr(float(sim["nav_before_costs"][t])),
                    repr(float(sim["costs"][t])),
                    repr(float(sim["turnover"][t])),
                ]
            )
        )
    return "\n".join(lines) + "\n"


def trail_csv(dates, sleeve_ids, rows):
    head = ["date", "t", "phase", "nav_pre", "nav_post", "cost", "turnover"]
    head += ["weight_" + s for s in sleeve_ids] + ["trade_" + s for s in sleeve_ids]
    lines = [",".join(head)]
    for r in rows:
        cells = [dates[r["t"]].isoformat(), str(r["t"]), r["phase"]]
        cells += [repr(float(r[k])) for k in ("nav_pre", "nav_post", "cost", "turnover")]
        cells += [repr(float(x)) for x in r["weights"]] + [repr(float(x)) for x in r["trades"]]
        lines.append(",".join(cells))
    return "\n".join(lines) + "\n"


def matrix_csv(ids, matrix, undefined_text="undefined"):
    lines = ["," + ",".join(ids)]
    for a in ids:
        cells = []
        for b in ids:
            v = matrix[a][b]
            cells.append(
                v if isinstance(v, str) else (undefined_text if v is None else repr(float(v)))
            )
        lines.append(a + "," + ",".join(cells))
    return "\n".join(lines) + "\n"


def rolling_csv(dates, window, pairs):
    """``pairs`` is a list of (a, b, values); values[k] is the correlation ending on dates[window + k]."""
    lines = ["date,a,b,correlation"]
    for a, b, values in pairs:
        for k, v in enumerate(values):
            lines.append(f"{dates[window + k].isoformat()},{a},{b},{_num(v)}")
    return "\n".join(lines) + "\n"
