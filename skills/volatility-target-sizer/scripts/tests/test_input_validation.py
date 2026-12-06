"""Fail-closed input validation: exit code 1, 'Error:' on stderr, no output files."""

from __future__ import annotations

import os

import pytest
import volatility_target_sizer as cli
from helpers import alt_closes, iso_dates, lcg_closes, list_files, single_args, write_csv

N = 80


def _good(tmp_path, closes=None, dates=None, **kw):
    closes = lcg_closes(N) if closes is None else closes
    dates = iso_dates(len(closes)) if dates is None else dates
    return write_csv(str(tmp_path / "p.csv"), dates, closes, **kw)


def _run(tmp_path, capsys, csv_path, **overrides):
    out = str(tmp_path / "out")
    code = cli.main(single_args(csv_path, out, **overrides))
    cap = capsys.readouterr()
    return code, cap, out


def _assert_fail(code, cap, out, needle=""):
    assert code == 1
    assert cap.err.startswith("Error:")
    assert needle in cap.err
    assert list_files(out) == []  # nothing written, directory not even created


@pytest.mark.parametrize(
    "bad,needle",
    [
        ("nan", "finite"),
        ("inf", "finite"),
        ("0", "> 0"),
        ("-5", "> 0"),
        ("", "Empty"),
        ("abc", "Non-numeric"),
    ],
)
def test_bad_prices_name_the_date(tmp_path, capsys, bad, needle):
    closes = lcg_closes(N)
    closes[30] = bad
    dates = iso_dates(N)
    path = write_csv(str(tmp_path / "p.csv"), dates, closes)
    code, cap, out = _run(tmp_path, capsys, path)
    _assert_fail(code, cap, out, needle)
    assert dates[30] in cap.err


def test_duplicate_dates(tmp_path, capsys):
    dates = iso_dates(N)
    dates[10] = dates[9]
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path, dates=dates))
    _assert_fail(code, cap, out, "Duplicate")


def test_descending_dates_are_not_resorted(tmp_path, capsys):
    dates = iso_dates(N)
    dates[10], dates[11] = dates[11], dates[10]
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path, dates=dates))
    _assert_fail(code, cap, out, "ascending")


@pytest.mark.parametrize("bad", ["2024/01/05", "20240105", "2024-13-40", "Jan 5"])
def test_non_iso_dates(tmp_path, capsys, bad):
    dates = iso_dates(N)
    dates[5] = bad
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path, dates=dates))
    _assert_fail(code, cap, out, "date")


def test_insufficient_rows(tmp_path, capsys):
    closes = lcg_closes(20)  # needs lookback + 1 = 21
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path, closes=closes))
    _assert_fail(code, cap, out, "INSUFFICIENT_DATA")


def test_zero_volatility_window(tmp_path, capsys):
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path, closes=[100.0] * 40))
    _assert_fail(code, cap, out, "exactly zero")


def test_percent_entered_for_target_vol(tmp_path, capsys):
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path), target_vol="20")
    _assert_fail(code, cap, out, "percentage")


@pytest.mark.parametrize(
    "override,needle",
    [
        ({"target_vol": "0"}, "--target-vol"),
        ({"cap": "0"}, "--cap"),
        ({"band": "-0.1"}, "--band"),
        ({"lookback": "1"}, "--lookback"),
        ({"periods_per_year": "0"}, "--periods-per-year"),
        ({"current_weight": "-0.2"}, "--current-weight"),
        ({"current_weight": "0.5", "account_equity": "0"}, "--account-equity"),
        ({"account_equity": "1000"}, "--current-weight"),
        ({"current_weight": "0.5", "reference_price": "-1"}, "--reference-price"),
        ({"trend_sma": "30"}, "together"),
        ({"trend_sma": "30", "trend_multiplier": "1.5"}, "0 < M <= 1"),
        ({"trend_sma": "30", "trend_multiplier": "0"}, "0 < M <= 1"),
        ({"post_band_multiplier": "1.2"}, "0 < M2 <= 1"),
        ({"leverage_factor": "0"}, "--leverage-factor"),
        ({"share_precision": "9"}, "--share-precision"),
        ({"max_gap_days": "0"}, "--max-gap-days"),
        ({"band_mode": "holdings"}, "--current-weight"),
        ({"posted_target": "-1"}, "--posted-target"),
        ({"as_of": "2000-01-01"}, "earlier than the first row"),
        ({"as_of": "not-a-date"}, "--as-of"),
        ({"date_column": "nope"}, "nope"),
        ({"trend_delay_sessions": "-1"}, "--trend-delay-sessions"),
    ],
)
def test_parameter_errors(tmp_path, capsys, override, needle):
    code, cap, out = _run(tmp_path, capsys, _good(tmp_path), **override)
    _assert_fail(code, cap, out, needle)


def test_trend_sma_longer_than_history(tmp_path, capsys):
    code, cap, out = _run(
        tmp_path, capsys, _good(tmp_path), trend_sma="200", trend_multiplier="0.5"
    )
    _assert_fail(code, cap, out, "INSUFFICIENT_DATA")


def test_crypto_missing_calendar_day_is_error(tmp_path, capsys):
    dates = iso_dates(N)
    del dates[40]
    closes = lcg_closes(N - 1)
    path = write_csv(str(tmp_path / "p.csv"), dates, closes)
    code, cap, out = _run(tmp_path, capsys, path, asset_class="crypto", periods_per_year="365")
    _assert_fail(code, cap, out, "calendar days")


def test_equity_gap_is_warning_only(tmp_path, capsys):
    dates = iso_dates(N)
    dates = dates[:40] + [d for d in iso_dates(N + 12)[52:]][: N - 40]
    path = write_csv(str(tmp_path / "p.csv"), dates, lcg_closes(N))
    code, cap, out = _run(tmp_path, capsys, path, current_weight="0.5")
    assert code == 0
    text = open(os.path.join(out, list_files(out)[0]), encoding="utf-8").read()
    assert "date gap" in text


def test_missing_file_and_missing_header(tmp_path, capsys):
    code, cap, out = _run(tmp_path, capsys, str(tmp_path / "missing.csv"))
    _assert_fail(code, cap, out, "not found")
    empty = str(tmp_path / "e.csv")
    with open(empty, "w", encoding="utf-8") as fh:
        fh.write("date,close\n")
    code, cap, out = _run(tmp_path, capsys, empty)
    _assert_fail(code, cap, out, "header")


def test_non_utf8_file(tmp_path, capsys):
    path = str(tmp_path / "bin.csv")
    with open(path, "wb") as fh:
        fh.write(b"date,close\n2024-01-01,\xff\xfe\n")
    code, cap, out = _run(tmp_path, capsys, path)
    _assert_fail(code, cap, out, "UTF-8")


@pytest.mark.parametrize(
    "drop",
    [
        "--prices-csv",
        "--lookback",
        "--periods-per-year",
        "--target-vol",
        "--cap",
        "--band",
        "--band-mode",
    ],
)
def test_missing_required_arguments_exit_one(tmp_path, capsys, drop):
    args = single_args(_good(tmp_path), str(tmp_path / "out"))
    idx = args.index(drop)
    del args[idx : idx + 2]
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith("Error:") and drop in err
    assert list_files(str(tmp_path / "out")) == []


def test_unparseable_numbers_exit_one(tmp_path, capsys):
    args = single_args(_good(tmp_path), str(tmp_path / "out"), target_vol="nan")
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 1
    assert "finite" in capsys.readouterr().err


def test_portfolio_input_errors(tmp_path, capsys):
    csv_path = write_csv(str(tmp_path / "w.csv"), iso_dates(40), lcg_closes(40), header="date,A")
    out = str(tmp_path / "out")
    base = [
        "portfolio", "--prices-csv", csv_path, "--lookback", "20", "--periods-per-year", "252",
        "--target-vol", "0.1", "--cap", "1.0", "--band", "0.1", "--band-mode", "posted-target",
        "--output-dir", out,
    ]  # fmt: skip
    for weights, needle in (
        ("A=0.5", "sum to 1"),
        ("A=1.0,Z=0.0", "Z"),
        ("A=1.5,B=-0.5", "long-only"),
    ):
        assert cli.main(base + ["--weights", weights]) == 1
        assert needle in capsys.readouterr().err
    assert list_files(out) == []
    # a constant series has zero volatility -> error
    flat = write_csv(str(tmp_path / "f.csv"), iso_dates(40), [5.0] * 40, header="date,A")
    args = list(base)
    args[2] = flat
    assert cli.main(args + ["--weights", "A=1.0"]) == 1
    assert "exactly zero" in capsys.readouterr().err
    assert list_files(out) == []


def test_alt_closes_helper_sanity():
    closes = alt_closes([(0.01, 3)])
    assert closes[1] > closes[0] > closes[2]
