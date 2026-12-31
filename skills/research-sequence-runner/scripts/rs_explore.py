"""Offline discovery through installed sibling skills, with an explicit pre-search budget."""

from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

from rs_common import (
    SKILLS,
    base_versions,
    content,
    parse,
    read,
    require,
    save,
    sha,
    sibling,
    write,
)
from rs_validate import study_plan


def check_explore(cfg):
    spec = cfg["explore"]
    route = cfg["route"]
    require(isinstance(spec, dict), "explore must be an object")
    if route == "pool":
        require(cfg["scope"] == "portfolio", "pool requires a portfolio claim")
        require(set(spec) == {"search", "studies"}, "pool requires search and studies")
        links = spec["studies"]
        require(
            isinstance(links, dict) and all(re.fullmatch(r"pc-[0-9a-f]{16}", sid) for sid in links),
            "studies must map scenario IDs to #1396 studies",
        )
        names = [spec["search"], *links.values()]
    else:
        require(cfg["scope"] == "standalone", "use a pool study for portfolio claims")
        if route == "frozen":
            require(set(spec) == {"study"}, "frozen requires study")
        else:
            require(
                route == "genetic" and set(spec) in ({"search"}, {"search", "portfolio"}),
                "genetic requires search and optionally portfolio",
            )
            require(cfg["comparator"] == "idle-cash", "genetic requires idle-cash")
        names = list(spec.values())
    require(
        all(isinstance(n, str) and n in cfg["inputs"] for n in names),
        "explore requires pinned inputs",
    )


def _pin(cfg, inputs, name, base=None):
    require(
        isinstance(name, str)
        and re.fullmatch(r"[a-zA-Z0-9_./-]+", name)
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts,
        "unsafe discovery path",
    )
    path = (base or inputs) / name
    rel = path.relative_to(inputs).as_posix()
    require(rel in cfg["inputs"], f"unpinned discovery input {rel}")
    require(
        path.resolve() == path.absolute() and sha(path) == cfg["inputs"][rel],
        f"changed discovery input {rel}",
    )
    return path


def _events(root, name="journal-events.jsonl"):
    return [parse(line) for line in content(root / name).splitlines()]


def _budget(cfg, candidates, runs):
    require(candidates <= cfg["budget"]["candidates"], "candidate budget exceeded")
    require(runs + 1 <= cfg["budget"]["runs"], "run budget must include one final run")


def _pool_cli(action, flag, path, out):
    # The two search tools share a module name. Run only the installed pool CLI.
    script = SKILLS / "portfolio-complement-search/scripts/search.py"
    require(script.is_file() and script.resolve() == script, "install portfolio-complement-search")
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-E",
                "-S",
                str(script),
                action,
                flag,
                str(path),
                "--output-dir",
                str(out),
            ],
            capture_output=True,
            timeout=600,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("pool adapter timed out, reconcile the interrupted stage") from exc
    require(
        result.returncode == 0,
        "pool " + action + " failed: " + result.stderr.decode("utf-8", "replace")[:512],
    )


def _portfolio_files(cfg, inputs, base, manifest, slots):
    entries = [s for s in manifest["strategies"] if s["id"] not in slots]
    if "activity" in manifest:
        entries.append(manifest["activity"])
    for spec in entries + (manifest.get("holdings") or []):
        _pin(cfg, inputs, spec["path"], base.parent)


def _pool_config(cfg, inputs, name, window):
    path = _pin(cfg, inputs, name)
    search = read(path)
    require(search["revision_id"] == cfg["revision_id"], "pool revision mismatch")
    base = _pin(cfg, inputs, search["base_manifest"], path.parent)
    manifest = read(base)
    require(
        manifest["currency"] == cfg["currency"]
        and manifest["calendar"] == cfg["calendar"]
        and manifest["initial_capital"] == cfg["capital"],
        "pool currency, calendar or capital mismatch",
    )
    slots = search["candidates"] if window == "validation" else ()
    _portfolio_files(cfg, inputs, base, manifest, slots)
    period = cfg["periods"][window]
    require(
        period["start"] <= manifest["window"]["start"] <= manifest["window"]["end"] <= period["end"]
        and manifest["as_of"] <= period["end"],
        "pool outside " + window,
    )
    count = len(search["candidates"]) * len(search["amounts"]) * len(search["funding"])
    return path, search, base, manifest, count


def _evaluate_pool(path, out, studies=None):
    plan_dir, results = out / "pool-plan", out / "pool-results"
    _pool_cli("plan", "--config", path, plan_dir)
    if studies:
        cells = {c["scenario_id"]: c for c in read(plan_dir / "search-plan.json")["cells"]}
        require(studies.keys() <= cells.keys(), "study for unknown scenario")
        for sid, plan in studies.items():
            study = plan["study"]
            require(
                study["rule"]["parameters"].get("weight") == cells[sid]["weight"]
                and study["strategy_version"] == cells[sid]["strategy_version"],
                "scenario weight or version mismatch",
            )
    _pool_cli("evaluate", "--plan", plan_dir / "search-plan.json", results)
    report = read(results / "search.json")
    require(
        report["schema"] == "portfolio_complement_results" and report["schema_version"] == "1.0",
        "unexpected pool result",
    )
    return report, read(plan_dir / "manifest.json"), _events(results)


def _pool_decisions(report):
    return [
        {
            "candidate_id": row["candidate"],
            "run_id": row["run_id"],
            "scenario_id": row["scenario_id"],
            "status": row["status"],
            "reasons": row["reasons"],
        }
        for row in report["cells"]
    ]


def _portfolio(cfg, inputs, out):
    spec = cfg["explore"]
    path, _, _, _, count = _pool_config(cfg, inputs, spec["search"], "development")
    studies = {}
    for sid, name in spec["studies"].items():
        plan = study_plan(cfg, read(_pin(cfg, inputs, name)))
        require(plan["study"]["rule"]["id"] == sid, "scenario study mismatch")
        studies[sid] = plan
    study_runs = {p["study"]["run_id"] for p in studies.values()}
    require(len(study_runs) == len(studies), "repeated pool validation run")
    _budget(cfg, count, count + sum(p["counts"]["requested"] for p in studies.values()))
    report, manifest, events = _evaluate_pool(path, out, studies)
    by_id = {r["scenario_id"]: r for r in report["cells"]}
    scenarios = {r["id"]: r for r in manifest["scenarios"]}
    weights = manifest["scenarios"][0]["weights"]
    versions = base_versions(manifest, weights)
    candidates = []
    for sid in report["shortlist"]:
        row = by_id[sid]
        params = {
            "scenario_id": sid,
            "weight": row["weight"],
            "funding_id": row["funding_id"],
            "base_weights": weights,
            "base_versions": versions,
            "moves": scenarios[sid]["moves"],
            "costs": manifest["costs"],
            "rebalance": manifest["rebalance"],
        }
        if sid in studies:
            params["rule"] = studies[sid]["study"]["rule"]
        candidates.append({"candidate_id": row["candidate"], "params": params})
    return {
        "candidates": candidates,
        "runs": count,
        "decisions": _pool_decisions(report),
        "events": events,
    }


def _check_grid(path, end):
    try:
        rows = csv.DictReader(
            io.StringIO(content(path).decode("utf-8-sig"), newline=""), strict=True
        )
        require(all(r["date"] <= end for r in rows), "post-validation data in signal grid")
    except csv.Error as exc:
        raise ValueError("invalid signal grid") from exc


def _genetic_config(cfg, inputs):
    path = _pin(cfg, inputs, cfg["explore"]["search"])
    search = read(path)
    for key in (
        "execution_id",
        "family_id",
        "hypothesis_id",
        "revision_id",
        "costs",
        "currency",
        "capital",
    ):
        require(search[key] == cfg[key], f"genetic {key} mismatch")
    for name in ("development", "validation"):
        period = cfg["periods"][name]
        folds = search[name] if name == "development" else [search[name]]
        for fold in folds:
            require(
                period["start"] <= fold["start"] <= fold["end"] <= period["end"],
                "genetic fold outside " + name,
            )
    study = _pin(cfg, inputs, search["signal_study"], path.parent)
    panel = read(study)["panel"]
    require(panel["scope"] == "single", "expected single instrument")
    for key in ("sessions", "observations"):
        grid = _pin(cfg, inputs, panel[key]["path"], study.parent)
        _check_grid(grid, search["validation"]["end"])
    return path


def _genetic_candidates(report):
    rows = {}
    for arm, summary in report["arms"].items():
        for rank, item in enumerate(summary["finalists"], 1):
            if item["validation_eligible"]:
                rows[f"{arm}-{rank}"] = item
    return rows


def _gss_decisions(root, selected, advanced):
    decisions = []
    for row in _events(root, "trials.jsonl"):
        reasons = [f["reason"] for f in row["folds"] if f["reason"]]
        if row["trial_id"] in selected:
            status = "SHORTLISTED"
        elif row["trial_id"] in advanced:
            status = "ADVANCED_TO_VALIDATION"
        else:
            status = "ELIMINATED"
            if not reasons:
                reasons.append(
                    "below_rank_cutoff" if row["phase"] == "development" else "duplicate_rule"
                )
        decisions.append(
            {
                "candidate_id": row["rule"]["rule_id"],
                "trial_id": row["trial_id"],
                "phase": row["phase"],
                "status": status,
                "reasons": reasons,
            }
        )
    return decisions


def _supplement(cfg, inputs, out, portfolio, finalists, plan):
    """Feed the declared slots' actual dated validation returns to the optional #1395 screen."""
    _, search, base, manifest, count = portfolio
    missing = sorted(set(search["candidates"]) - set(finalists))
    if missing:
        return 0, [], [{"status": "MISSING_PORTFOLIO_SLOTS", "slots": missing}]
    require(
        manifest["window"] == {k: plan["validation"][k] for k in ("start", "end")}
        and manifest["initial_capital"] == plan["capital"],
        "supplementary portfolio must use the same dates and capital",
    )
    copy = out / "pool-inputs"
    # Only copy declared data. Preserve the template's control series and conventions.
    for name in cfg["inputs"]:
        path = _pin(cfg, inputs, name)
        if path.is_relative_to(base.parent):
            save(copy / path.relative_to(base.parent), content(path))
    for strategy in manifest["strategies"]:
        if strategy["id"] in search["candidates"]:
            row = finalists[strategy["id"]]
            handoff = row["handoff"]
            series = out / "genetic" / handoff["net_series"]
            require(sha(series) == handoff["series_sha256"], "changed genetic net series")
            name = "generated-" + strategy["id"] + ".csv"
            require(not (copy / name).exists(), "generated series name collision")
            save(copy / name, content(series))
            strategy.update(
                path=name, sha256=handoff["series_sha256"], version=row["rule"]["rule_id"]
            )
    search["base_manifest"] = "generated-base.json"
    write(copy / "generated-base.json", manifest)
    write(copy / "generated-search.json", search)
    report, _, events = _evaluate_pool(copy / "generated-search.json", out)
    return count, events, _pool_decisions(report)


def _genetic(cfg, inputs, out):
    path = _genetic_config(cfg, inputs)
    portfolio = cfg["explore"].get("portfolio")
    extra = _pool_config(cfg, inputs, portfolio, "validation") if portfolio else None
    workflow = sibling("genetic-strategy-search", "gs_workflow")
    root = out / "genetic"
    info = workflow.initialize(path, root)
    plan = read(root / "search-plan.json")
    limits = plan["limits"]
    slots = min(limits["slots_per_arm"], info["rule_count"])
    validation_slots = 2 * min(slots, limits["finalists"])
    pool_slots = extra[-1] if extra else 0
    per_finalist = 3 if max(plan["holding_sessions"]) > 1 else 2
    _budget(
        cfg,
        2 * slots + pool_slots,
        info["maximum_fold_runs"] + per_finalist * validation_slots + pool_slots,
    )
    workflow.dispatch(Namespace(command="run", work_dir=root))
    report = read(root / "shortlist.json")
    require(
        report["schema"] == "genetic_search_shortlist" and report["schema_version"] == "1.0",
        "unexpected genetic result",
    )
    rows = _genetic_candidates(report)
    # Preserve executable condition identities for the external evaluator.
    # A list of local labels alone would not specify a new-data strategy.
    pins = plan["conditions"]
    seen, candidates, selected = set(), [], set()
    for name, row in rows.items():
        rid = row["rule"]["rule_id"]
        if rid in seen:
            continue
        seen.add(rid)
        selected.add(row["validation_trial_id"])
        candidates.append(
            {
                "candidate_id": rid,
                "params": {
                    "rule": row["rule"],
                    "slot": name,
                    "conditions": {k: pins[k] for k in row["rule"]["conditions"]},
                    "instrument": plan["instrument"],
                    "price_basis": plan["price_basis"],
                    "catalog_sha256": plan["catalog_sha256"],
                    "source_revision": plan["source_revision"],
                    "signal_plan_sha256": plan["plan_sha256"],
                },
                "study": row["handoff"]["robustness_study"],
            }
        )
    advanced = {
        f["development_trial_id"] for arm in report["arms"].values() for f in arm["finalists"]
    }
    decisions = _gss_decisions(root, selected, advanced)
    events = _events(root)
    runs = report["fold_runs"]
    if extra:
        charged, supplemental, dispositions = _supplement(cfg, inputs, out, extra, rows, plan)
        events.extend(supplemental)
        decisions.extend(dispositions)
        runs += charged
    return {"candidates": candidates, "runs": runs, "decisions": decisions, "events": events}


def explore(cfg, inputs, out):
    check_explore(cfg)
    if cfg["route"] == "pool":
        return _portfolio(cfg, inputs, out)
    if cfg["route"] == "genetic":
        return _genetic(cfg, inputs, out)
    study = read(_pin(cfg, inputs, cfg["explore"]["study"]))
    plan = study_plan(cfg, study)
    _budget(cfg, 1, plan["counts"]["requested"])
    name = study["rule"]["id"]
    return {
        "candidates": [{"candidate_id": name, "params": {"rule": study["rule"]}}],
        "runs": 0,
        "decisions": [{"candidate_id": name, "status": "EXTERNALLY_FROZEN"}],
        "events": [],
    }
