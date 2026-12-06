"""Output schema, rounding toward zero, warnings, cap / leverage / crypto behaviour."""

from __future__ import annotations

import hashlib
import json
import os

import pytest
import report as rpt
import vol_target_core as core
import volatility_target_sizer as cli
from helpers import alt_closes, iso_dates, lcg_closes, list_files, single_args, write_csv


def _run(tmp_path, closes, tag="r", dates=None, **kw):
    dates = iso_dates(len(closes)) if dates is None else dates
    path = write_csv(str(tmp_path / (tag + ".csv")), dates, closes)
    out = str(tmp_path / ("out_" + tag))
    assert cli.main(single_args(path, out, **kw)) == 0
    files = list_files(out)
    js = [f for f in files if f.endswith(".json")][0]
    md = [f for f in files if f.endswith(".md")][0]
    with open(os.path.join(out, js), encoding="utf-8") as fh:
        data = json.load(fh)
    with open(os.path.join(out, md), encoding="utf-8") as fh:
        text = fh.read()
    return data, text, path


def test_single_json_schema(tmp_path):
    data, text, path = _run(
        tmp_path, lcg_closes(80), current_weight="0.5", account_equity="100000",
        price_adjustment="declared-adjusted",
    )  # fmt: skip
    assert data["schema_version"] == "1.0"
    assert data["tool"] == "volatility-target-sizer"
    assert data["mode"] == "single" and data["status"] == "OK"
    assert data["disclaimer"].startswith("Sizing arithmetic only.")
    assert data["parameters"]["source"] == "user_supplied"
    for key in ("target_vol", "cap", "band", "lookback", "periods_per_year", "band_mode"):
        assert key in data["parameters"]
    prov = data["input_provenance"]
    with open(path, "rb") as fh:
        assert prov["sha256"] == hashlib.sha256(fh.read()).hexdigest()
    assert prov["file"] == "r.csv"  # basename only, no personal paths
    assert prov["rows"] == 80 and prov["price_adjustment"] == "declared-adjusted"
    assert prov["dropped_rows_after_as_of"] == 0
    tgt = data["target"]
    for key in (
        "raw_uncapped", "capped", "cap_binding", "posted_before", "posted_after",
        "band_triggered", "band_state", "trend", "final_target_weight", "cash_weight",
    ):  # fmt: skip
        assert key in tgt
    assert isinstance(tgt["cap_binding"], bool)
    reb = data["rebalance"]
    assert reb["rounding"] == "toward_zero" and reb["side"] in ("BUY", "SELL", "NONE")
    assert "implied_underlying_exposure" in data and isinstance(data["warnings"], list)
    assert os.sep not in json.dumps(data["input_provenance"]) or "/" not in prov["file"]
    # Markdown carries the disclaimer, the user-input note, warnings and the next-run value
    assert "Sizing arithmetic only" in text
    assert "supplied by the user" in text
    assert "## Warnings" in text and "## Input provenance" in text
    assert "--posted-target" in text
    assert declared_adjusted_has_no_adjustment_warning(data)


def declared_adjusted_has_no_adjustment_warning(data):
    return not any("adjustment is unknown" in w for w in data["warnings"])


def test_price_adjustment_warning_when_unknown(tmp_path):
    data, _, _ = _run(tmp_path, lcg_closes(60))
    assert any("adjustment is unknown" in w for w in data["warnings"])
    data2, _, _ = _run(tmp_path, lcg_closes(60), tag="r2", price_adjustment="declared-unadjusted")
    assert any("declared unadjusted" in w for w in data2["warnings"])
    assert data["warnings"][-1].startswith("This is holding-weight arithmetic")


def test_cap_above_one_warns_about_borrowing_and_cap_one_does_not(tmp_path):
    data, _, _ = _run(tmp_path, lcg_closes(60), cap="1.5")
    assert any("borrowing" in w.lower() for w in data["warnings"])
    data2, _, _ = _run(tmp_path, lcg_closes(60), tag="c1", cap="1.0")
    assert not any("borrowing" in w.lower() for w in data2["warnings"])
    assert data2["target"]["final_target_weight"] <= 1.0


def test_cap_binding_and_two_x_etf_reference(tmp_path):
    closes = alt_closes([(0.003, 40)])  # low volatility -> raw above any cap
    data, _, _ = _run(
        tmp_path, closes, cap="1.0", target_vol="0.20", leverage_factor="2",
        current_weight="0.0", account_equity="10000", reference_price="50",
        band_mode="holdings",
    )  # fmt: skip
    t = data["target"]
    assert t["cap_binding"] is True and t["capped"] == 1.0
    assert data["implied_underlying_exposure"] == pytest.approx(2.0 * t["final_target_weight"])
    assert t["final_target_weight"] == 1.0  # the computation itself is unchanged by L
    assert any("reset daily" in w for w in data["warnings"])
    assert any("cap is binding" in w for w in data["warnings"])
    assert data["rebalance"]["trade_quantity"] == 200 and data["rebalance"]["side"] == "BUY"
    plain, _, _ = _run(
        tmp_path, closes, tag="nolev", cap="1.0", current_weight="0.0",
        account_equity="10000", reference_price="50", band_mode="holdings",
    )  # fmt: skip
    assert plain["target"] == data["target"]
    assert plain["implied_underlying_exposure"] is None


def test_crypto_series_365_with_calendar_days(tmp_path):
    data, text, _ = _run(
        tmp_path, lcg_closes(70), asset_class="crypto", periods_per_year="365",
        target_vol="0.40", cap="1.0",
    )  # fmt: skip
    assert data["parameters"]["periods_per_year"] == 365
    assert data["parameters"]["asset_class"] == "crypto"
    assert data["price_source_note"] == "user-supplied series"
    assert any("user" in w and "venue" in w for w in data["warnings"])


@pytest.mark.parametrize(
    "delta,equity,price,fractional,precision,expected,side",
    [
        (0.1999, 10000.0, 100.0, False, 4, 19, "BUY"),  # 19.99 -> toward zero, never up
        (-0.1999, 10000.0, 100.0, False, 4, 19, "SELL"),
        (0.2, 10000.0, 100.0, True, 2, 20.0, "BUY"),
        (0.123456, 1000.0, 7.0, True, 3, 17.636, "BUY"),
        (0.0001, 1000.0, 100.0, False, 4, 0, "NONE"),
        (0.0, 1000.0, 100.0, False, 4, 0, "NONE"),
    ],
)
def test_trade_quantity_rounds_toward_zero(
    delta, equity, price, fractional, precision, expected, side
):
    out = core.trade_quantity(delta, equity, price, fractional, precision)
    assert out["trade_quantity"] == expected
    assert out["side"] == side
    assert out["trade_notional"] == pytest.approx(delta * equity)
    assert out["rounding"] == "toward_zero"


def test_fractional_option_in_report(tmp_path):
    data, _, _ = _run(
        tmp_path, lcg_closes(21), current_weight="0.1", account_equity="1000",
        fractional=True, share_precision="3",
    )  # fmt: skip
    qty = data["rebalance"]["trade_quantity"]
    assert isinstance(qty, float) and round(qty, 3) == qty


def test_posted_mode_without_trade_warns_when_holdings_far(tmp_path):
    closes = lcg_closes(80)
    first, _, _ = _run(tmp_path, closes, tag="a")
    posted = first["target"]["posted_after"]
    data, _, _ = _run(
        tmp_path, closes, tag="b", posted_target=repr(posted), current_weight="0.0",
        account_equity="10000",
    )  # fmt: skip
    assert data["rebalance"]["needed"] is False and data["rebalance"]["side"] == "NONE"
    assert data["target"]["band_state"]["origin"] == "user_supplied"
    assert not any("rebuilt by replaying" in w for w in data["warnings"])
    assert any("posted target did not update" in w for w in data["warnings"])


def test_rebalance_needed_without_quantity_inputs_warns(tmp_path):
    data, _, _ = _run(tmp_path, lcg_closes(21))  # first finite value initializes the band
    assert data["rebalance"]["needed"] is True
    assert data["rebalance"]["trade_quantity"] is None
    assert any("no quantity was computed" in w for w in data["warnings"])


def test_portfolio_json_and_markdown(tmp_path):
    dates = iso_dates(60)
    a, b = lcg_closes(60, seed=3), lcg_closes(60, seed=11)
    path = str(tmp_path / "w.csv")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("date,A,B\n")
        for i in range(60):
            fh.write(f"{dates[i]},{a[i]},{b[i]}\n")
    out = str(tmp_path / "pout")
    args = [
        "portfolio", "--prices-csv", path, "--weights", "A=0.6,B=0.4", "--lookback", "20",
        "--periods-per-year", "252", "--target-vol", "0.15", "--cap", "1.2", "--band", "0.05",
        "--band-mode", "posted-target", "--holdings", "A=0.5,B=0.3", "--account-equity", "20000",
        "--price-adjustment", "declared-adjusted", "--output-dir", out,
    ]  # fmt: skip
    assert cli.main(args) == 0
    files = list_files(out)
    assert len(files) == 2 and all(
        f.startswith("volatility_target_sizer_portfolio_") for f in files
    )
    data = json.load(open(os.path.join(out, [f for f in files if f.endswith(".json")][0])))
    assert data["mode"] == "portfolio" and data["weights"] == {"A": 0.6, "B": 0.4}
    assert {"portfolio_vol", "scale_k", "per_asset", "cash_weight", "target_weights"} <= set(data)
    assert len(data["per_asset"]) == 2
    text = open(os.path.join(out, [f for f in files if f.endswith(".md")][0])).read()
    assert "Per-asset targets" in text and "--posted-scale" in text
    # a second run on the same day does not overwrite
    assert cli.main(args) == 0
    assert len(list_files(out)) == 4


def test_to_json_text_rejects_nan():
    with pytest.raises(ValueError):
        rpt.to_json_text({"x": float("nan")})


def test_fmt_helper():
    assert rpt.fmt(None) == "n/a"
    assert rpt.fmt(True) == "true"
    assert rpt.fmt(3) == "3"
    assert rpt.fmt(0.123456) == "0.1235"
    assert rpt.fmt("x") == "x"


def test_trade_quantity_overflow_is_a_sizing_error():
    with pytest.raises(core.SizingError):
        core.trade_quantity(0.5, 1e30, 1e-6, True, 8)
