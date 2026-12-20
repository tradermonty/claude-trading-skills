"""Findings and the lead summary. Predeclared scenarios only; hindsight scenarios stay diagnostic."""

from __future__ import annotations

FOOTER = (
    "Descriptive estimates only. No uncertainty test or research disposition; use "
    "trading-strategy-auditor. Not a trade instruction."
)
MIN_AUDITOR_DAYS = 126
RETROSPECTIVE_KEYS = ("scenarios", "grids", "leave_one_out", "stress_windows", "risk_limits")


def pp(x):
    if 0 < x < 0.0005:
        return f"{x * 100.0:.3g}%"
    return "%.1f%%" % (x * 100.0 + 0.0)


def _summary_ids(rows):
    out = []
    for r in rows:
        if r["kind"] == "base" or (
            r["source"] != "generated"
            and not r["diagnostic"]
            and r["selection_status"] == "predeclared"
        ):
            out.append(r["id"])
    return out


def _weights_text(weights):
    return ", ".join(f"{k} {pp(v)}" for k, v in weights.items() if v > 0)


def _what_changed(r, by_id):
    if r["kind"] == "base":
        return "base: " + _weights_text(r["weights"])
    moves = "; ".join(
        "{} from {} to {}".format(pp(m["weight"]), m["from"], m["to"]) for m in r["moves"]
    )
    return "{}: moves {} (parent {}); resulting weights: {}".format(
        r["id"], moves, r["parent"], _weights_text(r["weights"])
    )


def _corr_lookup(report):
    out = {}
    for p in report["redundancy"]["returns"]["pairs"]:
        out[(p["a"], p["b"])] = out[(p["b"], p["a"])] = p
    return out


def _what_overlaps(r, by_id, corr, overlap, snaps):
    cand = r["candidate"]
    parent = by_id.get(r["parent"]) if r["parent"] else None
    if cand is None or parent is None:
        return "{}: no candidate to compare".format(r["id"])
    peers = [s for s, w in parent["weights"].items() if w > 0 and s != cand]
    parts = []
    for s in peers:
        p = corr.get((cand, s))
        if p is None:
            continue
        value = p["correlation"]["value"]
        text = (
            "undefined ({})".format(p["correlation"]["undefined_reason"])
            if value is None
            else f"{value:.2f}"
        )
        tag = " [{}]".format(p["class"]) if p["class"] != "none" else ""
        parts.append(f"{s} {text}{tag}")
    held = [(s, overlap.get(cand, {}).get(s, "unknown")) for s in peers if s in overlap]
    if not held:
        holdings = "holdings overlap unknown"
    else:
        holdings = "holdings overlap " + ", ".join(
            "{} {}".format(s, v if v == "unknown" else pp(v)) for s, v in held
        )
    partial = [s for s in [cand] + peers if (snaps.get(s) or {}).get("partial")]
    if partial and held:
        holdings += " (lower bound: partial snapshot for " + ", ".join(partial) + ")"
    div = r["diversification"] or ""
    return "{}: returns correlation with {}; {}{}".format(
        r["id"],
        "; ".join(parts) or "no peers",
        holdings,
        ("; diversification " + div) if div else "",
    )


def _cash_passive(r):
    lines = []
    for key in ("cash_alternative", "passive_alternative"):
        comp = r["comparisons"].get(key)
        if comp is None:
            continue
        d = comp["differences"]
        parts = [
            d[m]["label"]
            for m in ("total_return", "max_drawdown", "volatility")
            if d[m]["change"] is not None
        ]
        tie = all(d[m]["tie"] for m in d if d[m]["change"] is not None)
        lines.append(
            "vs {} ({}): {}".format(
                key.replace("_", " "),
                comp["scenario_id"],
                "tie on every metric" if tie else "; ".join(parts),
            )
        )
    return "{}: {}".format(
        r["id"], " | ".join(lines) if lines else "no cash or passive comparison for this scenario"
    )


def _stress_line(r):
    key = "cash_alternative" if "cash_alternative" in r["comparisons"] else "base"
    comp = r["comparisons"].get(key)
    if comp is None:
        return "{}: no comparison".format(r["id"])
    st = comp["stress"]
    versus = "vs {} ({})".format(key.replace("_", " "), comp["scenario_id"])
    inside = ", ".join(f"{w['window']} n={w['days']}" for w in st["windows"]) or "no windows"
    counts = f"observations inside: {inside}; outside: n={st['normal_days']}"
    if st["status"] != "verified":
        return "{} {}: unverified ({}); {}".format(r["id"], versus, st["reason"], counts)
    crisis = ", ".join(f"{k} {v * 100.0:+.1f} pp" for k, v in st["crisis_benefit"].items())
    conc = st["single_episode_concentration"]
    extra = "; concentrated in one episode" if conc["flag"] else ""
    return "{} {}: crisis difference {}; normal-period drag {:+.1f} pp a year{}; {}".format(
        r["id"], versus, crisis, st["normal_period_drag"] * 100.0, extra, counts
    )


def _limits_line(r):
    """Breach, within-limit and not-evaluated limits apart. Never "no breach" while one is open."""
    rows = r["limit_checks"]
    if not rows:
        return "{}: no limits declared".format(r["id"])
    hits = [x for x in rows if x["status"] == "breach"]
    within = [x for x in rows if x["status"] == "within_limit"]
    open_ = [x for x in rows if x["status"] == "not_evaluated"]
    parts = []
    if hits:
        parts.append(
            "breach: "
            + "; ".join(
                "{} {:.4f} above limit {:.4f} (+{:.2f} pp, {})".format(
                    x["limit"],
                    x["value"],
                    x["limit_value"],
                    x["excess_percentage_points"],
                    "predeclared" if x["predeclared"] else "not predeclared",
                )
                for x in hits
            )
        )
    elif not open_:
        parts.append("no breach")
    if within:
        parts.append("within limit: " + ", ".join(x["limit"] for x in within))
    if open_:
        parts.append(
            "not evaluated: "
            + ", ".join("{} ({})".format(x["limit"], x.get("reason") or "undefined") for x in open_)
        )
    return "{}: {}".format(r["id"], " / ".join(parts))


def _snapshot_gaps(holdings):
    """Holdings snapshots that exist but cannot support a number, or only a lower bound."""
    out = []
    for sid, snap in sorted(holdings["snapshots"].items()):
        if snap["status"] == "unusable":
            out.append(
                "holdings snapshot for {} is unusable ({}): its overlap is unknown, not zero".format(
                    sid, ", ".join(snap["problems"])
                )
            )
        elif snap["partial"]:
            out.append(
                "holdings snapshot for {} covers {} of the strategy: overlap and concentration "
                "built from it are lower bounds".format(sid, pp(snap["coverage"]))
            )
    return out


def _missing(report, model):
    out = []
    holdings = report["redundancy"]["holdings"]
    if holdings["status"] == "no_holdings_supplied":
        out.append("no holdings snapshots: instrument overlap is unknown")
    if not model.stress_windows:
        out.append("no stress windows declared: stress behavior is unverified")
    days = report["alignment"]["aligned_return_days"]
    if days < MIN_AUDITOR_DAYS:
        out.append(
            f"{days} aligned return days, below the auditor's minimum of {MIN_AUDITOR_DAYS} for an export"
        )
    hind = [r["id"] for r in report["scenarios"] if r["diagnostic"] and r["source"] != "generated"]
    if hind:
        out.append("hindsight scenarios are diagnostic only: " + ", ".join(hind))
    out += _snapshot_gaps(holdings)
    if any(
        r["holdings_concentration"]["unclassified_sector_weight"] > 0 for r in report["scenarios"]
    ):
        out.append(
            "Some holdings lack sector labels, so affected sector totals are lower bounds. "
            "See unclassified_sector_weight for each scenario."
        )
    open_limits, open_scenarios = {}, set()
    for r in report["scenarios"]:
        for x in r["limit_checks"]:
            if x["status"] == "not_evaluated":
                open_limits.setdefault(x["limit"], set()).add(x.get("reason") or "undefined")
                open_scenarios.add(r["id"])
    if open_limits:
        out.append(
            "risk limit not evaluated: {} ({} scenario{}; reason: {})".format(
                ", ".join(sorted(open_limits)),
                len(open_scenarios),
                "" if len(open_scenarios) == 1 else "s",
                ", ".join(sorted(set().union(*open_limits.values()))),
            )
        )

    def unknown_ids(field):
        return [
            s["id"] for s in report["strategies"] if s.get("exposure", {}).get(field) == "unknown"
        ]

    leverage = unknown_ids("embedded_leverage")
    shorts = unknown_ids("shorts")
    if leverage and leverage == shorts:
        out.append("embedded leverage and shorts unknown for: " + ", ".join(leverage))
    else:
        if leverage:
            out.append("embedded leverage unknown for: " + ", ".join(leverage))
        if shorts:
            out.append("shorts unknown for: " + ", ".join(shorts))
    return out


def _findings(report, model):
    out = []
    rows = report["scenarios"]
    hind = [r["id"] for r in rows if r["diagnostic"] and r["source"] != "generated"]
    if hind:
        out.append(
            {
                "code": "selection_bias",
                "detail": "chosen after viewing outcomes; diagnostic, potential selection bias",
                "scenario_ids": hind,
            }
        )
    for note in model.notes:
        if note["code"] == "tolerance_loosened_retrospectively":
            out.append({"code": note["code"], "detail": note["detail"], "scenario_ids": []})
    retro = [
        k
        for k in RETROSPECTIVE_KEYS
        if model.manifest.get(k)
        and not (model.provenance.get(k) or {}).get("fixed_before_outcomes")
    ]
    if retro:
        out.append(
            {
                "code": "retrospective_inputs",
                "detail": "not marked fixed before outcomes: " + ", ".join(retro),
                "scenario_ids": [],
            }
        )
    clones = [p for p in report["redundancy"]["returns"]["pairs"] if p["class"] != "none"]
    for p in clones:
        out.append(
            {
                "code": "redundant_returns",
                "detail": "{} and {}: {}".format(p["a"], p["b"], p["class"]),
                "scenario_ids": [],
            }
        )
    flagged = [r["id"] for r in rows if r["risk"]["flag"]["flag"]]
    if flagged:
        out.append(
            {
                "code": "capital_balanced_risk_concentrated",
                "detail": "risk share far above capital weight",
                "scenario_ids": flagged,
            }
        )
    open_limits = [
        r["id"] for r in rows if any(x["status"] == "not_evaluated" for x in r["limit_checks"])
    ]
    if open_limits:
        out.append(
            {
                "code": "risk_limit_not_evaluated",
                "detail": "a declared limit could not be evaluated; it is not a pass",
                "scenario_ids": open_limits,
            }
        )
    breaches = [r["id"] for r in rows if any(x["breach"] for x in r["limit_checks"])]
    if breaches:
        out.append(
            {
                "code": "risk_limit_breach",
                "detail": "a declared limit is exceeded",
                "scenario_ids": breaches,
            }
        )
    if report["alignment"]["mode"] == "common_window":
        out.append(
            {
                "code": "common_window",
                "detail": "a user-requested common window excluded rows; see alignment.exclusions",
                "scenario_ids": [],
            }
        )
    return out


def add_findings_and_summary(report, model):
    rows = report["scenarios"]
    by_id = {r["id"]: r for r in rows}
    corr = _corr_lookup(report)
    overlap = report["redundancy"]["holdings"]["overlap_matrix"]
    snaps = report["redundancy"]["holdings"]["snapshots"]
    ids = _summary_ids(rows)
    chosen = [by_id[i] for i in ids]
    candidates = [r for r in chosen if r["kind"] != "base"]
    report["findings"] = _findings(report, model)
    report["summary"] = {
        "scenario_ids": ids,
        "what_changed": [{"scenario_id": r["id"], "text": _what_changed(r, by_id)} for r in chosen],
        "what_overlaps": [
            {"scenario_id": r["id"], "text": _what_overlaps(r, by_id, corr, overlap, snaps)}
            for r in candidates
        ],
        "cash_and_passive": [
            {"scenario_id": r["id"], "text": _cash_passive(r)} for r in candidates
        ],
        "crisis_and_drag": [{"scenario_id": r["id"], "text": _stress_line(r)} for r in candidates],
        "limit_breaches": [{"scenario_id": r["id"], "text": _limits_line(r)} for r in chosen],
        "missing_evidence": _missing(report, model),
        "footer": FOOTER,
    }
