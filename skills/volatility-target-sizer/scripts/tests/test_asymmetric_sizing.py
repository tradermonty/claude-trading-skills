"""Hand calculations for close-to-next-open asymmetric sizing on synthetic levels."""

from __future__ import annotations

import json
import math

import pytest
import volatility_target_sizer as cli
from helpers import single_args, write_csv

DATES = ("2026-02-26", "2026-02-27", "2026-03-02")
# For two returns (0, r) the sample deviation is |r| / sqrt(2). Annualizing
# with two periods gives |r|, so a target of .08 gives .80, .40 or 8/13.
LOW = (100, 100, 110)
HIGH = (100, 100, 120)
INSIDE = (100, 100, 113)


def _report(args, out):
    assert cli.main(args) == 0
    (path,) = out.glob("*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _run(directory, benchmark, strategy, *, dates=DATES, **overrides):
    directory.mkdir(exist_ok=True)
    out = directory / "results"
    options = {
        "benchmark_csv": write_csv(str(directory / "benchmark.csv"), dates, benchmark),
        "strategy_csv": write_csv(str(directory / "strategy.csv"), dates, strategy, "date,nav"),
        "nav_basis": "unitized",
        "as_of": DATES[-1],
        "next_open": "2026-03-03T09:30:00-05:00",
        "prior_weight": 0.60,
        "benchmark_lookback": 2,
        "strategy_lookback": 2,
        "periods_per_year": 2,
        "benchmark_target_vol": 0.08,
        "strategy_target_vol": 0.08,
        "cap": 1,
        "band": 0.05,
        "output_dir": out,
        **overrides,
    }
    args = ["asymmetric"]
    for name, value in options.items():
        args.extend(["--" + name.replace("_", "-"), str(value)])
    return _report(args, out)


@pytest.mark.parametrize(
    "benchmark,strategy,branch,conflict,weight,benchmark_only,strategy_only",
    [
        (LOW, LOW, "increase", False, 0.80, 0.80, 0.80),
        (HIGH, HIGH, "reduce", False, 0.40, 0.40, 0.40),
        (LOW, HIGH, "reduce", True, 0.40, 0.80, 0.40),
        (HIGH, LOW, "hold", False, 0.60, 0.40, 0.80),
        (INSIDE, INSIDE, "hold", False, 0.60, 0.60, 0.60),
        (LOW, INSIDE, "increase", False, 0.80, 0.80, 0.60),
        (INSIDE, HIGH, "reduce", False, 0.40, 0.60, 0.40),
        (HIGH, INSIDE, "hold", False, 0.60, 0.40, 0.60),
        (INSIDE, LOW, "hold", False, 0.60, 0.60, 0.80),
    ],
)
def test_direction_and_conflict_policy(
    tmp_path, benchmark, strategy, branch, conflict, weight, benchmark_only, strategy_only
):
    data = _run(tmp_path, benchmark, strategy)
    decision = data["decision"]
    assert decision["branch"] == branch
    assert decision["conflict"] is conflict
    assert decision["reason"]
    assert decision["final_target_weight"] == pytest.approx(weight)
    assert data["comparisons"]["benchmark_only"] == pytest.approx(benchmark_only)
    assert data["comparisons"]["strategy_only"] == pytest.approx(strategy_only)
    for name, levels in (("benchmark", benchmark), ("strategy", strategy)):
        candidate = data["candidates"][name]
        vol = (levels[-1] - 100) / 100
        assert candidate["realized_annualized"] == pytest.approx(vol)
        assert candidate["raw_uncapped"] == pytest.approx(0.08 / vol)
        assert candidate["symmetric_weight"] == pytest.approx(data["comparisons"][name + "_only"])


@pytest.mark.parametrize("cap,branch,weight", [(0.70, "increase", 0.70), (0.64, "hold", 0.60)])
def test_cap_applies_before_band(tmp_path, cap, branch, weight):
    data = _run(tmp_path, LOW, LOW, cap=cap)
    for candidate in data["candidates"].values():
        assert candidate["cap_binding"] is True
        assert candidate["raw_uncapped"] == pytest.approx(0.80)
        assert candidate["capped"] == pytest.approx(cap)
        assert candidate["band_triggered"] is (branch == "increase")
        assert candidate["symmetric_weight"] == pytest.approx(weight)
    assert data["decision"]["branch"] == branch
    assert data["decision"]["final_target_weight"] == pytest.approx(weight)


@pytest.mark.parametrize("levels,branch", [(LOW, "increase"), (HIGH, "reduce")])
@pytest.mark.parametrize(
    "band,triggered", [(0.20, False), (0.20 - 5e-10, False), (0.20 - 2e-9, True)]
)
def test_band_epsilon_in_both_directions(tmp_path, levels, branch, band, triggered):
    data = _run(tmp_path, levels, levels, band=band)
    assert data["decision"]["branch"] == (branch if triggered else "hold")
    for candidate in data["candidates"].values():
        assert candidate["band_triggered"] is triggered
    if not triggered:
        assert data["decision"]["final_target_weight"] == 0.60


@pytest.mark.parametrize("levels,cap", [(LOW, 1), (HIGH, 1), (INSIDE, 1), (LOW, 0.70)])
def test_identical_sources_reproduce_single_posted_target(tmp_path, levels, cap):
    data = _run(tmp_path, levels, levels, cap=cap)
    out = tmp_path / "single"
    args = single_args(
        str(tmp_path / "benchmark.csv"),
        str(out),
        as_of=DATES[-1],
        lookback=2,
        periods_per_year=2,
        target_vol=0.08,
        cap=cap,
        band=0.05,
        band_mode="posted-target",
        posted_target=0.60,
    )
    target = _report(args, out)["target"]
    assert data["decision"]["final_target_weight"] == pytest.approx(target["final_target_weight"])
    for candidate in data["candidates"].values():
        assert candidate["band_triggered"] is target["band_triggered"]
        assert candidate["symmetric_weight"] == pytest.approx(target["final_target_weight"])


def test_distinct_windows_and_targets_end_at_same_cutoff(tmp_path):
    # Benchmark ignores the older +25%. Strategy returns (.20, 0, .10) have
    # sample deviation .10, giving .10 * sqrt(2) after annualization.
    dates = ("2026-02-25", *DATES)
    data = _run(
        tmp_path,
        (80, 100, 100, 110),
        (100, 120, 120, 132),
        dates=dates,
        strategy_lookback=3,
        benchmark_target_vol=0.075,
        strategy_target_vol=0.07,
    )
    for name, count, vol, weight in (
        ("benchmark", 2, 0.10, 0.75),
        ("strategy", 3, 0.10 * math.sqrt(2), 0.70 / math.sqrt(2)),
    ):
        candidate = data["candidates"][name]
        assert candidate["window_returns"] == count
        assert candidate["anchor_date"] == dates[-count - 1]
        assert candidate["window_start"] == dates[-count]
        assert candidate["window_end"] == dates[-1]
        assert candidate["realized_annualized"] == pytest.approx(vol)
        assert candidate["raw_uncapped"] == pytest.approx(weight)
    assert data["decision"]["conflict"] is True
    assert data["decision"]["final_target_weight"] == pytest.approx(0.70 / math.sqrt(2))
    (markdown,) = (tmp_path / "results").glob("*.md")
    weight = data["decision"]["final_target_weight"]
    assert f"`--prior-weight {weight!r}`" in markdown.read_text(encoding="utf-8")


def test_future_rows_do_not_change_candidates_or_decision(tmp_path):
    base = _run(tmp_path / "cut", LOW, HIGH)
    dates = (*DATES, "2026-03-03", "2026-03-04")
    for tag, bench_tail, nav_tail in (
        ("first", (900, 50), (10, 700)),
        ("changed", (12, 600), (1500, 60)),
    ):
        extended = _run(tmp_path / tag, LOW + bench_tail, HIGH + nav_tail, dates=dates)
        for key in ("candidates", "decision", "comparisons"):
            assert extended[key] == base[key]
