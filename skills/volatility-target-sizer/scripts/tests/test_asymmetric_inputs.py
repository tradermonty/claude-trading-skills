"""Input boundaries and report contract for offline asymmetric sizing."""

from __future__ import annotations

import json

import pytest
import volatility_target_sizer as cli

DATES = ["2026-02-26", "2026-02-27", "2026-03-02"]


def inputs(tmp_path):
    benchmark = tmp_path / "benchmark.csv"
    strategy = tmp_path / "strategy.csv"
    benchmark.write_text("date,close\n2026-02-26,100\n2026-02-27,100\n2026-03-02,110\n")
    strategy.write_text("date,nav\n2026-02-26,100\n2026-02-27,100\n2026-03-02,120\n")
    return {
        "--benchmark-csv": str(benchmark),
        "--strategy-csv": str(strategy),
        "--nav-basis": "unitized",
        "--as-of": DATES[-1],
        "--next-open": "2026-03-03T09:30:00-05:00",
        "--benchmark-lookback": "2",
        "--strategy-lookback": "2",
        "--benchmark-target-vol": "0.08",
        "--strategy-target-vol": "0.08",
        "--periods-per-year": "2",
        "--prior-weight": "0.60",
        "--cap": "1",
        "--band": "0.05",
        "--output-dir": str(tmp_path / "out"),
    }


def invoke(options):
    return cli.main(["asymmetric", *(v for item in options.items() for v in item)])


def test_research_only_contract(tmp_path):
    options = inputs(tmp_path)
    options["--nav-basis"] = "no-external-flows"
    assert invoke(options) == 0
    stem = tmp_path / "out" / "volatility_target_sizer_asymmetric_2026-03-02"
    report = json.loads(stem.with_suffix(".json").read_text())
    text = stem.with_suffix(".md").read_text()
    assert report["mode"] == "asymmetric" and report["research_only"] is True
    assert report["parameters"]["nav_basis"] == "no-external-flows"
    assert report["execution"]["convention"] == "signal_at_close_execute_next_open"
    assert report["execution"]["signal_date"] == DATES[-1]
    assert report["execution"]["effective_at"] == options["--next-open"]
    assert report["policy"]["conflict"] == "strategy_reduction_first"
    assert report["decision"]["conflict"] and report["decision"]["reason"] in text
    assert options["--next-open"] in text
    assert all(len(p["sha256"]) == 64 for p in report["input_provenance"].values())
    assert not any(
        key in json.dumps(report) for key in ("rebalance", "trade_quantity", "trade_notional")
    )


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--as-of", "2026-02-29"),
        ("--as-of", "2026-03-03"),
        ("--next-open", "2026-03-02T09:30:00-05:00"),
        ("--next-open", "2026-03-03T09:30:00"),
        ("--next-open", "2026-03-03T09:30:00+02:65"),
        ("--next-open", "2026-03-03"),
        ("--prior-weight", "1.0000000001"),
        ("--prior-weight", "-0.01"),
        ("--benchmark-lookback", "1"),
        ("--strategy-lookback", "3"),
        ("--periods-per-year", "0"),
        ("--benchmark-target-vol", "0"),
        ("--strategy-target-vol", "20"),
        ("--band", "-0.01"),
        ("--cap", "0"),
        ("--max-gap-days", "0"),
    ],
)
def test_invalid_parameters_do_not_write(tmp_path, capsys, flag, value):
    options = inputs(tmp_path)
    options[flag] = value
    assert invoke(options) == 1
    assert capsys.readouterr().err.startswith("Error:")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--nav-basis", "unadjusted"),
        ("--prior-weight", "nan"),
        ("--account-equity", "10000"),
        ("--current-weight", "0.25"),
        ("--nav-basis", None),
    ],
)
def test_reject_unknown_flows_nonfinite_and_order_arguments(tmp_path, flag, value):
    options = inputs(tmp_path)
    if value is None:
        options.pop(flag)
    else:
        options[flag] = value
    with pytest.raises(SystemExit) as exc:
        invoke(options)
    assert exc.value.code == 1
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "rows",
    [
        "2026-02-26,100\n2026-02-27,100",  # stale
        "2026-02-25,100\n2026-02-27,100\n2026-03-02,120",  # one date differs
        "2026-02-26,100\n2026-02-26,100\n2026-03-02,120",  # duplicate
        "2026-02-26,100\n2026-02-27,100\n2026-03-02,100",  # zero volatility
        "2026-02-26,100\n2026-02-27,100\n2026-03-02,0",
        "2026-02-26,100\n2026-02-27,100\n2026-03-02,NaN",
        "2026-02-26,100\n2026-02-27,\n2026-03-02,120",
        "2026-02-26,1e-200\n2026-02-27,1\n2026-03-02,120",
        "2026-02-26,1e-300\n2026-02-27,1e300\n2026-03-02,120",
    ],
)
def test_invalid_series_never_falls_back_to_one_source(tmp_path, capsys, rows):
    options = inputs(tmp_path)
    (tmp_path / "strategy.csv").write_text("date,nav\n" + rows + "\n")
    assert invoke(options) == 1
    assert capsys.readouterr().err.startswith("Error:")
    assert not (tmp_path / "out").exists()


def test_gap_policy_and_utc_open(tmp_path):
    options = inputs(tmp_path)
    options["--next-open"] = "2026-03-03T14:30:00Z"
    options["--max-gap-days"] = "2"
    assert invoke(options) == 1
    options["--max-gap-days"] = "3"
    assert invoke(options) == 0


@pytest.mark.parametrize("row", ["2026-03-02,1,045", "2026-03-02,1_045", "2026-03-02,120,"])
def test_malformed_numbers_and_surplus_fields_cannot_change_the_weight(tmp_path, row, capsys):
    options = inputs(tmp_path)
    (tmp_path / "strategy.csv").write_text(
        "date,nav\n2026-02-26,950\n2026-02-27,950\n" + row + "\n"
    )
    assert invoke(options) == 1
    assert capsys.readouterr().err.startswith("Error:")
    assert not (tmp_path / "out").exists()


def test_future_bad_level_and_surplus_fields_are_out_of_scope(tmp_path):
    options = inputs(tmp_path)
    with (tmp_path / "strategy.csv").open("a") as f:
        f.write("2026-03-03,1,045\n2026-03-03,not-a-number\n")
    assert invoke(options) == 0


def test_unrepresentable_annualization_is_an_input_error(tmp_path, capsys):
    options = inputs(tmp_path)
    options["--periods-per-year"] = "1" + "0" * 309
    assert invoke(options) == 1
    assert capsys.readouterr().err.startswith("Error:")
    assert not (tmp_path / "out").exists()
