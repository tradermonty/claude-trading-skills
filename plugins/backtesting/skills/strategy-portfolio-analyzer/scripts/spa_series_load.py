"""Strategy entries, series files, window alignment, holdings and sector inputs.

All files are untrusted: each is read through spa_io.safe_read, bound to its declared SHA-256 and
validated with the auditor's probes before any number is used.
"""

from __future__ import annotations

import math
import re

import spa_check as C
import spa_holdings as H
import spa_io
import spa_series as S

ROLES = ("strategy", "cash", "passive_control")
VALUE_COLUMNS = ("nav", "net_return")
FLOW_TREATMENTS = ("none", "returns_are_flow_adjusted")
EXPOSURE_STATES = ("none", "present", "unknown")
VERSION_RE = re.compile(r"^\S{1,128}$")
SESSION_FAIL_STATUS = "FAIL"
SECTOR_SUM_TOL = 1e-9


def read_bound(chk, base_dir, entry, path, budget):
    """Read ``entry['path']`` under ``base_dir`` and verify its SHA-256. None on any problem."""
    rel, digest = entry.get("path"), entry.get("sha256")
    reason, data = spa_io.safe_read(base_dir, rel, budget)
    if reason is not None:
        code = "unreadable" if reason == "not_regular_file" else reason
        chk.err(code, path + ".path", reason)
        return None
    if not isinstance(digest, str) or not spa_io.HEX64_RE.fullmatch(digest):
        chk.bad(path + ".sha256", "must be 64 lowercase hex characters")
        return None
    if spa_io.sha256_hex(data) != digest:
        chk.err(
            "sha256_mismatch", path + ".sha256", "file content does not match the declared hash"
        )
        return None
    return data


def _strategy_core(chk, raw, path):
    sid = raw.get("id")
    if not isinstance(sid, str) or not C.ID_RE.fullmatch(sid):
        chk.bad(path + ".id", "must match the strategy ID rule")
        sid = None
    run_id = raw.get("run_id")
    if run_id is not None and not (isinstance(run_id, str) and C.RUN_ID_RE.fullmatch(run_id)):
        chk.bad(path + ".run_id", "must match the run-ID rule or be null")
    version = raw.get("version")
    if not C.text_ok(version, 128) or not VERSION_RE.fullmatch(version):
        chk.bad(path + ".version", "must be a string without whitespace, at most 128 characters")
    prov = raw.get("provenance")
    if not isinstance(prov, dict) or not C.text_ok(prov.get("producer"), 64):
        chk.bad(path + ".provenance", "needs a producer string of at most 64 characters")
        prov = {"producer": None}
    else:
        for key in ("producer_version", "note"):
            C.check_text(chk, prov.get(key), f"{path}.provenance.{key}")
    return sid, run_id, version, prov


def _enum(chk, raw, key, allowed, path):
    value = raw.get(key)
    if value not in allowed:
        chk.bad(path + "." + key, "must be one of " + ", ".join(allowed))
    return value


def _strategy(chk, raw, i, model):
    path = f"strategies[{i}]"
    if not isinstance(raw, dict):
        chk.bad(path, "must be an object")
        return None
    sid, run_id, version, prov = _strategy_core(chk, raw, path)
    name = C.get_str(chk, raw, "name", path, 120)
    role = _enum(chk, raw, "role", ROLES, path)
    column = _enum(chk, raw, "value_column", VALUE_COLUMNS, path)
    flow = _enum(chk, raw, "flow_treatment", FLOW_TREATMENTS, path)
    if raw.get("basis") != "net" or raw.get("internal_costs") != "included_in_net_returns":
        chk.err(
            "mixed_gross_net", path, "basis must be net and internal_costs included_in_net_returns"
        )
    if not isinstance(raw.get("total_return"), bool):
        chk.bad(path + ".total_return", "must be true or false")
    if raw.get("return_unit") != "decimal":
        chk.bad(path + ".return_unit", "must be decimal")
    if raw.get("currency") != model.currency:
        chk.err("currency_mismatch", path + ".currency", "must equal the manifest currency")
    cap = raw.get("initial_capital")
    start = raw.get("start_date")
    if column == "net_return" and not (C.is_number(cap) and cap > 0 and S.parse_date(start)):
        chk.bad(path, "a net_return series needs initial_capital and start_date")
    exposure = raw.get("exposure")
    if exposure is None:
        exposure = {}
    if not isinstance(exposure, dict):
        chk.bad(path + ".exposure", "must be an object")
        exposure = {}
    exp = {k: exposure.get(k, "unknown") for k in ("embedded_leverage", "shorts")}
    if any(v not in EXPOSURE_STATES for v in exp.values()):
        chk.bad(path + ".exposure", "values must be none, present or unknown")
    if sid is None:
        return None
    return {
        "id": sid,
        "name": name,
        "version": version,
        "run_id": run_id,
        "role": role,
        "provenance": prov,
        "path": raw.get("path"),
        "sha256": raw.get("sha256"),
        "value_column": column,
        "flow_treatment": flow,
        "basis": raw.get("basis"),
        "internal_costs": raw.get("internal_costs"),
        "total_return": raw.get("total_return"),
        "currency": raw.get("currency"),
        "initial_capital": cap,
        "start_date": start,
        "exposure": exp,
        "_index": i,
    }


def parse_strategies(chk, raw, model):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        chk.bad("strategies", "must be a list of 1 to 20 strategies")
        return []
    out, seen = [], set()
    for i, item in enumerate(raw):
        entry = _strategy(chk, item, i, model)
        if entry is None:
            continue
        if entry["id"] in seen:
            chk.err("duplicate_id", f"strategies[{i}].id", entry["id"])
            continue
        seen.add(entry["id"])
        out.append(entry)
    flags = {
        s["total_return"]
        for s in out
        if s["role"] != "cash" and isinstance(s["total_return"], bool)
    }
    if len(flags) > 1:
        chk.err(
            "dividend_treatment_mismatch",
            "strategies",
            "total_return differs among non-cash strategies",
        )
    return out


def sleeve_list(model):
    sleeves = []
    for s in model.strategy_entries:
        kind = "cash" if s["role"] == "cash" else s["role"]
        sleeves.append({"id": s["id"], "kind": kind, "name": s["name"], "entry": s})
    if model.cash_mode == "declared_zero":
        sleeves.append(
            {"id": "cash", "kind": "cash", "name": "Cash (declared zero yield)", "entry": None}
        )
    return sleeves


def _cut_data(data, cutoff):
    """A copy of the parsed series that keeps only the rows dated on or before ``cutoff``."""
    cut = S.SeriesData()
    cut.value_column = data.value_column
    cut.extra_columns = data.extra_columns
    cut.rows = [r for r in data.rows if r[0] <= cutoff]
    return cut


def _failed_probes(probes):
    return [p for p in probes if p["id"] != "coverage" and p["status"] == SESSION_FAIL_STATUS]


def _validate_one(chk, model, s, raw):
    """Validate one series file. Returns (meta, rows, total_rows) or None when it is rejected.

    The whole file is hashed and its CSV structure (columns, dates, values, order, duplicates) is
    checked. The period-dependent checks (gaps, off-calendar rows, cumulative NAV) run only on the
    rows dated on or before the window end, so rows after the cut-off cannot change the result.
    """
    path = f"strategies[{s['_index']}]"
    explained = set(model.explained)
    data = S.parse_series_csv(raw)
    meta = {
        "value_column": s["value_column"],
        "flow_treatment": s["flow_treatment"],
        "basis": "net",
        "initial_capital": s["initial_capital"],
        "start_date": s["start_date"],
    }
    structure, _rows = S.validate_series(meta, data, None, None, explained)
    failed = _failed_probes(structure)
    rows = None
    if not failed:
        cut = _cut_data(data, model.window[1])
        if not cut.rows:
            chk.err(
                f"series_invalid:{s['id']}:coverage",
                path,
                f"{s['path']}: no rows on or before the window end",
            )
            return None
        probes, rows = S.validate_series(meta, cut, model.calendar, None, explained)
        failed = _failed_probes(probes)
    for p in failed:
        detail = f"{s['path']}: {p['reason'] or ''}"
        chk.err("series_invalid:{}:{}".format(s["id"], p["id"]), path, detail[:200])
    if failed or rows is None:
        return None
    if meta["value_column"] == "net_return":
        # Alignment can replace the original anchor with a later row from the series.
        if not model.calendar.is_session(S.parse_date(meta["start_date"])):
            chk.err("anchor_not_session", path + ".start_date", meta["start_date"])
            return None
        meta["initial_capital"] = float(meta["initial_capital"])
    return meta, rows, len(data.rows)


def _series_points(chk, model, base_dir, budget):
    """Validate every series. Returns {id: points} for the series that passed their probes."""
    points = {}
    model.series_info = {}
    observed = {}
    for s in model.strategy_entries:
        path = f"strategies[{s['_index']}]"
        raw = read_bound(chk, base_dir, s, path, budget)
        if raw is None:
            continue
        checked = _validate_one(chk, model, s, raw)
        if checked is None:
            continue
        meta, rows, total_rows = checked
        pts = S.build_points(meta, rows)
        if not S.points_finite(pts):
            chk.err(
                "series_invalid:{}:finite".format(s["id"]),
                path,
                "non-finite NAV in the built series",
            )
            continue
        points[s["id"]] = pts
        for r in rows:
            if r[0] in model.explained and model.window[0] <= r[0] <= model.window[1]:
                observed.setdefault(r[0], []).append(s["id"])
        model.series_info[s["id"]] = {
            "rows": len(rows),
            "first_date": rows[0][0].isoformat(),
            "last_date": rows[-1][0].isoformat(),
            "rows_in_file": total_rows,
            "rows_ignored_after_cutoff": total_rows - len(rows),
            "evaluated_through": model.window[1].isoformat(),
            "sha256_prefix": s["sha256"][:12],
        }
    for d in sorted(observed):
        chk.err(
            "explained_gap_observed",
            f"calendar.explained_gaps[{model.explained_index[d]}]",
            f"{d.isoformat()} is declared missing but has a row in: " + ", ".join(observed[d]),
        )
    return points


def _strict_windows(chk, model, points):
    wstart, wend = model.window
    wins, failed = {}, []
    for sid, pts in points.items():
        w = S.truncate(pts, wstart, wend)
        cov = S.coverage_probe(w, model.calendar, wend, wstart, model.as_of)
        if cov["status"] != "PASS":
            chk.err(f"series_invalid:{sid}:coverage", "strategies", (cov["reason"] or "")[:160])
            failed.append(sid)
        else:
            wins[sid] = w
    if failed and wins:
        chk.err(
            "window_mismatch", "window", "series do not all cover the window: " + ", ".join(failed)
        )
        return None
    if failed:
        return None
    return wins


def _common_windows(chk, model, points):
    wstart, wend = model.window
    anchors, lasts, natural = [], [], {}
    for sid, pts in points.items():
        nat = S.truncate(pts, wstart, wend)
        anchors.append(nat["anchor_date"] if nat else pts[0][0])
        inside = [p[0] for p in pts if p[0] <= wend]
        lasts.append(inside[-1])
        natural[sid] = [p[0] for p in pts[1:] if p[0] <= wend] if nat is None else nat["dates"]
    lo, hi = max(anchors), min(lasts)
    if not lo < hi:
        chk.err("window_mismatch", "window", "the series have no common period")
        return None, natural
    wins = {}
    for sid, pts in points.items():
        if lo not in {p[0] for p in pts}:
            chk.err(
                "anchor_missing",
                "strategies",
                f"{sid} has no row on the common anchor {lo.isoformat()}",
            )
            return None, natural
        w = S.truncate(pts, lo, hi)
        cov = S.coverage_probe(w, model.calendar, hi, lo, model.as_of)
        if cov["status"] != "PASS":
            chk.err(f"series_invalid:{sid}:coverage", "strategies", (cov["reason"] or "")[:160])
            return None, natural
        wins[sid] = w
    return wins, natural


def _same_dates(chk, wins):
    ids = list(wins)
    first = wins[ids[0]]
    for sid in ids[1:]:
        ok, diff = S.alignment(first, wins[sid])
        if not ok or wins[sid]["anchor_date"] != first["anchor_date"]:
            detail = (
                f"{sid} differs from {ids[0]} on "
                f"{len(set(first['dates']) ^ set(wins[sid]['dates']))} date(s); "
                f"first: {', '.join(diff)}"
            )
            chk.err("window_mismatch", "window", detail)
            return False
    return True


def _exclusions(model, wins, natural):
    out = []
    effective = set(next(iter(wins.values()))["dates"])
    for sid in model.strategy_ids_loaded:
        gone = sorted(d for d in natural[sid] if d not in effective)
        if not gone:
            continue
        out.append(
            {
                "strategy_id": sid,
                "count": len(gone),
                "first_date": gone[0].isoformat() if gone else None,
                "last_date": gone[-1].isoformat() if gone else None,
                "reason": "outside common window",
            }
        )
    return out


def load_series(chk, model, base_dir, budget):
    """Fill model.dates, model.returns, model.anchor and model.alignment from the series files."""
    model.dates, model.returns, model.exclusions = None, {}, []
    model.alignment = None
    wstart, wend = model.window
    if model.calendar is None or None in (wstart, wend, model.as_of) or not model.strategy_entries:
        return
    points = _series_points(chk, model, base_dir, budget)
    if len(points) != len(model.strategy_entries):
        return
    model.strategy_ids_loaded = [s["id"] for s in model.strategy_entries]
    natural = None
    if model.alignment_mode == "common_window":
        wins, natural = _common_windows(chk, model, points)
    else:
        wins = _strict_windows(chk, model, points)
    if wins is None or not _same_dates(chk, wins):
        return
    first = wins[model.strategy_ids_loaded[0]]
    if not model.calendar.is_session(first["anchor_date"]):
        chk.err("anchor_not_session", "window", first["anchor_date"].isoformat())
        return
    if len(first["dates"]) < 2:
        chk.err("window_too_short", "window", "at least 2 aligned return dates are required")
        return
    model.dates = [first["anchor_date"]] + list(first["dates"])
    model.returns = {sid: S.window_returns(w) for sid, w in wins.items()}
    # Keep the aligned NAV observations for drift and drawdowns. Converting a
    # small NAV ratio to a return near -1 and back can erase a later recovery.
    model.nav_paths = {}
    for entry in model.strategy_entries:
        if entry["value_column"] == "nav":
            w = wins[entry["id"]]
            model.nav_paths[entry["id"]] = [w["nav0"], *w["navs"]]
    if model.cash_mode == "declared_zero":
        model.returns["cash"] = [0.0] * len(first["dates"])
    if natural is not None:
        model.exclusions = _exclusions(model, wins, natural)
    model.alignment = {
        "mode": model.alignment_mode,
        "requested_by_user": model.alignment_mode == "common_window",
        "reason": model.alignment_reason,
        "effective_window": {
            "start": model.dates[0].isoformat(),
            "end": model.dates[-1].isoformat(),
        },
        "aligned_return_days": len(first["dates"]),
        "exclusions": model.exclusions,
    }


def read_holdings(chk, raw, base_dir, budget, strategy_ids):
    out = []
    if raw is None:
        return out
    if not isinstance(raw, list):
        chk.bad("holdings", "must be a list")
        return out
    seen = set()
    for i, entry in enumerate(raw):
        path = f"holdings[{i}]"
        sid = entry.get("strategy_id") if isinstance(entry, dict) else None
        if not isinstance(sid, str) or sid not in strategy_ids:
            chk.err("unknown_strategy", path, "holdings entry needs a known strategy_id")
            continue
        as_of = S.parse_date(entry.get("as_of"))
        if as_of is None:
            chk.bad(path + ".as_of", "must be a YYYY-MM-DD date")
            continue
        if (sid, as_of) in seen:
            chk.err(
                "duplicate_snapshot",
                path,
                f"{sid} already has a holdings snapshot as of {as_of.isoformat()}",
            )
            continue
        seen.add((sid, as_of))
        data = read_bound(chk, base_dir, entry, path, budget)
        if data is None:
            continue
        out.append(
            {
                "strategy_id": entry["strategy_id"],
                "as_of": as_of,
                "parsed": H.parse_snapshot(data),
                "path": entry["path"],
            }
        )
    return out


def read_sectors(chk, raw, strategy_ids):
    out = []
    if raw is None:
        return out
    if not isinstance(raw, list):
        chk.bad("sector_exposures", "must be a list")
        return out
    seen = set()
    for i, entry in enumerate(raw):
        path = f"sector_exposures[{i}]"
        as_of = S.parse_date(entry.get("as_of")) if isinstance(entry, dict) else None
        exposures = entry.get("exposures") if isinstance(entry, dict) else None
        sid = entry.get("strategy_id") if isinstance(entry, dict) else None
        ok = isinstance(sid, str) and sid in strategy_ids and as_of is not None
        ok = (
            ok
            and isinstance(exposures, dict)
            and all(C.is_number(v) and 0 <= v <= 1 for v in exposures.values())
            and math.fsum(exposures.values()) <= 1 + SECTOR_SUM_TOL
        )
        if not ok:
            chk.bad(
                path, "needs a known strategy_id, as_of and exposures in [0, 1] totaling at most 1"
            )
            continue
        for sector in exposures:
            C.check_text(chk, sector, path + ".exposures", required=True)
        if (sid, as_of) in seen:
            chk.err(
                "duplicate_snapshot",
                path,
                f"{sid} already has sector exposures as of {as_of.isoformat()}",
            )
            continue
        seen.add((sid, as_of))
        out.append(
            {"strategy_id": entry["strategy_id"], "as_of": as_of, "exposures": dict(exposures)}
        )
    return out
