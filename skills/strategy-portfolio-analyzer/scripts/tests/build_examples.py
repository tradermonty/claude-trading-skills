"""Regenerate assets/examples/issue-60-30-10 (inputs and expected outputs).

Run from the repository root:  python3 skills/strategy-portfolio-analyzer/scripts/tests/build_examples.py
The synthetic series use portable draws only (``random.Random.random`` with + and *), so the files are
byte-identical on every platform. ``test_skill_contract.py`` rebuilds them and compares bytes.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import portfolio_analyzer as CLI  # noqa: E402
from spa_fixtures import (  # noqa: E402
    funded,
    make_workspace,
    prev_weekday,
    sha256_file,
    synthetic_returns,
)

DAYS = 90
CRASH = range(40, 50)
EXPECTED_COPIES = (
    "analysis.json",
    "analysis.md",
    "returns_correlation.csv",
    "overlap_matrix.csv",
    "scenarios/base_nav.csv",
    "scenarios/funded_nav.csv",
)


def example_returns():
    equity = synthetic_returns(101, DAYS, 0.0006, 0.010)
    spy = synthetic_returns(102, DAYS, 0.0004, 0.009)
    div = synthetic_returns(103, DAYS, 0.0002, 0.004)
    cand = synthetic_returns(104, DAYS, -0.0003, 0.006)
    for i in CRASH:
        equity[i] = -0.012 + 0.2 * equity[i]
        spy[i] = -0.010 + 0.2 * spy[i]
        cand[i] = 0.008 + 0.2 * cand[i]
    return {"equity": equity, "div": div, "cand": cand, "spy": spy}


def build_inputs(dest: Path):
    """Write manifest.json, series/ and holdings/ under ``dest``. Returns the Workspace."""
    returns = example_returns()
    ws = make_workspace(
        dest,
        returns,
        {"equity": 0.6, "div": 0.3, "cand": 0.0, "spy": 0.0, "cash": 0.1},
        roles={"spy": "passive_control"},
        cash={"mode": "declared_zero", "note": "declared zero yield for the uninvested sleeve"},
        passive={"strategy_id": "spy"},
        rebalance={"policy": "calendar", "frequency": "month_end"},
        costs={
            "incremental_turnover_bps": {"default": 5.0, "by_strategy": {"cand": 15.0}},
            "turnover_convention": "sum_abs_traded_notional",
            "initial_funding": "from_parent",
            "internal_strategy_costs": "included_in_net_returns",
        },
        scenarios=[
            funded(
                "funded",
                "cand",
                [{"from": "equity", "to": "cand", "weight": 0.1}],
                rationale="Fund the candidate from the equity sleeve.",
            ),
            {
                "id": "trim-div",
                "label": "Trim the diversifier after seeing results",
                "kind": "user_alternative",
                "parent": "base",
                "moves": [{"from": "div", "to": "cash", "weight": 0.15}],
                "selection": "chosen_after_outcomes",
            },
        ],
    )
    dates = ws.dates
    ws.manifest["analysis_id"] = "example-60-30-10"
    ws.manifest["leave_one_out"] = {"funding_rule": "pro_rata", "selection": "predeclared"}
    ws.manifest["grids"] = [
        {
            "id": "cg",
            "parent": "base",
            "to": "cand",
            "from": ["equity"],
            "split": "pro_rata",
            "amounts": [0.05, 0.10, 0.15],
            "selection": "predeclared",
        }
    ]
    ws.manifest["stress_windows"] = [
        {
            "id": "synthetic-drawdown",
            "label": "Synthetic equity drawdown",
            "start": dates[40].isoformat(),
            "end": dates[49].isoformat(),
        }
    ]
    ws.manifest["risk_limits"] = {
        "max_drawdown": 0.05,
        "max_volatility": None,
        "max_single_weight": 0.55,
        "max_risk_share": None,
    }
    fixed = {"fixed_before_outcomes": True, "note": "written before the run"}
    ws.manifest["provenance"] = {
        k: dict(fixed)
        for k in ("scenarios", "grids", "leave_one_out", "stress_windows", "risk_limits")
    }
    holdings = []
    (dest / "holdings").mkdir(exist_ok=True)
    for sid, text in (
        ("equity", "instrument_id,weight\nAAA,0.6\nBBB,0.4\n"),
        ("cand", "instrument_id,weight\nAAA,0.2\nBBB,0.8\n"),
    ):
        path = dest / "holdings" / (sid + ".csv")
        path.write_text(text, encoding="utf-8")
        holdings.append(
            {
                "strategy_id": sid,
                "as_of": prev_weekday(dates[0]).isoformat(),
                "path": f"holdings/{sid}.csv",
                "sha256": sha256_file(path),
            }
        )
    ws.manifest["holdings"] = holdings
    ws.save()
    return ws


def build(dest: Path, scratch: Path):
    """Build the inputs in ``dest`` and the expected outputs in ``dest/expected``."""
    ws = build_inputs(dest)
    code = CLI.main(["analyze", "--manifest", str(ws.path), "--output-dir", str(scratch)])
    if code != 0:
        raise SystemExit("example analysis failed")
    folder = next(p for p in scratch.iterdir() if p.name.startswith("strategy_portfolio_analysis_"))
    expected = dest / "expected"
    for rel in EXPECTED_COPIES:
        target = expected / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((folder / rel).read_bytes())
    digests = {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
    (expected / "files.json").write_text(
        json.dumps(digests, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return ws


if __name__ == "__main__":
    import tempfile

    root = HERE.parents[1] / "assets" / "examples" / "issue-60-30-10"
    if root.exists():
        import shutil

        shutil.rmtree(root)
    root.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        build(root, Path(tmp))
    print(root)
