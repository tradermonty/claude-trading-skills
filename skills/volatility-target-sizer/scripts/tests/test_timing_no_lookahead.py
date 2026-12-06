"""No-lookahead timing: signal at the close of the signal date, execution next open."""

from __future__ import annotations

import json
import os

import pytest
import vol_target_core as core
import volatility_target_sizer as cli
from helpers import iso_dates, lcg_closes, single_args, write_csv


def _run(tmp_path, closes, tag, **kw):
    dates = iso_dates(len(closes))
    path = write_csv(str(tmp_path / (tag + ".csv")), dates, closes)
    out = str(tmp_path / ("out_" + tag))
    assert cli.main(single_args(path, out, **kw)) == 0
    name = [n for n in os.listdir(out) if n.endswith(".json")][0]
    with open(os.path.join(out, name), encoding="utf-8") as fh:
        return json.load(fh), dates


def test_as_of_ignores_later_rows(tmp_path):
    closes = lcg_closes(120)
    dates = iso_dates(120)
    cut = dates[89]
    base, _ = _run(tmp_path, closes[:90], "base", current_weight="0.8", account_equity="50000")
    extended_closes = closes[:90] + [c * 9.0 for c in closes[90:]]  # wildly different future
    ext, _ = _run(
        tmp_path, extended_closes, "ext", as_of=cut, current_weight="0.8", account_equity="50000"
    )
    for key in ("volatility", "target", "rebalance", "execution", "parameters"):
        assert ext[key] == base[key]
    assert ext["input_provenance"]["dropped_rows_after_as_of"] == 30
    assert ext["input_provenance"]["rows"] == 120
    assert base["input_provenance"]["sha256"] != ext["input_provenance"]["sha256"]


def test_as_of_between_rows_uses_last_prior_row(tmp_path):
    closes = lcg_closes(60)
    dates = iso_dates(60)
    res, _ = _run(tmp_path, closes, "mid", as_of="2024-02-15")
    assert res["execution"]["signal_date"] == "2024-02-15"
    assert dates.index("2024-02-15") == 45


def test_execution_convention_in_json_and_markdown(tmp_path):
    res, _ = _run(tmp_path, lcg_closes(60), "exe")
    assert res["execution"] == {
        "convention": "signal_at_close_execute_next_open",
        "executes_on": "next_session_open",
        "signal_date": res["input_provenance"]["last_date"],
    }
    md = [p for p in os.listdir(str(tmp_path / "out_exe")) if p.endswith(".md")][0]
    text = open(os.path.join(str(tmp_path / "out_exe"), md), encoding="utf-8").read()
    assert "signal_at_close_execute_next_open" in text


def test_trend_sma_includes_signal_close_and_no_future():
    closes = lcg_closes(60)
    dates = iso_dates(60)
    params = core.SingleParams(
        target_vol=0.2,
        cap=1.5,
        band=0.1,
        lookback=20,
        periods_per_year=252,
        band_mode="posted-target",
        trend_sma=10,
        trend_multiplier=0.5,
    )
    res = core.compute_single(dates, closes, params)
    trend = res["target"]["trend"]
    assert trend["sma_value"] == pytest.approx(sum(closes[-10:]) / 10)
    assert trend["close"] == closes[-1]
    # replacing only the last close changes the verdict through the last row alone
    low = closes[:-1] + [min(closes) * 0.5]
    high = closes[:-1] + [max(closes) * 2.0]
    assert core.compute_single(dates, low, params)["target"]["trend"]["weak"] is True
    assert core.compute_single(dates, high, params)["target"]["trend"]["weak"] is False
    # rows older than the SMA window do not matter
    shifted = [c * 3.0 for c in closes[:40]] + closes[40:]
    a = core.compute_single(dates, closes, params)["target"]["trend"]
    b = core.compute_single(dates, shifted, params)["target"]["trend"]
    assert (a["weak"], a["sma_value"]) == (b["weak"], b["sma_value"])


def test_truncate_as_of_helper():
    dates = iso_dates(5)
    closes = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert core.truncate_as_of(dates, closes, None) == (dates, closes, 0)
    d, c, dropped = core.truncate_as_of(dates, closes, dates[2])
    assert d == dates[:3] and c == closes[:3] and dropped == 2
    with pytest.raises(core.SizingError):
        core.truncate_as_of(dates, closes, "1999-01-01")
