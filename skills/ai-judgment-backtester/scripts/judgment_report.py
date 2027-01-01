"""Render a compact research report. Full candidate records stay in the JSON bundle."""

from __future__ import annotations


def _safe(symbol):
    # Escape table separators, HTML, Markdown links and other user-supplied markup.
    return "".join(c if c.isalnum() or c in ".-" else f"&#{ord(c)};" for c in symbol[:64])


def _n(value, scale=1):
    return "n/a" if value is None else f"{value * scale:,.2f}"


def _list(values):
    return ", ".join(_safe(s) for s in values[:12]) + (" ..." if len(values) > 12 else "") or "-"


def _comparisons(result):
    yield "## Paired results after costs (USD)"
    yield ""
    yield "Each difference subtracts the second policy from the first. Only complete pairs count."
    yield "The 95% range resamples session groups. Small samples cannot establish an edge."
    yield ""
    yield "| Comparison | Days | Groups | Net difference | Per day | Eligible | Per eligible | Win/tie/loss | 95% range per day | Coverage or outcome |"
    yield "|---|---:|---:|---:|---:|---:|---:|---|---|---|"
    for name, pair in result["comparisons"].items():
        interval = pair["mean_day_delta_interval_95"]
        bounds = " to ".join(_n(v) for v in interval) if interval else "n/a"
        yield (
            f"| {name} | {pair['paired_days']}/{pair['total_days']} | {pair['independent_groups']} | "
            f"{_n(pair['total_delta'])} | {_n(pair['mean_day_delta'])} | "
            f"{pair['eligible'] if pair['same_clock'] else 'different clocks'} | "
            f"{_n(pair['delta_per_eligible'])} | {pair['wins']}/{pair['ties']}/{pair['losses']} | {bounds} | {pair['status']} |"
        )


def _diagnostics(arms):
    yield "## Portfolio paths and selection diagnostics"
    yield ""
    yield "Drawdown and exposure cover each observed cash path, including skipped decisions."
    yield "Fill rate counts completed round trips per selection. Abstentions use all eligible rows."
    yield "Selected means include known unfilled attempts at zero. Excursions use completed trades only."
    yield ""
    yield "| Policy | Eligible | Missing | Selected | Filled | Fill % | Abstain % | Drawdown % | Exposure % | Mean selected USD | Mean filled USD | MAE % | MFE % | Median / p95 ms |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"
    for name, arm in arms.items():
        m = arm["metrics"]
        f, lat = m["filled_only"], m["latency_ms"]
        yield (
            f"| {name} | {m['eligible']} | {m['missing']} | {m['selected']} | {m['filled']} | "
            f"{_n(m['fill_rate'], 100)} | {_n(m['abstention_rate'], 100)} | {_n(arm['drawdown_pct'])} | "
            f"{_n(arm['exposure_pct'])} | {_n(m['selected_only']['mean_net'])} | {_n(f['mean_net'])} | "
            f"{_n(f['mean_mae_pct'])} | {_n(f['mean_mfe_pct'])} | {_n(lat['median'])} / {_n(lat['p95'])} |"
        )


def _picks(pair):
    yield "| Day | First policy | Second policy | Added | Displaced | First net | Second net | Difference |"
    yield "|---|---|---|---|---|---:|---:|---:|"
    for d in pair["days"][:30]:
        a, b = (d["treatment_net"], d["control_net"]) if d["complete"] else (None, None)
        yield (
            f"| {d['session_id']} | {_list(d['treatment_selected'])} | {_list(d['control_selected'])} | "
            f"{_list(d['added'])} | {_list(d['displaced'])} | {_n(a)} | {_n(b)} | {_n(d['delta'])} |"
        )


def _when(a):
    return f"{a['entry_at'] or a['reason']} ({_n(a['net'])} USD)"


def _omissions(result, base, pair):
    # Show only realized outcomes under the comparer, never invent a price
    # or quantity for a name the comparer did not actually hold.
    by_id = {row["id"]: row for row in result["arms"][base]["rows"] if row["selected"]}
    count = 0
    for day in pair["days"][:30]:
        if not day["complete"]:
            continue
        for key in day["displaced_ids"]:
            row = by_id[key]
            if row["symbol"] not in day["displaced"] or row["execution"]["status"] != "filled":
                continue
            if count == 0:
                yield ""
                yield "Realized outcomes for names omitted by AI, measured in the comparison portfolio"
                yield ""
            classification = (
                "avoided loss" if row["net"] < 0 else "missed winner" if row["net"] > 0 else "flat"
            )
            yield f"- {day['session_id']} {_safe(row['symbol'])} — {_n(row['net'])} USD ({classification})"
            count += 1
            if count == 12:
                return


def _details(result):
    for base in ("features", "rules"):
        yield f"## AI compared with {base}"
        yield ""
        pair = result["comparisons"]["ai_vs_" + base]
        yield from _picks(pair)
        yield from _omissions(result, base, pair)
        yield ""
    yield "## Same shortlist, different decision times"
    yield ""
    shifts = result["comparisons"]["timing_only_vs_fixed_features"]["timing_changes"]
    if not shifts:
        yield "No paired timing changes in explicitly linked episodes."
    for row in shifts[:30]:
        yield (
            f"- {row['session_id']} {_safe(row['symbol'])} had {_when(row['control'])} "
            f"under fixed selection. The timing filter produced {_when(row['treatment'])}."
        )
    yield ""
    yield "## Exclusions and execution limits"
    yield ""
    for name, arm in result["arms"].items():
        m = arm["metrics"]
        reasons = [
            f"{k} ({v})"
            for category in ("exclusions", "unfilled")
            for k, v in sorted(m[category].items())
        ]
        yield f"- {name} — {', '.join(reasons) or 'none'}"
    yield ""
    yield f"Matched monitor changes under audit only — {result['monitor']['events']}."
    yield "Tables show up to 30 sessions or timing changes and 12 symbols per cell."
    yield "Missing pairs are omitted from differences. An observed no-trade counts as zero."
    yield "See results.json for all attempts and exclusions when saving a bundle."


def render(result):
    p = result["plan"]
    return "\n".join(
        [
            "# AI judgment replay",
            "",
            f"**{result['mode']}** · {p['strategy']} · {len(p['watchlist'])} symbols · "
            f"{p['slots']} slots · {_n(p['initial_capital'])} USD per policy",
            "",
            f"Every {p['cadence_seconds']} s, wait {p['review_ms']} ms for review, then allow "
            f"{p['delay_ms']} ms for execution. Use the next ask and the first bid after holding "
            f"{p['hold_seconds']} s. Apply {p['slippage_bps']} bp slippage and {p['fee_bps']} bp fees per side.",
            "",
            *_comparisons(result),
            "",
            *_diagnostics(result["arms"]),
            "",
            *_details(result),
            "",
            f"Frozen plan `{result['plan_digest']}`",
            "",
            f"Experiment `{result['input_digest']}`",
            "",
        ]
    )
