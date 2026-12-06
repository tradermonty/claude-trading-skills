"""Portfolio-volatility scaling tests (G7 and neighbours). Synthetic data only."""

from __future__ import annotations

import json
import math
import os

import pytest
import vol_target_core as core
from csv_input import read_wide_csv
from helpers import iso_dates, lcg_closes, write_wide_csv

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def _g7():
    with open(os.path.join(FIX, "golden_cases.json"), encoding="utf-8") as fh:
        return json.load(fh)["cases"]["G7_portfolio_2asset"]


def _prices_from_returns(rets, start=100.0):
    out = [start]
    for r in rets:
        out.append(out[-1] * (1.0 + r))
    return out


def _pp(**kw):
    base = dict(
        weights={"A": 0.5, "B": 0.5},
        target_vol=0.10,
        cap=1.5,
        band=0.10,
        lookback=20,
        periods_per_year=252,
        band_mode="posted-target",
    )
    base.update(kw)
    return core.PortfolioParams(**base)


def _g7_panel():
    case = _g7()
    cols = [_prices_from_returns(case["daily_returns"][s]) for s in ("A", "B")]
    return iso_dates(len(cols[0])), cols, ["A", "B"], case


def test_g7_portfolio_volatility_and_scale():
    dates, cols, syms, case = _g7_panel()
    res = core.compute_portfolio(dates, cols, syms, _pp())
    assert res["volatility"]["portfolio_realized_annualized"] == pytest.approx(
        case["portfolio_annual_vol"], rel=1e-9
    )
    hand = math.sqrt(0.5 * 0.0001 * 20 / 19) * math.sqrt(252)
    assert res["volatility"]["portfolio_realized_annualized"] == pytest.approx(hand, rel=1e-9)
    assert res["scale"]["raw_uncapped"] == pytest.approx(case["raw_scale_k"], rel=1e-9)
    assert res["scale"]["cap_binding"] is False
    # first finite value initializes the replayed band state
    assert res["scale"]["applied"] == pytest.approx(case["raw_scale_k"], rel=1e-9)
    for i, sym in enumerate(syms):
        assert res["target_weights"][sym] == pytest.approx(case["scaled_weights"][i], rel=1e-9)
    assert res["cash_weight"] == pytest.approx(case["cash_weight"], rel=1e-9)


def test_k_caps_and_cash_goes_negative_above_one():
    dates, cols, syms, _ = _g7_panel()
    res = core.compute_portfolio(dates, cols, syms, _pp(target_vol=0.5, cap=1.5))
    assert res["scale"]["cap_binding"] is True
    assert res["scale"]["capped"] == 1.5
    assert res["cash_weight"] == pytest.approx(-0.5)
    capped_one = core.compute_portfolio(dates, cols, syms, _pp(target_vol=0.5, cap=1.0))
    assert capped_one["cash_weight"] == pytest.approx(0.0)


def test_single_asset_portfolio_matches_single_mode():
    closes = lcg_closes(80)
    dates = iso_dates(80)
    single = core.compute_single(
        dates,
        closes,
        core.SingleParams(
            target_vol=0.2,
            cap=1.5,
            band=0.1,
            lookback=20,
            periods_per_year=252,
            band_mode="posted-target",
        ),
    )
    port = core.compute_portfolio(
        dates,
        [closes],
        ["X"],
        core.PortfolioParams(
            weights={"X": 1.0},
            target_vol=0.2,
            cap=1.5,
            band=0.1,
            lookback=20,
            periods_per_year=252,
            band_mode="posted-target",
        ),
    )
    assert port["volatility"]["portfolio_realized_annualized"] == pytest.approx(
        single["volatility"]["realized_annualized"], rel=1e-9
    )
    assert port["scale"]["posted_after"] == pytest.approx(
        single["target"]["posted_after"], rel=1e-9
    )
    assert port["target_weights"]["X"] == pytest.approx(
        single["target"]["final_target_weight"], rel=1e-9
    )


@pytest.mark.parametrize(
    "weights",
    [
        {"A": 0.5, "B": 0.4},
        {"A": 1.2, "B": -0.2},
        {"A": float("nan"), "B": 1.0},
        {"A": float("inf"), "B": 0.0},
        {},
    ],
)
def test_weight_validation(weights):
    with pytest.raises(core.SizingError):
        core.validate_weights(weights)


def test_weights_tolerance_accepts_rounding_noise():
    core.validate_weights({"A": 0.6, "B": 0.4 + 5e-7})


def test_posted_scale_and_holdings_trades():
    dates, cols, syms, _ = _g7_panel()
    res = core.compute_portfolio(
        dates,
        cols,
        syms,
        _pp(
            posted_scale=0.85,
            holdings={"A": 0.40, "B": 0.30},
            account_equity=100000.0,
        ),
    )
    assert res["scale"]["band_state"]["origin"] == "user_supplied"
    assert res["scale"]["band_triggered"] is False  # |0.868 - 0.85| inside 0.10
    assert res["scale"]["applied"] == 0.85
    assert res["rebalance"]["needed"] is False
    assert all(a["side"] == "NONE" for a in res["rebalance"]["per_asset"])
    moved = core.compute_portfolio(
        dates,
        cols,
        syms,
        _pp(posted_scale=1.2, holdings={"A": 0.40, "B": 0.30}, account_equity=100000.0),
    )
    assert moved["scale"]["band_triggered"] is True
    assert moved["rebalance"]["needed"] is True
    sides = {a["symbol"]: a["side"] for a in moved["rebalance"]["per_asset"]}
    assert sides == {"A": "BUY", "B": "BUY"}
    qty = moved["rebalance"]["per_asset"][0]["trade_quantity"]
    assert isinstance(qty, int) and qty > 0


def test_holdings_mode_uses_max_gap():
    dates, cols, syms, _ = _g7_panel()
    res = core.compute_portfolio(
        dates,
        cols,
        syms,
        _pp(band_mode="holdings", holdings={"A": 0.2, "B": 0.43}, account_equity=50000.0),
    )
    assert res["rebalance"]["rule"] == "holdings_gap"
    assert res["rebalance"]["needed"] is True
    assert res["rebalance"]["max_abs_delta_weight"] == pytest.approx(0.4341567268764397 - 0.2)
    assert res["scale"]["band_state"]["origin"] == "not_used"


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(band_mode="holdings"),
        dict(holdings={"A": 0.5}),
        dict(holdings={"A": 0.5, "B": -0.1}),
        dict(
            holdings={"A": 0.5, "B": 0.5},
            account_equity=None,
            band_mode="holdings",
            posted_scale=1.0,
        ),
        dict(account_equity=1000.0),
        dict(posted_scale=-1.0),
    ],
)
def test_portfolio_param_errors(kwargs):
    with pytest.raises(core.SizingError):
        core.validate_portfolio(_pp(**kwargs))


def test_insufficient_common_dates_is_error():
    dates, cols, syms, _ = _g7_panel()
    with pytest.raises(core.SizingError) as exc:
        core.compute_portfolio(dates[:15], [c[:15] for c in cols], syms, _pp())
    assert exc.value.code == "INSUFFICIENT_DATA"


def test_zero_portfolio_vol_is_error():
    dates = iso_dates(30)
    flat = [100.0] * 30
    with pytest.raises(core.SizingError) as exc:
        core.compute_portfolio(dates, [flat, flat], ["A", "B"], _pp())
    assert exc.value.code == "ZERO_VOLATILITY"
    with pytest.raises(core.SizingError):
        core.scale_factor(0.1, 0.0, 1.5)


def test_inner_join_drops_rows_missing_for_either_asset(tmp_path):
    dates = iso_dates(30)
    a = [100.0 + i for i in range(30)]
    b = [50.0 + 0.5 * i for i in range(30)]
    b_cells = ["" if i < 5 else b[i] for i in range(30)]
    path = write_wide_csv(str(tmp_path / "wide.csv"), dates, {"A": a, "B": b_cells, "C": a})
    got_dates, cols, prov = read_wide_csv(path, "date", ["A", "B"])
    assert len(got_dates) == 25 and got_dates[0] == dates[5]
    assert prov["dropped_rows_missing_common_date"] == 5
    assert len(cols) == 2 and len(cols[0]) == 25
    assert prov["price_columns"] == ["A", "B"]


def test_wide_csv_rejects_bad_values_and_missing_columns(tmp_path):
    dates = iso_dates(5)
    path = write_wide_csv(
        str(tmp_path / "bad.csv"), dates, {"A": [1, 2, 3, "nan", 5], "B": [1, 2, 3, 4, 5]}
    )
    with pytest.raises(core.SizingError):
        read_wide_csv(path, "date", ["A", "B"])
    with pytest.raises(core.SizingError):
        read_wide_csv(path, "date", ["A", "Z"])
    zero = write_wide_csv(str(tmp_path / "z.csv"), dates, {"A": [1, 2, 0, 4, 5], "B": [1] * 5})
    with pytest.raises(core.SizingError):
        read_wide_csv(zero, "date", ["A", "B"])


def test_wide_csv_as_of_truncates(tmp_path):
    dates = iso_dates(10)
    path = write_wide_csv(str(tmp_path / "w.csv"), dates, {"A": list(range(1, 11))})
    got, cols, prov = read_wide_csv(path, "date", ["A"], as_of=dates[5])
    assert got == dates[:6] and prov["dropped_rows_after_as_of"] == 4


def test_parse_symbol_map_errors():
    from csv_input import parse_symbol_map

    assert parse_symbol_map("SPY=0.6, TLT=0.4", "--weights") == {"SPY": 0.6, "TLT": 0.4}
    for bad in ("SPY", "SPY=0.5,SPY=0.5", "SPY=abc", "SPY=nan", "=0.5", "SPY=0.5,", ""):
        with pytest.raises(core.SizingError):
            parse_symbol_map(bad, "--weights")
