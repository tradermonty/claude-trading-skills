"""Offline snapshot input (--input-dir): files saved from the FMP connector.

The snapshot client must hand the analysis exactly what the live FMP client
hands it (newest-first ``{"symbol", "historical": [...]}`` dicts and quote
lists), so the same calculation runs with or without an API key.
"""

import copy
import csv
import json

import ftd_detector
import pytest
import requests
from snapshot_client import SnapshotClient, SnapshotInputError
from test_ftd_detector import FixtureClient, market_history


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("snapshot mode must not make network requests")

    monkeypatch.setattr(requests.sessions.Session, "request", unexpected_request)


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    monkeypatch.delenv("FMP_API_KEY", raising=False)


FIELDS = ["date", "open", "high", "low", "close", "volume"]


def write_csv(path, rows_newest_first, *, chronological=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(reversed(rows_newest_first)) if chronological else rows_newest_first
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def stable_flat_list(symbol, rows_newest_first):
    """The shape the FMP connector (stable EOD endpoint) returns."""
    return [{"symbol": symbol, **row} for row in rows_newest_first]


ROWS = [
    {"date": "2026-12-04", "open": 10.0, "high": 11.0, "low": 9.5, "close": 10.5, "volume": 900},
    {"date": "2026-12-03", "open": 9.8, "high": 10.2, "low": 9.6, "close": 10.0, "volume": 800},
    {"date": "2026-12-02", "open": 9.5, "high": 9.9, "low": 9.4, "close": 9.8, "volume": 700},
]


# --------------------------------------------------------------------------
# File formats
# --------------------------------------------------------------------------


def test_missing_directory_is_an_input_error(tmp_path):
    with pytest.raises(SnapshotInputError, match="does not exist"):
        SnapshotClient(tmp_path / "nope")


def test_csv_history_is_newest_first_with_numeric_fields(tmp_path):
    write_csv(tmp_path / "history" / "^GSPC.csv", ROWS, chronological=True)
    data = SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)
    assert data["symbol"] == "^GSPC"
    assert [b["date"] for b in data["historical"]] == ["2026-12-04", "2026-12-03", "2026-12-02"]
    assert data["historical"][0] == ROWS[0]
    assert isinstance(data["historical"][0]["volume"], int)


def test_history_is_truncated_to_requested_sessions(tmp_path):
    write_csv(tmp_path / "history" / "^GSPC.csv", ROWS)
    data = SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=2)
    assert [b["date"] for b in data["historical"]] == ["2026-12-04", "2026-12-03"]


def test_connector_json_flat_list_is_accepted_verbatim(tmp_path):
    payload = stable_flat_list("^IXIC", ROWS)
    payload[0]["changePercent"] = 1.2  # extra connector fields pass through
    write_json(tmp_path / "history" / "^IXIC.json", payload)
    data = SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)
    assert data["historical"][0]["close"] == 10.5
    assert data["historical"][0]["changePercent"] == 1.2
    assert "symbol" not in data["historical"][0]


def test_json_rows_of_another_symbol_are_rejected(tmp_path):
    write_json(tmp_path / "history" / "^IXIC.json", stable_flat_list("QQQ", ROWS))
    assert SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500) is None


def write_symbol_csv(path, symbols):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["symbol", *FIELDS])
        writer.writeheader()
        for symbol, row in zip(symbols, ROWS):
            writer.writerow({"symbol": symbol, **row})


@pytest.mark.parametrize(
    "symbols",
    [
        pytest.param(["QQQ", "QQQ", "QQQ"], id="other-symbol"),
        pytest.param(["^GSPC", "QQQ", "^GSPC"], id="mixed-symbols"),
    ],
)
def test_csv_rows_of_another_symbol_are_rejected(tmp_path, symbols):
    write_symbol_csv(tmp_path / "history" / "^GSPC.csv", symbols)
    assert SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500) is None


def test_csv_symbol_column_matching_the_request_is_accepted(tmp_path):
    write_symbol_csv(tmp_path / "history" / "BRK-B.csv", ["BRK.B", "brk-b", ""])
    data = SnapshotClient(tmp_path).get_historical_prices("BRK-B", days=500)
    assert [b["close"] for b in data["historical"]] == [10.5, 10.0, 9.8]
    assert "symbol" not in data["historical"][0]


def test_v3_dict_shape_is_accepted(tmp_path):
    write_json(tmp_path / "history" / "QQQ.json", {"symbol": "QQQ", "historical": ROWS})
    data = SnapshotClient(tmp_path).get_historical_prices("QQQ", days=500)
    assert len(data["historical"]) == 3


def test_blank_cells_stay_missing_not_zero(tmp_path):
    rows = copy.deepcopy(ROWS)
    rows[1]["low"] = ""
    write_csv(tmp_path / "history" / "^GSPC.csv", rows)
    bar = SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)["historical"][1]
    assert "low" not in bar  # the skill's data-gap handling reports it


def test_bad_numbers_and_dates_raise_with_file_and_line(tmp_path):
    rows = copy.deepcopy(ROWS)
    rows[1]["close"] = "10,0"
    write_csv(tmp_path / "history" / "^GSPC.csv", rows)
    with pytest.raises(SnapshotInputError, match=r"\^GSPC\.csv.*close"):
        SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)

    rows = copy.deepcopy(ROWS)
    rows[1]["date"] = "12/03/2026"
    write_csv(tmp_path / "history" / "^IXIC.csv", rows)
    with pytest.raises(SnapshotInputError, match="YYYY-MM-DD"):
        SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)


def test_conflicting_duplicate_dates_raise(tmp_path):
    rows = copy.deepcopy(ROWS) + [dict(ROWS[0], close=99.0)]
    write_csv(tmp_path / "history" / "^GSPC.csv", rows)
    with pytest.raises(SnapshotInputError, match="2026-12-04"):
        SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)


def test_csv_and_json_for_one_symbol_is_ambiguous(tmp_path):
    write_csv(tmp_path / "history" / "^GSPC.csv", ROWS)
    write_json(tmp_path / "history" / "^GSPC.json", stable_flat_list("^GSPC", ROWS))
    with pytest.raises(SnapshotInputError, match="both"):
        SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)


def test_missing_files_return_none_like_a_failed_request(tmp_path):
    (tmp_path / "history").mkdir()
    client = SnapshotClient(tmp_path)
    assert client.get_historical_prices("^GSPC", days=500) is None
    assert client.get_quote("^GSPC") is None


def test_quote_accepts_list_or_single_object(tmp_path):
    write_json(tmp_path / "quote" / "^GSPC.json", [{"symbol": "^GSPC", "price": 7297.07}])
    write_json(tmp_path / "quote" / "^IXIC.json", {"symbol": "^IXIC", "price": 24000.5})
    client = SnapshotClient(tmp_path)
    assert client.get_quote("^GSPC") == [{"symbol": "^GSPC", "price": 7297.07}]
    assert client.get_quote("^IXIC") == [{"symbol": "^IXIC", "price": 24000.5}]


def test_quote_of_another_symbol_is_rejected(tmp_path):
    write_json(tmp_path / "quote" / "^GSPC.json", [{"symbol": "SPY", "price": 728.0}])
    assert SnapshotClient(tmp_path).get_quote("^GSPC") is None


BAD_PRICES = [
    pytest.param({"price": None}, id="null"),
    pytest.param({"price": "7297.07"}, id="string"),
    pytest.param({"price": True}, id="bool"),
    pytest.param({"price": float("nan")}, id="nan"),
    pytest.param({"price": float("inf")}, id="infinity"),
    pytest.param({"price": 0}, id="zero"),
    pytest.param({"price": -1.5}, id="negative"),
    pytest.param({}, id="missing"),
]


@pytest.mark.parametrize("fields", BAD_PRICES)
def test_quote_without_a_usable_price_is_an_input_error(tmp_path, fields):
    # json.dumps writes NaN/Infinity, which json.load accepts back.
    write_json(tmp_path / "quote" / "^GSPC.json", [{"symbol": "^GSPC", **fields}])
    with pytest.raises(SnapshotInputError, match=r"quote/\^GSPC\.json.*price"):
        SnapshotClient(tmp_path).get_quote("^GSPC")


def test_quote_with_integer_price_is_accepted(tmp_path):
    write_json(tmp_path / "quote" / "^GSPC.json", {"symbol": "^GSPC", "price": 7297})
    assert SnapshotClient(tmp_path).get_quote("^GSPC") == [{"symbol": "^GSPC", "price": 7297}]


def test_stats_and_description_record_the_offline_source(tmp_path):
    write_csv(tmp_path / "history" / "^GSPC.csv", ROWS)
    client = SnapshotClient(tmp_path)
    client.get_historical_prices("^GSPC", days=500)
    assert client.get_api_stats()["api_calls_made"] == 0
    source = client.describe()
    assert source["mode"] == "offline_snapshot"
    assert source["latest_bar_date"] == {"^GSPC": "2026-12-04"}
    assert source["files"] == ["history/^GSPC.csv"]


# --------------------------------------------------------------------------
# CLI: --input-dir runs the same calculation without a key
# --------------------------------------------------------------------------


def _report(tmp_path):
    (json_path,) = tmp_path.glob("ftd_detector_*.json")
    (md_path,) = tmp_path.glob("ftd_detector_*.md")
    return json.loads(json_path.read_text()), md_path.read_text()


ANALYSIS_KEYS = (
    "market_state",
    "data_gap",
    "data_quality",
    "sp500",
    "nasdaq",
    "quality_score",
    "post_ftd_distribution",
    "ftd_invalidation",
    "power_trend",
)


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_input_dir_matches_the_api_path(monkeypatch, tmp_path, fmt):
    sp500 = market_history()
    nasdaq = market_history(peak=400)
    quotes = {
        "^GSPC": [{"symbol": "^GSPC", "price": 101.25}],
        "^IXIC": [{"symbol": "^IXIC", "price": 405.5}],
    }

    # Reference run: the live-client path with an in-memory fixture.
    api_out = tmp_path / "api"
    client = FixtureClient(
        {
            "^GSPC": {"historical": copy.deepcopy(sp500)},
            "^IXIC": {"historical": copy.deepcopy(nasdaq)},
        },
        quotes,
    )
    monkeypatch.setattr(ftd_detector, "FMPClient", lambda api_key: client)
    monkeypatch.setattr("sys.argv", ["ftd_detector.py", "--output-dir", str(api_out)])
    ftd_detector.main()
    api_report, _ = _report(api_out)

    # Snapshot run: the same data saved to files, no key, no FMPClient.
    snap = tmp_path / "snapshot"
    for symbol, rows in (("^GSPC", sp500), ("^IXIC", nasdaq)):
        if fmt == "csv":
            write_csv(snap / "history" / f"{symbol}.csv", rows, chronological=True)
        else:
            write_json(snap / "history" / f"{symbol}.json", stable_flat_list(symbol, rows))
        write_json(snap / "quote" / f"{symbol}.json", quotes[symbol])

    def no_fmp(api_key):
        pytest.fail("--input-dir must not build the FMP client")

    monkeypatch.setattr(ftd_detector, "FMPClient", no_fmp)
    snap_out = tmp_path / "snap_out"
    monkeypatch.setattr(
        "sys.argv",
        ["ftd_detector.py", "--input-dir", str(snap), "--output-dir", str(snap_out)],
    )
    ftd_detector.main()
    snap_report, markdown = _report(snap_out)

    for key in ANALYSIS_KEYS:
        assert snap_report[key] == api_report[key], key
    assert snap_report["metadata"]["index_prices"] == api_report["metadata"]["index_prices"]
    assert snap_report["metadata"]["data_source"]["mode"] == "offline_snapshot"
    assert "data_source" not in api_report["metadata"]
    assert "Offline snapshot" in markdown


def test_input_dir_without_sp500_history_fails(monkeypatch, tmp_path, capsys):
    (tmp_path / "snap" / "history").mkdir(parents=True)
    monkeypatch.setattr(
        "sys.argv",
        ["ftd_detector.py", "--input-dir", str(tmp_path / "snap"), "--output-dir", str(tmp_path)],
    )
    with pytest.raises(SystemExit) as exc:
        ftd_detector.main()
    assert exc.value.code == 1
    assert "history/^GSPC" in capsys.readouterr().err


def test_bad_snapshot_file_exits_1_with_message(monkeypatch, tmp_path, capsys):
    rows = copy.deepcopy(ROWS)
    rows[0]["close"] = "abc"
    write_csv(tmp_path / "snap" / "history" / "^GSPC.csv", rows)
    monkeypatch.setattr(
        "sys.argv",
        ["ftd_detector.py", "--input-dir", str(tmp_path / "snap"), "--output-dir", str(tmp_path)],
    )
    with pytest.raises(SystemExit) as exc:
        ftd_detector.main()
    assert exc.value.code == 1
    assert "close" in capsys.readouterr().err


@pytest.mark.parametrize("symbol", ["^GSPC", "^IXIC"])
@pytest.mark.parametrize("fields", BAD_PRICES)
def test_bad_quote_price_exits_1_naming_file_and_field(
    monkeypatch, tmp_path, capsys, symbol, fields
):
    snap = tmp_path / "snap"
    write_csv(snap / "history" / "^GSPC.csv", market_history(), chronological=True)
    write_csv(snap / "history" / "^IXIC.csv", market_history(peak=400), chronological=True)
    write_json(snap / "quote" / f"{symbol}.json", [{"symbol": symbol, **fields}])
    out = tmp_path / "out"
    monkeypatch.setattr(
        "sys.argv",
        ["ftd_detector.py", "--input-dir", str(snap), "--output-dir", str(out)],
    )
    with pytest.raises(SystemExit) as exc:
        ftd_detector.main()
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert f"quote/{symbol}.json" in err
    assert "price" in err
    assert not list(out.glob("ftd_detector_*"))


def test_input_dir_and_api_key_are_exclusive(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "sys.argv",
        ["ftd_detector.py", "--input-dir", str(tmp_path), "--api-key", "x"],
    )
    with pytest.raises(SystemExit) as exc:
        ftd_detector.main()
    assert exc.value.code == 2


def test_csv_row_with_extra_cells_is_rejected(tmp_path):
    path = tmp_path / "history" / "^GSPC.csv"
    write_csv(path, ROWS)
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1].rsplit(",", 1)[0] + ",1,500,000"  # unquoted thousands separators
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(SnapshotInputError, match=r"\^GSPC\.csv line 2.*more cells"):
        SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)


@pytest.mark.parametrize("bad", [None, "bar", 3, ["2026-12-03"]])
def test_json_row_that_is_not_an_object_is_rejected(tmp_path, bad):
    payload = stable_flat_list("^IXIC", ROWS)
    payload[1] = bad
    write_json(tmp_path / "history" / "^IXIC.json", payload)
    with pytest.raises(SnapshotInputError, match=r"\^IXIC\.json row 1"):
        SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)


@pytest.mark.parametrize("bad", ["oops", float("nan"), float("inf"), True, [1]])
def test_json_numeric_field_must_be_a_finite_number(tmp_path, bad):
    payload = stable_flat_list("^IXIC", ROWS)
    payload[1]["high"] = bad
    write_json(tmp_path / "history" / "^IXIC.json", payload)
    with pytest.raises(SnapshotInputError, match=r"\^IXIC\.json row 1.*high"):
        SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)


def test_json_null_numeric_field_stays_missing(tmp_path):
    payload = stable_flat_list("^IXIC", ROWS)
    payload[1]["low"] = None
    write_json(tmp_path / "history" / "^IXIC.json", payload)
    bar = SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)["historical"][1]
    assert "low" not in bar


def test_csv_with_a_repeated_column_is_rejected(tmp_path):
    path = tmp_path / "history" / "^GSPC.csv"
    write_csv(path, ROWS)
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[0] += ", volume"
    lines[1:] = [line + ",1" for line in lines[1:]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(SnapshotInputError, match=r"\^GSPC\.csv: repeated column.*volume"):
        SnapshotClient(tmp_path).get_historical_prices("^GSPC", days=500)


@pytest.mark.parametrize("bad", ["2026-12-03garbage", "2026-12-03 x", "2026-12-03T25:00"])
def test_date_with_trailing_text_is_rejected(tmp_path, bad):
    payload = stable_flat_list("^IXIC", ROWS)
    payload[1]["date"] = bad
    write_json(tmp_path / "history" / "^IXIC.json", payload)
    with pytest.raises(SnapshotInputError, match="YYYY-MM-DD"):
        SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)


def test_date_with_a_time_is_accepted(tmp_path):
    payload = stable_flat_list("^IXIC", ROWS)
    payload[1]["date"] = "2026-12-03 00:00:00"
    write_json(tmp_path / "history" / "^IXIC.json", payload)
    bar = SnapshotClient(tmp_path).get_historical_prices("^IXIC", days=500)["historical"][1]
    assert bar["date"] == "2026-12-03"


@pytest.mark.parametrize("bad", [None, 17, "oops"])
def test_quote_entry_that_is_not_an_object_is_rejected(tmp_path, bad):
    write_json(tmp_path / "quote" / "^GSPC.json", [bad])
    with pytest.raises(SnapshotInputError, match=r"\^GSPC\.json quote 0"):
        SnapshotClient(tmp_path).get_quote("^GSPC")


@pytest.mark.parametrize("empty", ["", "  "])
def test_empty_input_dir_is_a_usage_error_not_live_mode(monkeypatch, empty):
    monkeypatch.setenv("FMP_API_KEY", "x")
    monkeypatch.setattr("sys.argv", ["ftd_detector.py", "--input-dir", empty])
    with pytest.raises(SystemExit) as exc:
        ftd_detector.main()
    assert exc.value.code == 2
