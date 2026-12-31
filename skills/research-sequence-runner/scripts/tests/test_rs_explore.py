"""Exercise both discovery routes on pinned, fictional sibling fixtures."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from rs_common import SKILLS, digest, read, sha, sibling, write
from rs_explore import check_explore, explore
from rs_validate import validate


def pool_replies(inputs, request):
    """Fictional funding perturbations keyed by the real #1396 dispatch."""
    make_result = sibling("strategy-robustness-tester", "srt_plan").make_result
    study = read(inputs / "study.json")
    result = []
    for req in request["requests"][study["run_id"]]:
        factor = req["variant"].get("value", 0.1) / 0.1
        rows = [[day, r * factor, 0.0, 1.0, 0.0] for day, r in study["baseline"]]
        result.append(make_result(req, {"rows": rows, "round_trips": 0, "missed_fills": 0}))
    return {study["run_id"]: result[::-1]}


def _pool_study(cfg):
    dates = ["2024-08-01", "2024-08-02", "2024-08-05", "2024-08-06"]
    return {
        "schema": "strategy_robustness_study",
        "schema_version": "1.0",
        "revision_id": cfg["revision_id"],
        "run_id": "pool-validation",
        "strategy_version": "v1",
        "runner_version": "fictional-pool-v1",
        "fold": "validation",
        "predeclared_grid": True,
        "rule": {"id": "pc-6570023ee9ebe7ed", "parameters": {"weight": 0.1}},
        "capital": 10000,
        "currency": "USD",
        "calendar": "fictional",
        "price_basis": "synthetic",
        "decision_clock": "close",
        "fill_clock": "next_open",
        "costs": cfg["costs"],
        "comparator_series_id": cfg["comparator"],
        "primary_metric": "total_return",
        "direction": "higher",
        "minimum_improvement": 0,
        "minimum_sessions": 2,
        "minimum_simulations": 1,
        "rerun_budget": 3,
        "experiments": {"parameters": {"weight": {"min": 0, "max": 1, "step": 0.05}}},
        "bars": [[day, 100, 102, 98, 101] for day in dates],
        "data_cutoff": dates[-1],
        "baseline": [[day, r] for day, r in zip(dates[1:], [0.02, -0.005, 0.01])],
        "comparator": [[day, 0.0] for day in dates[1:]],
    }


def _pins(cfg, inputs):
    cfg["inputs"] = {
        p.relative_to(inputs).as_posix(): sha(p) for p in inputs.rglob("*") if p.is_file()
    }
    cfg["quality"] = {
        "status": "PASS",
        "clock": "close_to_next_open",
        "data_version": cfg["data_version"],
        "cutoff": cfg["periods"]["validation"]["end"],
        "inputs_sha256": digest(cfg["inputs"]),
        "checked_rows": 140 if cfg["route"] == "pool" else 83,
    }


def adapt(cfg, inputs, route):
    """Patch a minimal or complete sequence with the real upstream studies."""
    inputs.mkdir(exist_ok=True, parents=True)
    cfg.update(
        route=route,
        scope="portfolio" if route == "pool" else "standalone",
        strategy_version="v1",
        capital=10000,
        costs={"fee_bps": 2, "slippage_bps": 3},
        currency="USD",
        objective="total_return",
        calendar={"kind": "weekdays", "holidays": []},
        final_checks=["A1", "A2", "A4", "A6", "A7"] + (["A10"] if route == "pool" else []),
        checks={"min_return": 0, "max_drawdown": 0.2, "min_improvement": 0, "tolerance": 1e-8},
        budget={"candidates": 30, "runs": 100},
        comparator="benchmark" if route == "pool" else "idle-cash",
        explore={"search": "search.json"},
    )
    if route == "pool":
        source = SKILLS / "portfolio-complement-search/assets/example"
        shutil.copytree(source / "series", inputs / "series")
        for name in ("base.json", "activity.csv"):
            shutil.copyfile(source / name, inputs / name)
        study = _pool_study(cfg)
        cfg["explore"]["studies"] = {study["rule"]["id"]: "study.json"}
        write(inputs / "study.json", study)
        cfg["periods"]["development"] = {"start": "2024-01-01", "end": "2024-07-15"}
        cfg["periods"]["validation"] = {"start": "2024-08-01", "end": "2024-08-06"}
        search = read(source / "search.json")
        search["revision_id"] = cfg["revision_id"]
    else:
        source = SKILLS / "genetic-strategy-search/assets/example"
        for name in ("study.json", "bars.csv", "sessions.csv"):
            shutil.copyfile(source / name, inputs / name)
        search = read(source / "search.json")
        for key in ("execution_id", "family_id", "hypothesis_id", "revision_id"):
            search[key] = cfg[key]
        search["limits"].update(slots_per_arm=12, population=6, generations=2, fold_runs=52)
        cfg["periods"]["development"] = {"start": "2025-01-02", "end": "2025-03-21"}
        cfg["periods"]["validation"] = {"start": "2025-03-26", "end": "2025-04-28"}
    write(inputs / "search.json", search)
    _pins(cfg, inputs)
    return cfg


def example(root, route):
    cfg = {
        "run_id": "final-01",
        "revision_id": "demo-revision",
        "family_id": "demo-family",
        "hypothesis_id": "demo-hypothesis",
        "execution_id": "sequence-01",
        "data_version": "demo-v1",
        "periods": {"final": {"start": "2026-01-02", "end": "2026-02-02"}},
    }
    return adapt(cfg, root / "inputs", route)


def test_pool(tmp_path):
    cfg = example(tmp_path, "pool")
    inputs = tmp_path / "inputs"
    e = explore(cfg, inputs, tmp_path / "explore")
    assert e["runs"] == 12
    assert len(e["events"]) == 24
    assert e["candidates"][0]["candidate_id"] == "buffer"
    assert len(e["decisions"]) == 12
    status = validate(cfg, inputs, tmp_path / "validate", e)
    assert status["waiting"]
    assert not (tmp_path / "validate").exists()
    result = pool_replies(inputs, status["request"])
    write(inputs / "replies.json", result)
    v = validate(cfg, inputs, tmp_path / "validate", e)
    assert v["runs"] == 3
    assert len(v["events"]) == 6
    (winner,) = v["candidates"]
    assert winner["params"]["moves"] == [{"from": "equity", "to": "buffer", "weight": 0.1}]
    assert winner["run_id"] == "pool-validation"
    assert winner["metrics"]["total_return"] == pytest.approx(1.02 * 0.995 * 1.01 - 1)
    assert winner["sharpe"] == v["events"][1]["payload"]["sharpe"]["value"]


def test_genetic(tmp_path):
    cfg = example(tmp_path, "genetic")
    inputs = tmp_path / "inputs"
    e = explore(cfg, inputs, tmp_path / "explore")
    assert e["runs"] == 52 and len(e["events"]) == 57
    v = validate(cfg, inputs, tmp_path / "validate", e)
    assert v["runs"] == 7 and len(v["events"]) == 14
    assert len(v["candidates"]) >= 1
    assert v["candidates"][0]["candidate_id"] == v["candidates"][0]["params"]["rule"]["rule_id"]


def _supplement(cfg, inputs, slot):
    """Create a #1395 template covering exactly the fictional signal validation fold."""
    cfg["explore"]["portfolio"] = "pool/search.json"
    folder = inputs / "pool"
    folder.mkdir()
    sample = SKILLS / "portfolio-complement-search/assets/example"
    search = read(sample / "search.json")
    search.update(
        candidates=[slot],
        revision_id=cfg["revision_id"],
        amounts=[0.1],
        funding=search["funding"][:1],
    )
    search["screen"]["minimum_days"] = 2
    base = read(sample / "base.json")
    base.pop("activity")
    base.pop("stress_windows")
    base["provenance"].pop("stress_windows")
    base["window"] = cfg["periods"]["validation"]
    base["as_of"] = base["window"]["end"]
    base["costs"]["incremental_turnover_bps"]["by_strategy"] = {}
    weights = base["scenarios"][0]["weights"]
    for key in ("costly", "clone", "buffer"):
        weights.pop(key)
    weights[slot] = 0.0
    rows = (inputs / "sessions.csv").read_text().splitlines()[1:]
    days = [r.split(",")[0] for r in rows if r.split(",")[0] > base["window"]["start"]]
    base["strategies"] = [s for s in base["strategies"] if s["id"] not in ("clone", "costly")]
    for j, s in enumerate(base["strategies"]):
        s["start_date"] = base["window"]["start"]
        if s["id"] == "buffer":
            s["id"] = slot
            # The adapter must replace these with #1398's own dated series.
            s.pop("sha256")
            s.pop("path")
            continue
        s["path"] = s["id"] + ".csv"
        path = folder / s["path"]
        path.write_bytes(
            (
                "date,net_return\n"
                + "".join(f"{day},{((i + j) % 7 - 3) / 1000}\n" for i, day in enumerate(days))
            ).encode()
        )
        s["sha256"] = sha(path)
    write(folder / "base.json", base)
    write(folder / "search.json", search)
    _pins(cfg, inputs)


@pytest.mark.parametrize("slot", ["genetic-1", "random-9"])
def test_genetic_to_pool(tmp_path, slot):
    cfg = example(tmp_path, "genetic")
    inputs = tmp_path / "inputs"
    _supplement(cfg, inputs, slot)
    out = tmp_path / "explore"
    e = explore(cfg, inputs, out)
    if slot == "random-9":
        assert e["runs"] == 52
        assert e["decisions"][-1]["status"] == "MISSING_PORTFOLIO_SLOTS"
        assert not (out / "pool-results").exists()
    else:
        assert e["runs"] == 53 and len(e["events"]) == 59
        transfer = read(out / "genetic/shortlist.json")["arms"]["genetic"]["finalists"][0]
        report = read(out / "pool-results/search.json")
        assert report["cells"][0]["strategy_version"] == transfer["rule"]["rule_id"]
        assert (
            sha(out / "pool-inputs/generated-genetic-1.csv") == transfer["handoff"]["series_sha256"]
        )
        assert e["decisions"][-1]["candidate_id"] == slot


@pytest.mark.parametrize("route", ["pool", "genetic"])
@pytest.mark.parametrize("key", ["candidates", "runs"])
def test_budget_reserves_validation_and_final(tmp_path, route, key):
    cfg = example(tmp_path, route)
    cfg["budget"][key] = {
        "pool": {"candidates": 11, "runs": 15},
        "genetic": {"candidates": 23, "runs": 64},
    }[route][key]
    with pytest.raises(ValueError, match="budget"):
        explore(cfg, tmp_path / "inputs", tmp_path / "explore")
    assert not (tmp_path / "explore/pool-results").exists()
    assert not (tmp_path / "explore/genetic/batch-001").exists()


@pytest.mark.parametrize("route", ["pool", "genetic"])
def test_reject_command_and_unknown_file(tmp_path, route):
    cfg = example(tmp_path, route)
    cfg["explore"]["command"] = "ignored"
    with pytest.raises(ValueError):
        check_explore(cfg)
    cfg["explore"].pop("command")
    cfg["explore"]["search"] = "not-pinned.json"
    with pytest.raises(ValueError, match="pinned"):
        check_explore(cfg)


@pytest.mark.parametrize("route", ["pool", "genetic"])
@pytest.mark.parametrize("failure", ["date", "path", "revision", "digest"])
def test_deny_wrong_discovery_inputs(tmp_path, route, failure):
    cfg = example(tmp_path, route)
    inputs = tmp_path / "inputs"
    p = inputs / "search.json"
    data = read(p)
    if failure == "path":
        data["signal_study" if route == "genetic" else "base_manifest"] = "../sealed.json"
    if failure == "date":
        cfg["periods"]["development"]["end"] = "2024-01-10"
    if failure == "revision":
        data["revision_id"] = "other"
    write(p, data)
    if failure == "digest":
        cfg["inputs"]["search.json"] = "a" * 64
    else:
        _pins(cfg, inputs)
    with pytest.raises(ValueError):
        explore(cfg, inputs, tmp_path / "explore")


def test_signal_grid_stops_at_validation(tmp_path):
    cfg = example(tmp_path, "genetic")
    path = tmp_path / "inputs/sessions.csv"
    with path.open("a") as f:
        f.write("2026-01-02,2026-01-02T17:00:00Z,2026-01-02T17:05:00Z\n")
    _pins(cfg, tmp_path / "inputs")
    with pytest.raises(ValueError, match="post-validation"):
        explore(cfg, tmp_path / "inputs", tmp_path / "explore")


def test_missing_study_eliminates_shortlisted_candidate(tmp_path):
    cfg = example(tmp_path, "pool")
    cfg["explore"]["studies"] = {}
    inputs = tmp_path / "inputs"
    e = explore(cfg, inputs, tmp_path / "explore")
    v = validate(cfg, inputs, tmp_path / "validate", e)
    assert v["candidates"] == [] and v["runs"] == 0
    assert v["decisions"][0]["reasons"] == ["missing_robustness_study"]


def test_pool_requires_a_bound_study(tmp_path):
    cfg = example(tmp_path, "pool")
    inputs = tmp_path / "inputs"
    p = inputs / "study.json"
    s = read(p)
    s["rule"]["parameters"]["weight"] = 0.7
    write(p, s)
    _pins(cfg, inputs)
    with pytest.raises(ValueError, match="weight"):
        explore(cfg, inputs, tmp_path / "explore")
    assert not (tmp_path / "explore/pool-results").exists()


def test_no_mixing_reruns_or_missing_evidence(tmp_path):
    cfg = example(tmp_path, "pool")
    inputs = tmp_path / "inputs"
    e = explore(cfg, inputs, tmp_path / "explore")
    wait = validate(cfg, inputs, tmp_path / "validate", e)
    responses = pool_replies(inputs, wait["request"])
    path = inputs / "replies.json"
    write(path, responses)
    # Baseline and upper perturbation meet the return floor. Only the lower
    # perturbation meets the drawdown ceiling. No one row satisfies both.
    cfg["checks"].update(min_return=0.02, max_drawdown=0.003, min_improvement=0.02)
    v = validate(cfg, inputs, tmp_path / "strict", e)
    assert not v["candidates"]
    found = {reason.split(":")[-1] for reason in v["decisions"][0]["reasons"]}
    assert found == {"min_return", "max_drawdown", "min_improvement"}
    rows = responses["pool-validation"]
    rows.pop()
    write(path, responses)
    v = validate(cfg, inputs, tmp_path / "partial", e)
    assert not v["candidates"] and v["runs"] == 3
    assert v["decisions"][0]["counts"]["missing"] == 1
    rows[0]["request_sha256"] = "a" * 64
    write(path, responses)
    with pytest.raises(ValueError, match="digest"):
        validate(cfg, inputs, tmp_path / "different", e)
    write(path, {"other-run": []})
    with pytest.raises(ValueError, match="replies keyed"):
        validate(cfg, inputs, tmp_path / "other", e)


@pytest.mark.parametrize(
    "field,value,why",
    [
        ("revision_id", "old-study", "revision_id mismatch"),
        ("strategy_version", "old-version", "strategy_version mismatch"),
        ("comparator_series_id", "other", "terms mismatch"),
        ("run_id", "final-01", "distinct final run"),
    ],
)
def test_study_preflight(tmp_path, field, value, why):
    cfg = example(tmp_path, "pool")
    inputs = tmp_path / "inputs"
    study = read(inputs / "study.json")
    study[field] = value
    write(inputs / "study.json", study)
    _pins(cfg, inputs)
    with pytest.raises(ValueError, match=why):
        explore(cfg, inputs, tmp_path / "explore")


def test_reject_study_using_final_data_or_unpinned_lookups(tmp_path):
    cfg = example(tmp_path, "pool")
    inputs = tmp_path / "inputs"
    cfg["periods"]["validation"]["end"] = "2024-08-05"
    with pytest.raises(ValueError, match="crosses"):
        explore(cfg, inputs, tmp_path / "explore")
    del cfg["inputs"]["series/equity.csv"]
    with pytest.raises(ValueError, match="unpinned"):
        explore(cfg, inputs, tmp_path / "explore")


def test_unsupported_checks_are_never_promoted(tmp_path):
    cfg = example(tmp_path, "pool")
    inputs = tmp_path / "inputs"
    study = read(inputs / "study.json")
    study["experiments"]["delays"] = [100]
    write(inputs / "study.json", study)
    _pins(cfg, inputs)
    e = explore(cfg, inputs, tmp_path / "explore")
    wait = validate(cfg, inputs, tmp_path / "validate", e)
    write(inputs / "replies.json", pool_replies(inputs, wait["request"]))
    v = validate(cfg, inputs, tmp_path / "validate", e)
    assert not v["candidates"]
    assert v["decisions"][0]["reasons"] == ["unsupported_stress_case"]
