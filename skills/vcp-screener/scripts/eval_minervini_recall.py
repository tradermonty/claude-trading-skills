#!/usr/bin/env python3
"""Recall benchmark: does the VCP screener surface Mark Minervini's published 2021 entries?

For each (symbol, entry_date) in references/minervini_2021_usic_entries.csv, run
``screen_vcp.analyze_stock`` as of each of the ``--window`` sessions before the entry
(the entry day itself is excluded, so nothing after the prior close is used). An entry
counts as recalled when, on any of those sessions, the result is a VCP (``valid_vcp`` or
``vcp_candidate``) and the close sits between ``--below``% under and ``--above``% over the
pivot.

Prices come from FMP at run time; nothing is cached in the repository.

Usage:
    python3 eval_minervini_recall.py --output-dir reports/
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DEFAULT_ENTRIES = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..",
    "references",
    "minervini_2021_usic_entries.csv",
)
MIN_BARS = 60
SETUP_MIN_BARS = 30  # the setup-candidate tier (and young-stock rule) needs 30 bars
STATUSES = ("candidate", "no_signal", "insufficient_data", "no_data")


def load_entries(path: str) -> list[tuple[str, str]]:
    with open(path, newline="") as f:
        rows = [line for line in f if line.strip() and not line.startswith("#")]
    return [(r["symbol"].strip().upper(), r["entry_date"].strip()) for r in csv.DictReader(rows)]


def judging_sessions(history: list[dict], entry_date: str, window: int = 10) -> list[str]:
    """Dates of the last ``window`` sessions strictly before ``entry_date`` (newest first)."""
    return [b["date"] for b in history if b["date"] < entry_date][:window]


def _as_of(history: list[dict], date: str) -> list[dict]:
    return [b for b in history if b["date"] <= date]


def evaluate_entry(
    symbol: str,
    entry_date: str,
    history: list[dict],
    spy_history: list[dict],
    analyze=None,
    window: int = 10,
    below_pct: float = 8.0,
    above_pct: float = 3.0,
) -> dict:
    """Judge one entry. ``history`` and ``spy_history`` are newest-first daily bars.

    Two tiers are reported: ``status`` for the strict VCP (``valid_vcp`` or
    ``vcp_candidate`` near the strict pivot, 60+ bars) and ``setup_status`` for the broader
    ``setup_candidate`` tier (VCP variant or cup/cheat at its pivot, 30+ bars).
    """
    if not history:
        return {
            "symbol": symbol,
            "entry_date": entry_date,
            "status": "no_data",
            "setup_status": "no_data",
        }
    days = judging_sessions(history, entry_date, window)
    newest = len(_as_of(history, days[0])) if days else 0
    if newest < SETUP_MIN_BARS:
        return {
            "symbol": symbol,
            "entry_date": entry_date,
            "status": "insufficient_data",
            "setup_status": "insufficient_data",
            "bars_before_entry": len(_as_of(history, days[0])) if days else 0,
        }
    # eligibility is per session: a recent listing may be judgeable on its newest sessions only
    strict_ok = newest >= MIN_BARS
    if analyze is None:
        import screen_vcp

        analyze = screen_vcp.analyze_stock
    from historical_scanner import build_quote_from_history
    from screen_vcp import YOUNG_STOCK_MAX_BARS, young_stock_trend_ok

    per_day, hits, setup_hits, setup_types = [], [], [], []
    strict_judged = setup_judged = 0  # sessions with usable data, per tier
    for d in days:
        h = _as_of(history, d)
        if len(h) < SETUP_MIN_BARS:  # recent listing: older sessions are too short to judge
            continue
        s = _as_of(spy_history, d)[: len(h)]
        # Invalid consumed price bars make a session unjudgeable, never a miss: the analyzer
        # returns None (gap recorded) or raises VCPPriceDataError / ValueError.
        try:
            res = analyze(symbol, h, build_quote_from_history(h, 0), s)
        except ValueError as exc:  # VCPPriceDataError is a ValueError
            res, why = None, str(exc)
        else:
            why = "price data unavailable"
        if res is None:
            per_day.append({"date": d, "unavailable": True, "reason": why[:120]})
            continue
        if len(h) >= MIN_BARS:
            strict_judged += 1
        vp = res.get("vcp_pattern") or {}
        pivot = vp.get("pivot_price")
        dist = (h[0]["close"] / pivot - 1) * 100 if pivot else None
        is_vcp = bool(res.get("valid_vcp") or res.get("vcp_candidate"))
        near = dist is not None and -below_pct <= dist <= above_pct
        if len(h) >= MIN_BARS and is_vcp and near:
            hits.append(d)
        sc = res.get("setup_candidate") or {}
        sdist = sc.get("distance_to_pivot_pct")
        if sc.get("data_available") is not False:
            setup_judged += 1
        # Apply the screener's own admission gate for recent listings (the young-stock rule)
        # and the configured band. The 200-day Trend Template gate is not applied, for
        # either tier, so this measures detection recall rather than full-pipeline recall.
        # Every detected pivot (the VCP variant's and the cup's) is judged against the
        # requested band, not the calculator's own fixed band, so --below/--above can widen
        # or narrow it without hiding a setup the calculator did not pick.
        admitted = len(h) >= YOUNG_STOCK_MAX_BARS or young_stock_trend_ok(h)
        pivots = [
            ("vcp", (sc.get("vcp_traits") or {}).get("pivot_price")),
            ("cup_with_handle", (sc.get("cup") or {}).get("pivot")),
        ]
        if sc.get("setup_type") and sdist is not None:  # analyzers that only report the pick
            pivots.append((sc["setup_type"], None))
        close = h[0]["close"]
        picked = None
        for name, piv in pivots:
            dd = (
                (close / piv - 1) * 100
                if piv
                else (sdist if name == sc.get("setup_type") else None)
            )
            if dd is not None and -below_pct <= dd <= above_pct:
                picked = name
                break
        if picked and admitted:
            setup_hits.append(d)
            setup_types.append(picked)
        per_day.append(
            {
                "date": d,
                "valid_vcp": bool(res.get("valid_vcp")),
                "vcp_candidate": bool(res.get("vcp_candidate")),
                "setup_candidate": bool(sc.get("candidate")),
                "setup_type": sc.get("setup_type"),
                "entry_zone": sc.get("entry_zone"),
                "pivot": pivot,
                "pct_from_pivot": round(dist, 2) if dist is not None else None,
                "num_contractions": vp.get("num_contractions"),
                "trend_raw_score": (res.get("trend_template") or {}).get("raw_score"),
                "reason": vp.get("error")
                or "; ".join((vp.get("validation") or {}).get("issues", [])),
            }
        )
    return {
        "symbol": symbol,
        "entry_date": entry_date,
        "status": (
            ("candidate" if hits else ("no_signal" if strict_judged else "no_data"))
            if strict_ok
            else "insufficient_data"
        ),
        "hit_dates": hits,
        # no session with usable setup data: unjudgeable, not a miss
        "setup_status": "candidate" if setup_hits else ("no_signal" if setup_judged else "no_data"),
        "setup_hit_dates": setup_hits,
        "setup_types": setup_types,
        "sessions_checked": len(days),
        "days": per_day,
    }


def summarize(results: list[dict]) -> dict:
    c = Counter(r["status"] for r in results)
    out = {k: c.get(k, 0) for k in STATUSES}
    out["evaluable"] = out["candidate"] + out["no_signal"]
    out["total"] = len(results)
    if any("setup_status" in r for r in results):
        sc = Counter(r.get("setup_status") for r in results)
        setup = {k: sc.get(k, 0) for k in STATUSES}
        setup["evaluable"] = setup["candidate"] + setup["no_signal"]
        out["setup"] = setup
    return out


def _render_md(results: list[dict], summary: dict, args) -> str:
    lines = [
        "# Minervini 2021 recall benchmark",
        "",
        f"- Generated: {datetime.now().isoformat(timespec='seconds')}",
        f"- Window: {args.window} sessions before entry; candidate band: -{args.below}% to +{args.above}% of pivot",
        f"- Recalled: {summary['candidate']} of {summary['evaluable']} evaluable entries "
        f"({summary['total']} total; {summary['insufficient_data']} insufficient history, {summary['no_data']} no data)",
    ]
    setup = summary.get("setup")
    if setup:
        lines.append(
            f"- Setup-candidate tier: {setup['candidate']} of {setup['evaluable']} evaluable entries "
            f"({setup['insufficient_data']} insufficient history, {setup['no_data']} no data)"
        )
    lines += [
        "",
        "| Symbol | Entry | Strict VCP | Setup tier | Setup type | Hit dates | Last-session reason |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        last = (r.get("days") or [{}])[0]
        types = ", ".join(sorted({t for t in r.get("setup_types") or [] if t}))
        hits = sorted(
            set((r.get("hit_dates") or []) + (r.get("setup_hit_dates") or [])), reverse=True
        )
        lines.append(
            f"| {r['symbol']} | {r['entry_date']} | {r['status']} | {r.get('setup_status', '-')} | {types} "
            f"| {', '.join(hits)} | {(last.get('reason') or '')[:80]} |"
        )
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--entries", default=DEFAULT_ENTRIES)
    p.add_argument("--window", type=int, default=10)
    p.add_argument("--below", type=float, default=8.0, help="max %% below pivot (default 8)")
    p.add_argument("--above", type=float, default=3.0, help="max %% above pivot (default 3)")
    p.add_argument(
        "--history-days", type=int, default=2000, help="trading days of history to fetch"
    )
    p.add_argument("--output-dir", default="reports/")
    p.add_argument("--api-key", default=None)
    args = p.parse_args(argv)

    from fmp_client import FMPClient

    try:
        client = FMPClient(api_key=args.api_key)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    entries = load_entries(args.entries)
    spy = (client.get_historical_prices("SPY", days=args.history_days) or {}).get(
        "historical"
    ) or []
    if not spy:
        print("ERROR: could not fetch SPY history", file=sys.stderr)
        return 1
    results = []
    for sym, ed in entries:
        hist = (client.get_historical_prices(sym, days=args.history_days) or {}).get(
            "historical"
        ) or []
        r = evaluate_entry(
            sym, ed, hist, spy, window=args.window, below_pct=args.below, above_pct=args.above
        )
        results.append(r)
        print(f"{sym:6s} {ed}  {r['status']}", flush=True)
    summary = summarize(results)
    os.makedirs(args.output_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    base = os.path.join(args.output_dir, f"vcp_minervini_recall_{stamp}")
    with open(base + ".json", "w") as f:
        json.dump({"summary": summary, "results": results}, f, indent=1)
    with open(base + ".md", "w") as f:
        f.write(_render_md(results, summary, args))
    print(json.dumps(summary))
    print(f"wrote {base}.md / .json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
