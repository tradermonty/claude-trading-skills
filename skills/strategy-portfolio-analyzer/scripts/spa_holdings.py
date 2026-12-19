"""Look-through holdings: snapshot selection, shared long-only weight and concentration.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
Holdings are lower-level evidence than returns and are reported in a separate section.
"""

from __future__ import annotations

import hashlib
import math
import re

import spa_io

CASH_ID = "CASH"
INSTRUMENT_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
LEVERAGE_CAP = 1.0 + 1e-6


def parse_snapshot(raw):
    """Parse ``instrument_id,weight[,sector]``. Returns weights, sectors and problem codes."""
    out = {"weights": {}, "sectors": {}, "problems": []}
    try:
        header, rows = spa_io.read_csv_rows(raw)
    except spa_io.CsvError as exc:
        out["problems"].append("ragged_row" if exc.reason == "ragged_row" else "schema_invalid")
        return out
    if "instrument_id" not in header or "weight" not in header:
        out["problems"].append("schema_invalid")
        return out
    ii, wi = header.index("instrument_id"), header.index("weight")
    si = header.index("sector") if "sector" in header else None
    problems = set()
    for row in rows:
        ident = row[ii].strip() if ii < len(row) else ""
        weight = spa_io.parse_number(row[wi].strip()) if wi < len(row) else None
        if not INSTRUMENT_RE.fullmatch(ident):
            problems.add("invalid_instrument_id")
            continue
        if weight is None:
            problems.add("invalid_weight")
            continue
        if ident in out["weights"]:
            problems.add("duplicate_instrument")
            continue
        out["weights"][ident] = weight
        sector = row[si].strip() if si is not None and si < len(row) else ""
        if sector and ident != CASH_ID:
            out["sectors"][ident] = sector
    if any(w < 0 for w in out["weights"].values()):
        problems.add("shorts_not_supported")
    elif math.fsum(out["weights"].values()) > LEVERAGE_CAP:
        problems.add("leverage_in_holdings")
    elif not problems and math.fsum(out["weights"].values()) <= 0.0:
        # No rows, or only zero weights: coverage 0 says nothing about what the strategy holds.
        # An explicit 100% cash line is coverage 1 and still gives an overlap of 0.
        problems.add("empty_snapshot")
    out["problems"] = sorted(problems)
    return out


def overlap(wa, wb):
    """Shared long-only weight over common non-cash instruments: sum of min(w_a, w_b)."""
    common = sorted(k for k in wa if k in wb and k != CASH_ID)
    return math.fsum(min(wa[k], wb[k]) for k in common)


def instrument_label(ident):
    return "inst-" + hashlib.sha256(ident.encode("utf-8")).hexdigest()[:8]


def select_snapshots(entries, strategy_ids, anchor, max_age_days, coverage_min):
    """Per strategy, the latest snapshot at or before the anchor (the decision time)."""
    out = {}
    for sid in strategy_ids:
        mine = sorted((e for e in entries if e["strategy_id"] == sid), key=lambda e: e["as_of"])
        usable = [e for e in mine if e["as_of"] <= anchor]
        later = [e["as_of"].isoformat() for e in mine if e["as_of"] > anchor]
        row = {
            "status": "missing",
            "as_of": None,
            "excluded_after_decision_time": later,
            "problems": [],
            "age_days": None,
            "stale": False,
            "coverage": None,
            "partial": False,
            "weights": None,
            "sectors": {},
        }
        out[sid] = row
        if not usable:
            continue
        chosen = usable[-1]
        parsed = chosen["parsed"]
        row["as_of"] = chosen["as_of"].isoformat()
        row["problems"] = parsed["problems"]
        row["age_days"] = (anchor - chosen["as_of"]).days
        row["stale"] = row["age_days"] > max_age_days
        if parsed["problems"]:
            row["status"] = "unusable"
            continue
        row["status"] = "ok"
        row["weights"] = parsed["weights"]
        row["sectors"] = parsed["sectors"]
        row["coverage"] = math.fsum(parsed["weights"].values())
        row["partial"] = row["coverage"] < coverage_min
    return out


def overlap_matrix(selected, strategy_ids):
    """Strategy by strategy overlap, ``unknown`` whenever either side has no usable snapshot."""
    matrix = {}
    for a in strategy_ids:
        matrix[a] = {}
        for b in strategy_ids:
            wa, wb = selected[a]["weights"], selected[b]["weights"]
            if wa is None or wb is None:
                matrix[a][b] = "unknown"
            else:
                matrix[a][b] = overlap(wa, wb)
    return matrix


def concentration(weights, selected, sector_exposures, cash_ids):
    """Aggregate look-through weights for one scenario (non-cash names, sectors, HHI)."""
    names, sectors = {}, {}
    cash_weight = 0.0
    lower_bound = False
    sector_lower_bound = False
    unclassified = 0.0
    for sid, w in sorted(weights.items()):
        if w <= 0.0:
            continue
        if sid in cash_ids:
            cash_weight += w
            continue
        snap = selected.get(sid)
        if snap is not None and snap["weights"] is not None:
            if snap["partial"]:
                lower_bound = True  # the snapshot covers only part of the strategy
                sector_lower_bound = True
            for ident, hw in snap["weights"].items():
                if ident == CASH_ID:
                    cash_weight += w * hw
                    continue
                names[ident] = names.get(ident, 0.0) + w * hw
                sector = snap["sectors"].get(ident)
                if sector:
                    sectors[sector] = sectors.get(sector, 0.0) + w * hw
                else:
                    unclassified += w * hw
            continue
        exposures = sector_exposures.get(sid, {})
        for sector, ew in exposures.items():
            sectors[sector] = sectors.get(sector, 0.0) + w * ew
        if math.fsum(exposures.values()) < 1.0 - 1e-12:
            sector_lower_bound = True
        lower_bound = True
    ranked = sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "lower_bound": lower_bound,
        "sector_lower_bound": sector_lower_bound or unclassified > 0.0,
        "unclassified_sector_weight": unclassified,
        "cash_weight": cash_weight,
        "name_count": len(names),
        "top1_weight": ranked[0][1] if ranked else None,
        "top5_weight": math.fsum(v for _k, v in ranked[:5]) if ranked else None,
        "top10_weight": math.fsum(v for _k, v in ranked[:10]) if ranked else None,
        "hhi": math.fsum(v * v for _k, v in ranked) if ranked else None,
        "top_names": [{"label": instrument_label(k), "weight": v} for k, v in ranked[:5]],
        "sectors": {k: sectors[k] for k in sorted(sectors)},
    }
