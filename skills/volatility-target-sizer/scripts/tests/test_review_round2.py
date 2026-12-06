"""Regression tests for Codex review round 2 (findings 1-4)."""

from __future__ import annotations

import json
import os

import csv_input
import pytest
import vol_target_core as core
import volatility_target_sizer as cli
from helpers import iso_dates, lcg_closes, list_files, single_args, write_csv

SAMPLE_REL = "skills/volatility-target-sizer/assets/sample_prices_synthetic.csv"


# 1. a trend transition at the first valid SMA row is not missed
def test_trend_transition_from_warmup_is_detected():
    # 22 closes, SMA window 21: previous row strong (110), last row weak (90); round 3 requires
    # a full SMA window at the previous evaluation, so 21 closes would now be INSUFFICIENT_DATA.
    closes = [100.0 + (i % 2) * 0.5 for i in range(20)] + [110.0, 90.0]
    dates = iso_dates(22)
    params = core.SingleParams(
        target_vol=0.2, cap=1.0, band=0.1, lookback=2, periods_per_year=252,
        band_mode="posted-target", trend_sma=21, trend_multiplier=0.5,
        current_weight=1.0, account_equity=10000.0,
    )  # fmt: skip
    res = core.compute_single(dates, closes, params)
    assert res["target"]["trend"]["weak"] is True
    assert res["rebalance"]["needed"] is True
    # isolate the trend trigger: a supplied posted target inside the band never updates
    params.posted_target = res["target"]["capped"]
    res = core.compute_single(dates, closes, params)
    assert res["target"]["band_triggered"] is False
    assert res["rebalance"]["needed"] is True
    assert res["rebalance"]["rule"] == "trend_state_changed"
    assert res["rebalance"]["side"] == "SELL"
    assert res["rebalance"]["trade_quantity"] > 0


def test_no_transition_when_not_weak_at_first_judgement():
    closes = [100.0 + (i % 2) * 0.5 for i in range(20)] + [110.0, 120.0]
    params = core.SingleParams(
        target_vol=0.2, cap=1.0, band=0.1, lookback=2, periods_per_year=252,
        band_mode="posted-target", trend_sma=21, trend_multiplier=0.5,
        posted_target=0.8, current_weight=0.8, account_equity=10000.0,
    )  # fmt: skip
    res = core.compute_single(iso_dates(22), closes, params)
    assert res["target"]["trend"]["weak"] is False
    assert res["rebalance"]["rule"] in ("none", "band_triggered")


# 2. duplicate (normalized) headers are rejected
def test_duplicate_headers_rejected(tmp_path):
    path = str(tmp_path / "d.csv")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("date,close, close \n")
        for i, d in enumerate(iso_dates(30)):
            fh.write(f"{d},-5,{100 + i}\n")
    with pytest.raises(core.SizingError, match="[Dd]uplicate"):
        csv_input.read_single_csv(path, "date", "close")


def test_duplicate_headers_cli_exit_one(tmp_path, capsys):
    path = str(tmp_path / "d.csv")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("date,close,close\n2024-01-01,1,2\n2024-01-02,1,2\n")
    out = str(tmp_path / "out")
    assert cli.main(single_args(path, out)) == 1
    assert capsys.readouterr().err.startswith("Error:")
    assert list_files(out) == []


# 3. duplicate/order checks apply only to rows on or before --as-of
def test_duplicate_future_row_does_not_break_as_of_run(tmp_path):
    dates = iso_dates(40)  # 2024-01-01 .. 2024-02-09
    closes = lcg_closes(40)
    base = write_csv(str(tmp_path / "a.csv"), dates, closes)
    dup_dates = dates + [dates[-1]]
    dup = write_csv(str(tmp_path / "b.csv"), dup_dates, closes + [closes[-1]])
    cutoff = "2024-01-25"
    results = []
    for tag, path in (("a", base), ("b", dup)):
        out = str(tmp_path / tag)
        assert cli.main(single_args(path, out, as_of=cutoff)) == 0
        js = [f for f in list_files(out) if f.endswith(".json")][0]
        with open(os.path.join(out, js), encoding="utf-8") as fh:
            results.append(json.load(fh))
    for key in ("volatility", "target", "rebalance", "execution"):
        assert results[0][key] == results[1][key]


def test_duplicate_inside_history_still_rejected(tmp_path):
    dates = iso_dates(40)
    dates[10] = dates[9]
    path = write_csv(str(tmp_path / "p.csv"), dates, lcg_closes(40))
    with pytest.raises(core.SizingError, match="Duplicate"):
        csv_input.read_single_csv(path, "date", "close", as_of=dates[30])


def test_unparseable_date_after_cutoff_still_rejected(tmp_path):
    dates = iso_dates(40)
    dates[35] = "not-a-date"
    path = write_csv(str(tmp_path / "p.csv"), dates, lcg_closes(40))
    with pytest.raises(core.SizingError, match="date"):
        csv_input.read_single_csv(path, "date", "close", as_of=iso_dates(40)[30])


# 4. explicit bundled-sample lookup only; symlinks cannot escape
def test_bundled_fallback_records_provenance(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for rel in (SAMPLE_REL, "assets/sample_prices_synthetic.csv"):
        _, _, prov = csv_input.read_single_csv(rel, "date", "close")
        assert prov["resolved_from"] == "bundled_assets"


def test_regular_path_records_path(tmp_path):
    path = write_csv(str(tmp_path / "p.csv"), iso_dates(30), lcg_closes(30))
    _, _, prov = csv_input.read_single_csv(path, "date", "close")
    assert prov["resolved_from"] == "path"


def test_symlink_in_assets_cannot_escape(tmp_path, monkeypatch):
    secret = tmp_path / "outside.csv"
    secret.write_text("date,close\n2024-01-01,1\n", encoding="utf-8")
    link = os.path.join(csv_input.SKILL_ROOT, "assets", "zz_link_test.csv")
    try:
        os.symlink(str(secret), link)
    except OSError:
        pytest.skip("symlinks unavailable")
    try:
        monkeypatch.chdir(tmp_path / "..")
        with pytest.raises(core.SizingError, match="not found"):
            csv_input.read_single_csv("assets/zz_link_test.csv", "date", "close")
    finally:
        os.unlink(link)


def test_non_assets_skill_file_not_reachable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(core.SizingError, match="not found"):
        csv_input.read_single_csv("scripts/tests/fixtures/parity_expected.csv", "date", "close")
