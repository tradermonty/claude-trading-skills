"""The study freezes bytes, parameters and time partitions before observing outcomes."""

import json
from datetime import datetime

import pytest

from scripts.ftd_study.__main__ import load_bars, main
from scripts.ftd_study.detector import require_closed, session_dates

HEADER = b"date,open,high,low,close,volume\n"
ONE = b"2024-11-27,100,103,99,102,1200\n"


@pytest.mark.parametrize(
    "data",
    [
        HEADER,
        b"date,close\n2024-11-27,100",
        HEADER + ONE + ONE,
        HEADER + ONE.replace(b"11-27", b"11-28"),
        HEADER + ONE.replace(b"1200", b"NaN"),
        HEADER + ONE.replace(b"1200", b"0"),
        HEADER + ONE.replace(b"102", b"104"),
        HEADER + ONE.replace(b"103", b"inf"),
        HEADER + ONE.replace(b"11-27", b"11-29") + ONE,
        HEADER + ONE.replace(b",1200", b""),
    ],
)
def test_bad_or_ambiguous_rows_never_generate_signals(data):
    with pytest.raises(ValueError):
        load_bars(data, ["2024-11-27", "2024-11-29"])


def test_missing_date_keeps_its_place():
    rows = load_bars(HEADER + ONE, ["2024-11-27", "2024-11-29"])
    assert rows[1] is None


def test_exclude_still_open_exchange_session():
    pytest.importorskip("pandas_market_calendars")
    instant = datetime.fromisoformat("2024-11-29T12:59:00-05:00")
    with pytest.raises(ValueError, match="closed"):
        require_closed("2024-11-27", "2024-11-29", now=instant)
    require_closed("2024-11-27", "2024-11-29", now=instant.replace(hour=13, minute=0))


def test_frozen_replay_and_drift(tmp_path, monkeypatch):
    pytest.importorskip("pandas_market_calendars")
    for key in (
        "FTD_RESUME_NEW_HIGH",
        "FTD_CORRECTION_DD_COUNT",
        "FTD_CORRECTION_MIN_DRAWDOWN_PCT",
    ):
        monkeypatch.delenv(key, raising=False)
    dates = session_dates("2022-01-03", "2024-06-28")[:514]
    sp, proxy = tmp_path / "sp.csv", tmp_path / "proxy.csv"
    for path, volume in ((sp, 1000), (proxy, 2000)):
        body = "".join(f"{day},100,101,99,100,{volume}\n" for day in dates)
        path.write_bytes(HEADER + body.encode())
    manifest, output = tmp_path / "frozen.json", tmp_path / "results"
    common = [
        "--sp500",
        str(sp),
        "--nasdaq",
        str(proxy),
        "--nasdaq-symbol",
        "QQQ",
        "--first",
        dates[0],
        "--through",
        dates[-1],
        "--holdout",
        dates[506],
        "--manifest",
        str(manifest),
        "--source",
        "fictional",
        "--price-basis",
        "raw",
    ]
    assert main(["freeze", *common]) == 0
    assert main(["freeze", *common]) == 1
    run = ["run", *common, "--output-dir", str(output)]
    assert main(run) == 0
    result = json.loads((output / "results.json").read_text())
    assert result["manifest"] == json.loads(manifest.read_text())
    assert set(result["results"]) == {"^GSPC", "QQQ"}
    assert result["results"]["QQQ"]["development"]["excluded"] == {"warmup": 499}
    base = result["results"]["QQQ"]["holdout"]["horizons"]["5"]["unconditional"]
    assert base["n"] == 3 and base["right_censored"] == 5
    assert "insufficient_sample" in (output / "summary.md").read_text()
    assert main(run) == 1
    new = tmp_path / "changed"
    run[-1] = str(new)
    assert main([*run, "--holdout", dates[507]]) == 1
    assert main([*run, "--nasdaq-symbol", "^IXIC"]) == 1
    proxy.write_bytes(proxy.read_bytes().replace(b"2000", b"2001", 1))
    assert main(run) == 1
    assert not new.exists()
