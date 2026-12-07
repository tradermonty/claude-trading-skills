"""Regression tests for the independent review findings (1-6)."""

from __future__ import annotations

import json
import os

import csv_input
import pytest
import report as rpt
import vol_target_core as core
import volatility_target_sizer as cli
from helpers import iso_dates, lcg_closes, list_files, single_args, write_csv, write_wide_csv


def _sp(**kw):
    base = dict(
        target_vol=0.2, cap=1.0, band=0.1, lookback=20, periods_per_year=252,
        band_mode="posted-target",
    )  # fmt: skip
    base.update(kw)
    return core.SingleParams(**base)


# 1. supplied state above the cap is rejected
def test_posted_target_above_cap_rejected():
    with pytest.raises(core.SizingError, match="cap"):
        core.validate_single(_sp(posted_target=1.05))
    core.validate_single(_sp(posted_target=1.0))


def test_posted_scale_above_cap_rejected():
    p = core.PortfolioParams(
        weights={"A": 1.0}, target_vol=0.1, cap=1.0, band=0.1, lookback=20,
        periods_per_year=252, band_mode="posted-target", posted_scale=1.2,
    )  # fmt: skip
    with pytest.raises(core.SizingError, match="cap"):
        core.validate_portfolio(p)


def test_cli_posted_target_above_cap_fails_closed(tmp_path, capsys):
    path = write_csv(str(tmp_path / "p.csv"), iso_dates(80), lcg_closes(80))
    out = str(tmp_path / "out")
    assert cli.main(single_args(path, out, cap="1.0", posted_target="1.05")) == 1
    assert capsys.readouterr().err.startswith("Error:")
    assert list_files(out) == []


# 2. rows after --as-of cannot influence success
def test_bad_price_after_as_of_is_ignored(tmp_path):
    closes = lcg_closes(60)
    dates = iso_dates(60)
    good = write_csv(str(tmp_path / "g.csv"), dates[:50], closes[:50])
    bad_closes = closes[:50] + ["nan", "-3", "", "0", "abc", "inf", "x", "y", "z", "w"]
    bad = write_csv(str(tmp_path / "b.csv"), dates, bad_closes)
    outs = []
    for tag, path in (("g", good), ("b", bad)):
        out = str(tmp_path / ("o" + tag))
        assert cli.main(single_args(path, out, as_of=dates[49])) == 0
        js = [f for f in list_files(out) if f.endswith(".json")][0]
        with open(os.path.join(out, js), encoding="utf-8") as fh:
            outs.append(json.load(fh))
    for key in ("volatility", "target", "rebalance", "execution"):
        assert outs[0][key] == outs[1][key]
    assert outs[1]["input_provenance"]["dropped_rows_after_as_of"] == 10


def test_bad_price_after_as_of_ignored_in_portfolio(tmp_path):
    dates = iso_dates(40)
    a, b = lcg_closes(40, seed=3), lcg_closes(40, seed=5)
    a_cells = a[:30] + ["nan"] * 10
    path = write_wide_csv(str(tmp_path / "w.csv"), dates, {"A": a_cells, "B": b})
    got, cols, prov = csv_input.read_wide_csv(path, "date", ["A", "B"], as_of=dates[29])
    assert len(got) == 30 and prov["dropped_rows_after_as_of"] == 10
    with pytest.raises(core.SizingError):
        csv_input.read_wide_csv(path, "date", ["A", "B"])


def test_bad_price_on_or_before_as_of_still_fails(tmp_path):
    dates = iso_dates(40)
    closes = lcg_closes(40)
    closes[10] = "nan"
    path = write_csv(str(tmp_path / "p.csv"), dates, closes)
    with pytest.raises(core.SizingError):
        csv_input.read_single_csv(path, "date", "close", as_of=dates[30])


# 3. rollback when the second rename fails
def test_write_reports_rolls_back_first_file(tmp_path, monkeypatch):
    real = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("injected")
        return real(src, dst)

    monkeypatch.setattr(rpt.os, "replace", flaky)
    out = str(tmp_path / "out")
    with pytest.raises(OSError):
        rpt.write_reports(out, "single", "2024-01-01", "{}", "# md")
    assert list_files(out) == []


# 4. intraday columns rejected
@pytest.mark.parametrize("col", ["open", "High", "LOW"])
def test_intraday_price_column_rejected(tmp_path, col):
    path = write_csv(str(tmp_path / "p.csv"), iso_dates(30), lcg_closes(30), header=f"date,{col}")
    with pytest.raises(core.SizingError, match="close"):
        csv_input.read_single_csv(path, "date", col)


# 5. other prices validated before the common-date join
def test_wide_csv_validates_nonblank_cells_of_dropped_rows(tmp_path):
    dates = iso_dates(10)
    a = [1.0 + i for i in range(10)]
    a[3] = "nan"
    b = [2.0 + i for i in range(10)]
    b[3] = ""
    path = write_wide_csv(str(tmp_path / "w.csv"), dates, {"A": a, "B": b})
    with pytest.raises(core.SizingError, match="finite"):
        csv_input.read_wide_csv(path, "date", ["A", "B"])


# 6. markdown quantity not re-rounded
def test_markdown_quantity_not_rerounded():
    assert rpt.fmt_quantity(17.636) == "17.636"
    assert rpt.fmt_quantity(17) == "17"
    assert rpt.fmt_quantity(None) == "n/a"
    assert rpt.fmt_quantity(17.63657142) == "17.63657142"  # generic 4-decimal fmt gave 17.6366
    q = core.trade_quantity(0.123456789, 1000.0, 7.0, True, 8)["trade_quantity"]
    assert rpt.fmt_quantity(q) == str(q) and q == 17.63668414
